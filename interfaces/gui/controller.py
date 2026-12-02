"""Ponte Qt para um runtime com afinidade exclusiva ao worker."""
from argparse import Namespace
from dataclasses import replace
import json
import sys
from threading import Condition, Event
from uuid import uuid4

from PySide6.QtCore import QObject, QThread, Signal, Slot

from core.configuration import Configuration
from core.conversation import Conversation
from core.exceptions import AssistenteError
from core.interaction import Decision, InteractionRequest
from core.privacy import scrub
from core.runtime import build_harness
from voice.audio import probe_devices
from voice.interaction import listen
from voice.settings import MODELS, VoiceSettings, select_model
from voice.stt import FasterWhisper, model_available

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


class Worker(QObject):
    updated = Signal(str, str, object)
    done = Signal(str, object)

    def __init__(self, paths, options, decisions):
        super().__init__()
        self.paths, self.options, self.decisions = paths, options, decisions
        self.runtime = self.conversation = self.recognizer = self.voice = None
        self.voice_config = None
        self.config = None
        self.preferences = None

    def configure(self, agent_id, temporary, *, model=None, resume=None, read_memories=False, reuse=False):
        options = Namespace(model=model, temporary=temporary, read_memories=read_memories)
        candidate = build_harness(options, configuration=self.config, agent_id=agent_id)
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
        active = manager.sessions.get(manager.active) if manager else None
        data = {"models": models, "agents": [(key, profile["name"]) for key, profile in self.config.agents.items()], "agent": chat.agent.identity,
                "model": catalog[chat.alias].identity, "provider": catalog[chat.alias].provider, "active": active,
                "sessions": manager.sessions.list() if manager else [], "temporary": chat.agent.temporary}
        if history:
            rows = manager.messages.history(manager.active) if manager else []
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

    def interact(self, job, text, source):
        key, _, _, cancellation = job
        chat = self.conversation
        request = InteractionRequest(text, chat.manager.active if chat.manager else None, chat.agent.identity,
                                     source, key, cancellation)
        events = lambda event: self.updated.emit(key, "event", event)
        if source == "voice":
            if self.voice is None:
                self.voice = VoiceSettings.load(self.paths)
            config = self.voice
            if self.recognizer is None or self.voice_config != config:
                self.close_voice()
                self.recognizer = FasterWhisper(config, config.model_path(self.paths))
                self.voice_config = config
            def review(result):
                return self.prompt(job, "review", uuid4().hex, (result, config.review_transcription), "")
            request, events = listen(self.recognizer, config, request, events=events, review=review)
            if request is None:
                return None
            self.updated.emit(key, "user", scrub(request.text))
        def authorize(prompt):
            registry = chat.agent.registry
            description = (registry.get(prompt.tool_id).description if registry.known_name(prompt.tool_id) != "desconhecida"
                           else "Confirmação adicional para a operação indicada.")
            return self.prompt(job, "permission", prompt.permission_id, (prompt, description),
                               Decision.EXPIRE, timeout=120)
        return chat.agent.interact(request, chat.model(), events=events, confirm=authorize)

    def close_voice(self):
        if self.recognizer is not None:
            self.recognizer.close()
            self.recognizer = None

    @Slot(object)
    def run(self, job):
        key, operation, value, cancellation = job
        try:
            if operation == "close":
                try:
                    self.close_voice()
                finally:
                    if self.runtime:
                        self.runtime.web.browser.close()
                if value is not None and self.preferences is not None:
                    value.save(self.paths, self.preferences)
                return
            if operation == "init":
                self.config = Configuration(self.paths)
                self.preferences = Preferences.load(self.paths.config)
                options = self.options
                self.configure(options.agent or self.config.default, options.temporary, model=options.model,
                               resume=options.resume, read_memories=options.read_memories)
                self.runtime.web.sync()
                self.updated.emit(key, "preferences", self.preferences)
            elif operation == "send":
                return self.done.emit(key, ("response", self.interact(job, value, "gui")))
            elif operation == "voice":
                return self.done.emit(key, ("response", self.interact(job, "", "voice")))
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
            elif operation == "refresh":
                errors = self.config.models.refresh()
                if errors:
                    self.updated.emit(key, "notice", "Consulta indisponível para " + ", ".join(errors))
            elif operation == "rename":
                self.conversation.rename(value)
            elif operation == "search":
                return self.done.emit(key, ("search", self.conversation.manager.messages.search(value, 40)))
            elif operation == "voice_settings":
                config = self.voice or VoiceSettings.load(self.paths)
                installed = {name: model_available(replace(config, model=name).model_path(self.paths)) for name in MODELS}
                try:
                    inputs, error = probe_devices(), None
                except AssistenteError as exc:
                    inputs, error = (), str(exc)
                return self.done.emit(key, ("voice_settings", (config, installed, inputs, error)))
            elif operation == "save_voice":
                config = self.voice or VoiceSettings.load(self.paths)
                if value["model"] != config.model:
                    config = select_model(config, self.paths, value["model"])
                self.voice = replace(config, **value)
                if self.voice != self.voice_config:
                    self.close_voice()
                return self.done.emit(key, ("notice", "Preferências de voz aplicadas nesta execução."))
            elif operation == "preferences":
                value.save(self.paths, self.preferences)
                self.preferences = value
                return self.done.emit(key, ("preferences", value))
            self.done.emit(key, ("snapshot", self.snapshot(history=operation not in ("rename", "model", "refresh"))))
        except KeyboardInterrupt:
            self.done.emit(key, ("cancelled", None))
        except Exception as exc:
            message = scrub(str(exc)) if isinstance(exc, (AssistenteError, ValueError)) else "Falha na operação do Harness."
            if operation == "close":
                print(message, file=sys.stderr)
            else:
                self.done.emit(key, ("error", message))
        finally:
            if operation == "close":
                self.thread().quit()


class Controller(QObject):
    work = Signal(object)
    updated = Signal(str, object)
    done = Signal(str, object)
    stopped = Signal()

    def __init__(self, paths, options, parent=None):
        super().__init__(parent)
        self.active = None
        self.closing = False
        self.sequence = 0
        self.decisions = Decisions()
        self.thread = QThread(self)
        self.worker = Worker(paths, options, self.decisions)
        self.worker.moveToThread(self.thread)
        self.work.connect(self.worker.run)
        self.worker.updated.connect(self.progress)
        self.worker.done.connect(self.finished)
        self.thread.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.stopped)
        self.thread.start()

    def submit(self, operation, value=None):
        if self.active or self.closing:
            return False
        self.sequence = 0
        self.active = (uuid4().hex, operation, value, Event())
        self.work.emit(self.active)
        return True

    @Slot(str, str, object)
    def progress(self, key, kind, payload):
        if not self.active or self.active[0] != key or self.closing:
            return
        if kind == "event":
            if payload.request_id != key or payload.sequence <= self.sequence:
                return
            self.sequence = payload.sequence
        if self.active[3].is_set() and (kind in ("permission", "review") or
                                          kind == "event" and payload.kind != "tool_finished"):
            return
        self.updated.emit(kind, payload)

    @Slot(str, object)
    def finished(self, key, result):
        if self.active and self.active[0] == key:
            self.active = None
            if not self.closing:
                self.done.emit(*result)

    def resolve(self, request_id, prompt_id, answer):
        self.decisions.resolve(request_id, prompt_id, answer)

    def cancel(self):
        if self.active:
            self.decisions.cancel(self.active[3])

    def shutdown(self, preferences=None):
        if not self.closing:
            self.closing = True
            self.cancel()
            self.work.emit((uuid4().hex, "close", preferences, Event()))
