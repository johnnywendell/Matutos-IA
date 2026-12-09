"""Ponte Qt para um runtime com afinidade exclusiva ao worker."""
from argparse import Namespace
from contextlib import ExitStack
from dataclasses import asdict, replace
import json
from queue import SimpleQueue
import sys
from threading import Condition, Event
from uuid import uuid4

from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication

from core.configuration import Configuration
from core.config_io import read_object
from core.config_management import publish, require_revision
from core.installation import fingerprint
from core.conversation import Conversation
from core.exceptions import AssistenteError
from core.interaction import Cancelled, InteractionRequest
from core.privacy import scrub
from core.runtime import build_harness
from voice.audio import probe_devices
from voice.interaction import listen
from voice.settings import VoiceSettings, WakeSettings, select_model
from voice.matuto_resources import VERSION as MATUTO_VERSION, native, prepare as prepare_matuto, report as matuto_report
from voice.stt import FasterWhisper
from voice.wake import Matuto, model_available as wake_available, play_cues, wait_for_wake

from . import administration
from .preferences import Preferences


class Decisions:
    """Canal de resposta de uso único, independente da fila Qt do worker."""
    def __init__(self):
        self.condition = Condition()
        self.pending = None
        self.answer = None

    def ask(self, cancellation, request_id, prompt_id, publish, *, fallback, timeout=None):
        with self.condition:
            if cancellation.is_set():
                return fallback
            self.pending = (request_id, prompt_id)
            self.answer = None
            publish()
            self.condition.wait_for(lambda: cancellation.is_set() or self.answer is not None, timeout)
            answer = fallback if cancellation.is_set() or self.answer is None else self.answer[0]
            self.pending = self.answer = None
            return answer

    def resolve(self, request_id, prompt_id, answer):
        with self.condition:
            if self.pending == (request_id, prompt_id) and self.answer is None:
                self.answer = (answer,)
                self.condition.notify_all()

    def cancel(self, cancellation):
        with self.condition:
            cancellation.set()
            self.condition.notify_all()


class Worker(QThread):
    updated = Signal(str, str, object)
    done = Signal(str, object)

    def __init__(self, paths, options, decisions, parent=None):
        super().__init__(parent)
        self.jobs = SimpleQueue()
        self.paths, self.options, self.decisions = paths, options, decisions
        self.runtime = self.conversation = self.recognizer = self.voice = None
        self.voice_config = None
        self.config = None
        self.preferences = None
        self.admin_edits = {}
        self.voice_revision = None
        self.detector = self.detector_path = None
        self.wake_error = None

    def configure(self, agent_id, temporary, *, model=None, resume=None, read_memories=False, reuse=False):
        options = Namespace(model=model, temporary=temporary, read_memories=read_memories)
        candidate = build_harness(options, configuration=self.config, agent_id=agent_id, allow_unconfigured=True)
        agent = candidate.agent
        profile = self.config.agents[agent.identity]
        chat = Conversation(agent, self.config.models, candidate.default_model, agent.sessions,
                            lambda selected: self.config.apply_generation(profile, selected))
        try:
            active = next((s["id"] for s in agent.sessions.sessions.list() if s["state"] == "active"), None) if reuse and agent.sessions else None
            chat.start(model, resume or active)
        except BaseException:
            candidate.web.browser.close()
            raise
        previous = self.runtime
        self.runtime, self.conversation = candidate, chat
        if previous:
            previous.web.browser.close()

    def snapshot(self, *, history=False):
        chat = self.conversation
        manager = chat.manager
        catalog = chat.models
        models = [(key, catalog[key].identity, None if catalog[key].provider not in catalog.installed
                   else catalog[key].identity in catalog.installed[catalog[key].provider])
                  for key in [*catalog.aliases, *catalog]]
        selected = catalog.get(chat.alias)
        available = selected is not None and (selected.provider not in catalog.installed or
                                               selected.identity in catalog.installed[selected.provider])
        active = manager.sessions.get(manager.active) if manager and manager.active else None
        data = {"models": models, "agents": [(key, profile["name"]) for key, profile in self.config.agents.items()], "agent": chat.agent.identity,
                "model": selected.identity if selected else None, "provider": selected.provider if selected else None,
                "can_send": available, "active": active,
                "sessions": manager.sessions.list() if manager else [], "temporary": chat.agent.temporary}
        if history:
            rows = manager.messages.history(manager.active) if active else []
            data["history"] = []
            for _, messages in rows:
                for message in messages:
                    content = message.get("content")
                    role = message["role"]
                    if not isinstance(content, str) or not content:
                        continue
                    if role == "tool":
                        try:
                            result = json.loads(content)
                        except ValueError:
                            continue
                        if isinstance(result, dict):
                            identity = chat.agent.registry.known_name(message.get("tool_name"))
                            data["history"].append(("tool", {"tool_id": identity, "result": scrub(result),
                                                             "ok": result.get("ok") is not False}))
                    elif role in ("user", "assistant") and not message.get("tool_calls"):
                        data["history"].append((role, scrub(content)))
        return data

    def prompt(self, job, kind, prompt_id, content, fallback, timeout=None):
        key, _, _, cancellation = job
        return self.decisions.ask(cancellation, key, prompt_id,
                                  lambda: self.updated.emit(key, kind, (prompt_id, content)),
                                  fallback=fallback, timeout=timeout)

    def interact(self, job, text, source, *, test=False, wake_audio=None):
        key, _, _, cancellation = job
        original = fingerprint(self.paths.config)
        self.config.load_tools()
        self.runtime.agent.permissions.reload()
        require_revision(self.paths, original)
        chat = self.conversation
        request = InteractionRequest(text, chat.manager.active if chat.manager else None, chat.agent.identity,
                                     source, key, cancellation)
        events = lambda event: self.updated.emit(key, "event", event)
        if source in ("voice", "wake"):
            if self.voice is None:
                self.voice = VoiceSettings.load(self.paths)
            config = self.voice
            stt_config = replace(config, wake=WakeSettings())
            path = stt_config.model_path(self.paths)
            if self.recognizer is None or self.voice_config != stt_config or self.recognizer.path != path:
                self.close_voice()
                self.recognizer = FasterWhisper(stt_config, path)
                self.voice_config = stt_config
            if test:
                results = []
                def collect(result):
                    results.append(result)
                    return ""
                listen(self.recognizer, config, request, events=events, review=collect)
                return results[0] if results else None
            def review(result):
                content = (result, config.review_transcription) if source == "voice" else (result, True, False)
                return self.prompt(job, "review", uuid4().hex, content, "")
            reviewer = None if source == "wake" and config.wake.auto_submit else review
            request, events = listen(self.recognizer, config, request, events=events, review=reviewer, wake_audio=wake_audio)
            if request is None:
                return None
            self.updated.emit(key, "user", scrub(request.text))
        def authorize(prompt):
            registry = chat.agent.registry
            description = (registry.get(prompt.tool_id).description if registry.known_name(prompt.tool_id) != "desconhecida"
                           else "Confirmação adicional para a operação indicada.")
            return administration.confirm(self, job, prompt, description, original)
        return chat.agent.interact(request, chat.model(), events=events, confirm=authorize)

    def wake_config(self):
        return self.voice or VoiceSettings.load(self.paths)

    def wake_report(self):
        config = self.wake_config()
        return {"enabled": config.wake.enabled, "available": wake_available(config.wake_source(self.paths)),
                "loaded": self.detector is not None, "error": self.wake_error, "version": MATUTO_VERSION}

    def close_wake(self):
        detector, self.detector = self.detector, None
        self.detector_path = None
        if detector is not None:
            detector.close()

    def wake_turn(self, job):
        key, _, _, cancellation = job

        def checkpoint():
            if cancellation.is_set():
                raise Cancelled()

        config = self.wake_config()
        folder = config.wake_source(self.paths)
        self.wake_error = None
        promoted = False

        def activate():
            nonlocal promoted
            promoted = self.prompt(job, "wake_claim", key, None, False)
            return promoted

        def capture_event(kind, state, **data):
            self.updated.emit(key, "wake_stage", state)

        try:
            checkpoint()
            if self.detector is None or self.detector_path != folder:
                self.close_wake()
                self.updated.emit(key, "wake_status", {"state": "loading", **self.wake_report()})
                self.detector = Matuto(folder)
                self.detector_path = folder
            audio = wait_for_wake(
                self.detector, config, checkpoint,
                lambda: self.updated.emit(key, "wake_status", {"state": "waiting", **self.wake_report()}),
                activate, capture_event)
        except KeyboardInterrupt:
            return ("cancelled", None) if promoted else ("wake_interrupted", None)
        except Exception as exc:
            self.wake_error = scrub(str(exc)) if isinstance(exc, AssistenteError) else "Falha no detector ou na entrada de áudio."
            return "wake_error", self.wake_error
        if audio is None:
            return "wake_interrupted", None
        checkpoint()
        try:
            play_cues(config.wake, checkpoint)
        except AssistenteError as exc:
            self.updated.emit(key, "notice", scrub(str(exc)))
        response = self.interact(job, "", "wake", wake_audio=audio)
        self.updated.emit(key, "session_metadata", self.snapshot())
        return "response", response

    def close_voice(self):
        recognizer, self.recognizer = self.recognizer, None
        if recognizer is not None:
            recognizer.close()

    def close(self, preferences):
        # O slot roda depois da operação ativa, na thread que criou o navegador e o STT.
        try:
            with ExitStack() as cleanup:
                if preferences is not None and self.preferences is not None:
                    cleanup.callback(preferences.save, self.paths, self.preferences)
                if self.runtime is not None:
                    cleanup.callback(self.runtime.web.browser.close)
                cleanup.callback(self.close_voice)
                cleanup.callback(self.close_wake)
        finally:
            self.conversation = self.runtime = None

    def run(self):
        # Mantenha a execução Python ativa entre as trocas de greenlet do Playwright.
        # Slots Qt independentes voltariam ao código nativo entre as operações.
        while True:
            job = self.jobs.get()
            self.perform(job)
            if job[1] == "close":
                return

    def perform(self, job):
        key, operation, value, cancellation = job
        try:
            if operation == "close":
                self.close(value)
                return
            if operation == "init":
                self.config = Configuration(self.paths)
                self.preferences = Preferences.load(self.paths.config)
                options = self.options
                self.configure(options.agent or self.config.default, options.temporary, model=options.model,
                               resume=options.resume, read_memories=options.read_memories)
                self.runtime.web.sync()
                self.updated.emit(key, "preferences", self.preferences)
                try:
                    self.voice = VoiceSettings.load(self.paths)
                    self.updated.emit(key, "wake_config", self.wake_report())
                except (AssistenteError, ValueError, OSError) as exc:
                    self.updated.emit(key, "notice", scrub(str(exc)))
            elif operation == "wake":
                return self.done.emit(key, self.wake_turn(job))
            elif operation == "wake_prepare":
                def checkpoint():
                    if cancellation.is_set():
                        raise Cancelled()

                changed = prepare_matuto(self.paths, checkpoint, lambda text: self.updated.emit(key, "wake_prepare", text))
                if changed and native(self.wake_config().wake.model):
                    self.close_wake()
                    self.wake_error = None
                    self.updated.emit(key, "wake_config", self.wake_report())
                return self.done.emit(key, ("admin_applied", ("wake", "Extratores do Matuto verificados.")))
            elif operation in ("send", "voice"):
                response = self.interact(job, value if operation == "send" else "", "gui" if operation == "send" else "voice")
                self.updated.emit(key, "session_metadata", self.snapshot())
                return self.done.emit(key, ("response", response))
            elif operation == "voice_test":
                return self.done.emit(key, ("voice_test", self.interact(job, "", "voice", test=True)))
            elif operation == "admin_view":
                page, query = value
                result = (administration.storage_action(self, job, "memory", query) if page == "memory"
                          else administration.view(self, page, query))
                return self.done.emit(key, ("admin_view", (page, result)))
            elif operation == "admin_apply":
                page, changes = value
                notice = administration.apply(self, page, changes)
                return self.done.emit(key, ("admin_applied", (page, notice)))
            elif operation in ("memory_action", "archive_session", "unarchive_session", "delete_session"):
                administration.storage_action(self, job, operation, value)
                if operation == "memory_action":
                    return self.done.emit(key, ("admin_applied", ("memory", "Memória atualizada.")))
            elif operation in ("agent", "temporary", "persistent"):
                self.configure(value if operation == "agent" else self.runtime.agent.identity,
                               operation == "temporary" or operation == "agent" and self.runtime.agent.temporary,
                               read_memories=(bool(self.options.read_memories) and operation == "agent"
                                              and self.runtime.agent.temporary),
                               reuse=operation in ("agent", "persistent"))
                self.runtime.web.sync()
            elif operation == "new":
                self.conversation.new()
                self.runtime.web.scope = None
                self.runtime.web.sync()
            elif operation == "resume":
                self.conversation.resume(value)
                self.runtime.web.sync()
            elif operation == "model":
                self.conversation.change_model(value)
                self.updated.emit(key, "catalog_invalidated", "models")
            elif operation == "refresh":
                errors = self.config.models.refresh(timeout=4)
                self.updated.emit(key, "catalog_invalidated", "models")
                if errors:
                    self.updated.emit(key, "notice", "Consulta indisponível para " + ", ".join(errors))
            elif operation == "rename":
                self.conversation.rename(value)
            elif operation == "search":
                return self.done.emit(key, ("search", self.conversation.manager.messages.search(value, 40)))
            elif operation == "wake_settings":
                if value is None:
                    self.voice_revision = fingerprint(self.paths.config)
                config = self.wake_config().wake
                if value is not None:
                    config = WakeSettings.validate(value["wake"])
                report = matuto_report(self.paths, config.model)
                return self.done.emit(key, ("wake_settings", (config, bool(value and value["persist"]), report)))
            elif operation == "voice_settings":
                self.voice_revision = fingerprint(self.paths.config)
                config = self.voice or VoiceSettings.load(self.paths)
                self.close_voice()
                try:
                    inputs, error = probe_devices(), None
                except AssistenteError as exc:
                    inputs, error = (), str(exc)
                return self.done.emit(key, ("voice_settings", (config, self.paths, inputs, error)))
            elif operation == "voice_models_updated":
                return self.done.emit(key, ("admin_applied", ("voice", "Catálogo Whisper atualizado.")))
            elif operation == "save_voice":
                value = dict(value)
                persistent = value.pop("persist", False)
                config = self.voice or VoiceSettings.load(self.paths)
                if value.get("model", config.model) != config.model:
                    select_model(config, self.paths, value["model"])
                values = {**asdict(config), **value, "hotwords": list(config.hotwords)}
                validated = VoiceSettings.validate(values)
                if persistent:
                    path = self.paths.config / "voice.json"
                    persisted = read_object(path) if path.exists() else {}
                    publish(self.paths, self.voice_revision, {"voice": {**persisted, **value}})
                self.voice = validated
                if replace(validated, wake=WakeSettings()) != self.voice_config:
                    self.close_voice()
                if not validated.wake.enabled or config.wake.model != validated.wake.model:
                    self.close_wake()
                if "wake" in value or validated.wake.enabled:
                    self.wake_error = None
                    self.updated.emit(key, "wake_config", self.wake_report())
                page = "wake" if "wake" in value else "voice"
                notice = "Preferências de voz salvas." if persistent else "Preferências de voz aplicadas nesta execução."
                return self.done.emit(key, ("admin_applied", (page, notice)))
            elif operation == "preferences":
                value.save(self.paths, self.preferences)
                self.preferences = value
                return self.done.emit(key, ("preferences", value))
            self.done.emit(key, ("snapshot", self.snapshot(history=operation not in ("rename", "model", "refresh"))))
        except KeyboardInterrupt:
            self.done.emit(key, ("cancelled", None))
        except Exception as exc:
            if isinstance(exc, (AssistenteError, ValueError, KeyError, TypeError)):
                message = scrub(str(exc))
            elif isinstance(exc, OSError):
                message = f"Falha de acesso ao recurso local ({exc.strerror or type(exc).__name__})."
            else:
                message = "Falha na operação do Harness."
            if operation == "close":
                print(f"Falha no encerramento ({type(exc).__name__}): {message}", file=sys.stderr)
            else:
                self.done.emit(key, ("error", message))


class Controller(QObject):
    updated = Signal(str, object)
    done = Signal(str, object)
    stopped = Signal()

    def __init__(self, paths, options, parent=None):
        super().__init__(parent)
        self.active = None
        self.closing = False
        self.standby = None
        self.wake = {"enabled": False, "state": "disabled", "loaded": False, "error": None}
        self.wake_paused = False
        self.sequence = 0
        self.decisions = Decisions()
        self.thread = Worker(paths, options, self.decisions, self)
        self.thread.updated.connect(self.progress, Qt.ConnectionType.QueuedConnection)
        self.thread.done.connect(self.finished, Qt.ConnectionType.QueuedConnection)
        self.thread.finished.connect(self.stopped)
        self.thread.start()

    def submit(self, operation, value=None):
        if self.active or self.closing:
            return False
        self.stop_standby()
        if self.wake["enabled"] and not self.wake_paused and not self.wake["error"]:
            self.show_wake("busy")
        self.sequence = 0
        self.active = (uuid4().hex, operation, value, Event())
        self.thread.jobs.put(self.active)
        return True

    def show_wake(self, state, **data):
        self.wake.update(state=state, **data)
        self.updated.emit("wake_status", dict(self.wake))

    def stop_standby(self):
        if self.standby:
            standby, self.standby = self.standby, None
            self.decisions.cancel(standby[3])

    def toggle_wake(self):
        if not self.wake["enabled"] or self.active or self.closing or self.wake["state"] == "pausing":
            return
        self.wake_paused = not self.wake_paused if not self.wake["error"] else False
        self.wake["error"] = None
        self.arm_wake()

    def arm_wake(self):
        if self.active or self.closing:
            return
        if self.wake_paused and self.standby:
            self.decisions.cancel(self.standby[3])
            self.show_wake("pausing")
            return
        if not self.wake["enabled"] or self.wake_paused or self.wake["error"]:
            self.stop_standby()
            state = "disabled" if not self.wake["enabled"] else "paused" if self.wake_paused else "failed"
            self.show_wake(state)
        elif not self.standby:
            self.standby = (uuid4().hex, "wake", None, Event())
            self.show_wake("arming")
            self.thread.jobs.put(self.standby)

    @Slot(str, str, object)
    def progress(self, key, kind, payload):
        if self.closing:
            return
        if self.standby and self.standby[0] == key:
            if self.standby[3].is_set():
                return
            if kind == "wake_claim":
                accepted = not self.active and QApplication.activeModalWidget() is None
                if accepted:
                    self.active, self.standby = self.standby, None
                    self.sequence = 0
                    self.show_wake("busy")
                self.decisions.resolve(key, key, accepted)
                if accepted:
                    self.updated.emit("wake_claimed", None)
            elif kind == "wake_status":
                self.show_wake(**payload)
            return
        if not self.active or self.active[0] != key:
            return
        if kind == "wake_config":
            self.wake.update(payload)
            if not payload["enabled"]:
                self.wake_paused = False
            self.updated.emit("wake_config", dict(self.wake))
            return
        if kind == "event":
            if payload.request_id != key or payload.sequence <= self.sequence:
                return
            self.sequence = payload.sequence
        if self.active[3].is_set() and (kind in ("permission", "review", "wake_stage") or
                                          kind == "event" and payload.kind != "tool_finished"):
            return
        self.updated.emit(kind, payload)

    @Slot(str, object)
    def finished(self, key, result):
        standby = self.standby and self.standby[0] == key
        active = self.active and self.active[0] == key
        if not (standby or active):
            return
        if standby:
            self.standby = None
        if active:
            self.active = None
        if not self.closing:
            if result[0] == "wake_error" and not (standby and self.wake_paused):
                self.show_wake("failed", error=result[1])
                if active:
                    self.done.emit("error", result[1])
            elif active:
                self.done.emit(*result)
            self.arm_wake()

    def resolve(self, request_id, prompt_id, answer):
        self.decisions.resolve(request_id, prompt_id, answer)

    def cancel(self):
        if self.active:
            self.decisions.cancel(self.active[3])

    def shutdown(self, preferences=None):
        if not self.closing:
            self.closing = True
            self.cancel()
            self.stop_standby()
            self.thread.jobs.put((uuid4().hex, "close", preferences, Event()))
