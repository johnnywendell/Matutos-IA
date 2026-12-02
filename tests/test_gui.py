import logging
import os
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import sleep
from unittest.mock import patch

from core.exceptions import AssistenteError, ProviderError
from core.inference import ChatResponse
from core.installation import seed, update_json
from core.interaction import Decision, TurnInteraction
from core.paths import RuntimePaths
from voice.audio import Audio
from voice.settings import VoiceSettings
from voice.stt import Transcription, Word

try:
    from PySide6.QtCore import QEventLoop, QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


class TerminalIsolationTest(unittest.TestCase):
    def test_cli_does_not_import_qt(self):
        code = """
import sys
from unittest.mock import patch
with patch('builtins.input', return_value='/exit'):
    from interfaces.entrypoint import execute
    from core.paths import RuntimePaths
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from core.installation import seed
    from interfaces.entrypoint import parser_for
    with TemporaryDirectory() as temp:
        root = Path(temp)
        paths = RuntimePaths("installed", root/"config", root/"data", root/"state", root/"cache")
        seed(paths.config)
        assert execute(paths, parser_for().parse_args(["--temporary"])) == 0
assert not any(key.startswith(('PySide6', 'sounddevice', 'faster_whisper')) for key in sys.modules)
"""
        subprocess.run([sys.executable, "-c", code, "--temporary"], check=True, capture_output=True, timeout=15)


@unittest.skipIf(QApplication is None, "PySide6 não instalado")
class GuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"})
        cls.env.start()
        cls.addClassCleanup(cls.env.stop)
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        from interfaces.gui.controller import Controller
        from interfaces.gui.main_window import MainWindow
        from interfaces.gui.theme import theme

        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = RuntimePaths("installed", folder / "config", folder / "data", folder / "state", folder / "cache")
        seed(self.paths.config)
        update_json(self.paths.config, "providers", {"default": "ollama_local", "providers": {
            "ollama_local": {"type": "ollama", "endpoint": "http://127.0.0.1:11434"}}})
        update_json(self.paths.config, "models", {"aliases": {"a": "ollama_local/fixture", "b": "ollama_local/other"},
                                                 "roles": {"default": "ollama_local/fixture"}})
        from core.config_io import read_object
        agents = read_object(self.paths.config / "agents.json")
        agents["agents"]["other"] = agents["agents"]["personal"]
        update_json(self.paths.config, "agents", agents)
        self.controller = Controller(self.paths, Namespace(agent=None, temporary=True, model=None, resume=None, read_memories=False))
        root_logger = logging.getLogger()
        original_handlers, original_level = root_logger.handlers[:], root_logger.level
        def restore_logging():
            for handler in root_logger.handlers[:]:
                if handler not in original_handlers:
                    root_logger.removeHandler(handler)
                    handler.close()
            root_logger.setLevel(original_level)
        self.addCleanup(restore_logging)
        self.addCleanup(self.stop)
        self.window = MainWindow(self.controller, theme(self.app))
        self.window.show()
        self.assertEqual(self.wait(self.controller.done)[0], "snapshot", self.window.statusBar().currentMessage())
        self.assertTrue(self.window.snapshot["temporary"])

    def wait(self, signal, action=None):
        loop = QEventLoop()
        received = []
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        def receive(*args):
            received.append(args)
            loop.quit()
        signal.connect(receive)
        try:
            if action:
                action()
            if not received:
                timer.start(6000)
                loop.exec()
        finally:
            signal.disconnect(receive)
        self.assertTrue(received, "sinal Qt não recebido")
        return received[0]

    def stop(self):
        if self.controller.thread.isRunning():
            self.wait(self.controller.stopped, self.controller.shutdown)
        self.assertTrue(self.controller.thread.wait(2000))

    def job(self, operation, payload=None):
        return self.wait(self.controller.done, lambda: self.assertTrue(self.window.submit(operation, payload)))

    def test_fresh_gui_runs_without_model_and_selects_after_discovery(self):
        from interfaces.gui.controller import Controller
        from interfaces.gui.main_window import MainWindow
        from interfaces.gui.theme import theme

        self.stop()
        update_json(self.paths.config, "models", {"roles": {"default": None}})
        self.controller = Controller(self.paths, Namespace(agent=None, temporary=False, model=None, resume=None, read_memories=False))
        self.window = MainWindow(self.controller, theme(self.app))
        self.window.show()
        self.assertEqual(self.wait(self.controller.done)[0], "snapshot")
        self.assertIsNone(self.window.snapshot["model"])
        self.assertFalse(self.window.send_button.isEnabled())
        self.assertEqual(self.job("admin_view", ("models", ""))[0], "admin_view")
        with patch("providers.ollama.OllamaProvider.list_models", return_value=["discovered:latest"]):
            self.assertEqual(self.job("refresh")[0], "snapshot")
        self.assertEqual(self.job("model", "ollama_local/discovered:latest")[0], "snapshot")
        self.assertTrue(self.window.snapshot["active"])
        self.assertTrue(self.window.send_button.isEnabled())
        with patch("providers.ollama.OllamaProvider.list_models", return_value=[]):
            self.assertEqual(self.job("refresh")[0], "snapshot")
        self.assertFalse(self.window.send_button.isEnabled())
        self.assertEqual(self.job("admin_view", ("models", ""))[0], "admin_view")

    def test_start_send_response_and_safe_markdown(self):
        answer = ChatResponse({"role": "assistant", "content":
                              "# Resposta\n\n<script>alert(1)</script>\n\n![x](file:///etc/passwd) [link](https://example.com)"}, {})
        with (patch("providers.registry.Providers.context_window", return_value=8192),
              patch("providers.registry.Providers.tools_enabled", return_value=True),
              patch("providers.registry.Providers.chat", return_value=answer)):
            self.window.composer.setPlainText("Linha")
            QTest.keyClick(self.window.composer, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
            self.assertIn("\n", self.window.composer.toPlainText())
            kind, response = self.wait(self.controller.done, lambda: QTest.keyClick(self.window.composer, Qt.Key.Key_Return))
        self.assertEqual((kind, response.state), ("response", "completed"), response.error)
        self.assertIn("Resposta", self.window.chat.toPlainText())
        self.assertNotIn("<img", self.window.chat.toHtml())
        self.assertIsNone(self.window.chat.loadResource(2, "file:///etc/passwd"))
        self.assertFalse(self.paths.data.exists())

    def test_model_agent_and_session_lifecycle(self):
        update = lambda operation, value=None: self.job(operation, value)[1]
        self.assertEqual(update("model", "b")["model"], "ollama_local/other")
        self.assertEqual(update("agent", "other")["agent"], "other")
        first = update("persistent")["active"]["id"]
        second = update("new")["active"]["id"]
        self.assertNotEqual(first, second)
        self.assertEqual(update("resume", first)["active"]["id"], first)
        self.assertEqual(update("rename", "Conversa real")["active"]["title"], "Conversa real")
        self.assertEqual(update("model", "b")["active"]["id"], first)
        self.assertTrue(update("temporary")["temporary"])
        self.assertEqual(update("persistent")["active"]["id"], first)

    def test_permissions_and_responsiveness(self):
        from interfaces.gui.controller import Decisions
        from core.interaction import InteractionResponse
        def interact(agent, request, model, *, confirm, events):
            turn = TurnInteraction(request, request.session_id, events, confirm)
            approved = turn.authorize("executar_comando", {"command": "uname"}, "terminal.execute", "system")
            return InteractionResponse(request.request_id, request.session_id, "completed", str(approved))
        for decision, expected in ((Decision.APPROVE, "True"), (Decision.REFUSE, "False"), (Decision.CANCEL, None)):
            with self.subTest(decision=decision), patch("core.agent.Agent.interact", new=interact):
                def start():
                    self.window.submit("send", "Teste")
                def answer(kind, payload):
                    if kind == "permission":
                        QTimer.singleShot(10, self.window.cancel if decision == Decision.CANCEL
                                          else lambda: self.window.prompt.commit(decision))
                self.controller.updated.connect(answer)
                try:
                    kind, response = self.wait(self.controller.done, start)
                finally:
                    self.controller.updated.disconnect(answer)
                if expected is None:
                    self.assertEqual(kind, "cancelled")
                else:
                    self.assertEqual(response.text, expected)
        decisions = Decisions()
        self.assertEqual(decisions.ask(Event(), "a", "b", lambda: None, fallback=Decision.EXPIRE, timeout=0.01),
                         Decision.EXPIRE)
        decisions.resolve("a", "b", Decision.APPROVE)
        self.assertIsNone(decisions.answer)

    def test_close_refuses_pending_authorization(self):
        executed = []

        def interact(agent, request, model, *, confirm, events):
            turn = TurnInteraction(request, request.session_id, events, confirm)
            if turn.authorize("executar_comando", {"command": "uname"}, "terminal.execute", "system"):
                executed.append(True)

        def close_on_permission(kind, _):
            if kind == "permission":
                QTimer.singleShot(0, self.window.close)

        self.controller.updated.connect(close_on_permission)
        with patch("core.agent.Agent.interact", new=interact):
            self.wait(self.controller.stopped, lambda: self.window.submit("send", "Teste"))
        self.assertFalse(executed)
        self.assertIsNone(self.controller.decisions.pending)
        self.assertTrue(self.window.ready_to_close)

    def test_stale_events_and_provider_error(self):
        import time
        from core.interaction import InteractionEvent
        from datetime import datetime, timezone
        seen = []
        self.controller.updated.connect(lambda kind, value: seen.append(value) if kind == "event" else None)
        def fail(*args):
            time.sleep(.12)
            raise ProviderError("Provedor indisponível.")
        with (patch("providers.registry.Providers.context_window", return_value=8192),
              patch("providers.registry.Providers.tools_enabled", return_value=True),
              patch("providers.registry.Providers.chat", side_effect=fail)):
            def start():
                self.window.submit("send", "Texto")
                active = self.controller.active[0]
                stale = InteractionEvent("anterior", None, 999, datetime.now(timezone.utc), "request_failed", "failed", {})
                self.controller.progress(active, "event", stale)
                QTimer.singleShot(10, lambda: seen.append("responsiva"))
            _, response = self.wait(self.controller.done, start)
        self.assertIn("responsiva", seen)
        self.assertEqual(response.state, "failed")
        self.assertEqual(response.error["message"], "Provedor indisponível.")
        self.assertTrue(all(event == "responsiva" or event.request_id == response.request_id for event in seen))

    def test_voice_review_retry_edit_discard_and_audio_error(self):
        transcription = Transcription("Original", "pt", 1, .1, .1, "fixture", "small", (), "ok")
        audio = Audio(b"\x00\x00" * 16000, 16000)
        from core.interaction import InteractionResponse
        def interact(agent, request, model, **kwargs):
            return InteractionResponse(request.request_id, request.session_id, "completed", f"{request.source}: {request.text}")
        from voice.interaction import listen
        from unittest.mock import Mock
        record = Mock(return_value=audio)
        with (patch("interfaces.gui.controller.FasterWhisper") as recognizer,
              patch("core.agent.Agent.interact", new=interact),
              patch("interfaces.gui.controller.listen", side_effect=lambda *a, **kw: listen(*a, **kw, record=record))):
            recognizer.return_value.path = VoiceSettings.load(self.paths).model_path(self.paths)
            recognizer.return_value.transcribe.return_value = transcription
            answers = iter([None, "Revisado", ""])
            def review(kind, payload):
                if kind == "review":
                    QTimer.singleShot(0, lambda: self.window.prompt.commit(next(answers)))
            self.controller.updated.connect(review)
            try:
                _, response = self.job("voice")
                self.assertEqual(response.text, "voice: Revisado")
                self.assertEqual(self.job("voice"), ("response", None))
                record.side_effect = AssistenteError("Falha de áudio simulada.")
                self.assertEqual(self.job("voice"), ("error", "Falha de áudio simulada."))
            finally:
                self.controller.updated.disconnect(review)
            self.assertEqual(record.call_count, 4)
            self.stop()
            recognizer.return_value.close.assert_called_once()

    def wake_settings(self, **changes):
        from dataclasses import asdict
        from voice.settings import WakeSettings
        with patch("interfaces.gui.main_window.wake_settings", return_value=None):
            self.assertEqual(self.job("wake_settings", None)[0], "wake_settings")
        self.assertEqual(self.job("save_voice", {"wake": asdict(WakeSettings(enabled=True, **changes)),
                                                "persist": True})[0], "admin_applied")

    def eventually(self, predicate):
        loop = QEventLoop()
        timer = QTimer()
        timer.timeout.connect(lambda: loop.quit() if predicate() else None)
        timer.start(5)
        QTimer.singleShot(3000, loop.quit)
        try:
            if not predicate():
                loop.exec()
        finally:
            timer.stop()
        self.assertTrue(predicate())

    def test_wake_central_stages_and_applies_session_settings(self):
        from voice.settings import VoiceSettings

        settings = {"wake": {"threshold": .99, "consecutive": 4}, "persist": False}
        with patch("interfaces.gui.main_window.wake_settings", return_value=settings):
            self.window.management.page = "wake"
            self.assertEqual(self.job("wake_settings", None)[0], "wake_settings")
            self.assertEqual(self.window.management.pending["wake"], settings)
            self.assertEqual(VoiceSettings.load(self.paths).wake.threshold, .975)
            self.assertEqual(self.wait(self.controller.done, self.window.management.apply_pending)[0], "admin_applied")
        self.eventually(lambda: not self.controller.active)
        self.assertNotIn("wake", self.window.management.pending)
        self.assertEqual(VoiceSettings.load(self.paths).wake.threshold, .975)
        result = self.job("admin_view", ("wake", ""))
        self.assertEqual(result[1][1]["Configuração efetiva"]["threshold"], .99)

    def test_manual_capture_releases_standby_microphone_first(self):
        from voice.interaction import listen

        owned = Event()
        intervals = []

        def detect(detector, config, checkpoint, waiting, activate, emit):
            self.assertFalse(owned.is_set())
            owned.set()
            intervals.append("wake opened")
            try:
                waiting()
                while True:
                    sleep(.005)
                    checkpoint()
            finally:
                intervals.append("wake closed")
                owned.clear()

        def record(config, checkpoint, emit):
            self.assertFalse(owned.is_set())
            intervals.append("manual opened")
            return Audio(b"", 16000)

        with (patch("interfaces.gui.controller.Matuto") as model,
              patch("interfaces.gui.controller.wait_for_wake", side_effect=detect),
              patch("interfaces.gui.controller.FasterWhisper"),
              patch("interfaces.gui.controller.listen", side_effect=lambda *a, **kw: listen(*a, **kw, record=record))):
            self.wake_settings()
            self.eventually(lambda: self.controller.wake["state"] == "waiting")
            self.assertEqual(self.job("voice"), ("response", None))
            self.eventually(lambda: self.controller.wake["state"] == "waiting")
            self.assertEqual(intervals, ["wake opened", "wake closed", "manual opened", "wake opened"])
            model.assert_called_once()
            self.stop()

    def test_wake_auto_submit_pause_and_permission(self):
        from core.interaction import InteractionResponse
        from voice.settings import VoiceSettings

        trigger, captured, tool = Event(), Event(), []
        audio = Audio(b"\xe8\x03" * 16000, 16000)
        heard = []
        reviews = []

        def detect(detector, config, checkpoint, waiting, activate, emit):
            waiting()
            while not trigger.wait(.005):
                checkpoint()
            trigger.clear()
            if activate():
                emit("voice_listening", "listening")
                captured.set()
                return audio

        def interact(agent, request, model, *, events, confirm):
            self.assertEqual(request.source, "wake")
            heard.append(request.text)
            turn = TurnInteraction(request, request.session_id, events, confirm)
            tool.append(turn.authorize("terminal", {}, "fixture", "fixture"))
            return InteractionResponse(request.request_id, request.session_id, "completed", "Concluído.")

        with (patch("interfaces.gui.controller.Matuto") as model,
              patch("interfaces.gui.controller.wait_for_wake", side_effect=detect) as listening,
              patch("interfaces.gui.controller.FasterWhisper") as stt,
              patch("core.agent.Agent.interact", new=interact)):
            def on_progress(kind, payload):
                if kind == "review":
                    reviews.append(payload)
                    QTimer.singleShot(0, self.window.prompt.reject)
                if kind == "permission":
                    QTimer.singleShot(0, self.window.prompt.reject)

            self.controller.updated.connect(on_progress)
            self.addCleanup(self.controller.updated.disconnect, on_progress)
            stt.return_value.transcribe.return_value = Transcription(
                "Matuto, abra Matuto.", "pt", 1, .1, .1, "fixture", "small", (), "completed",
                words=(Word(0, .2, "Matuto"), Word(.2, .8, "abra")))
            self.wake_settings()
            self.assertTrue(VoiceSettings.load(self.paths).wake.enabled)
            self.eventually(lambda: self.controller.wake["state"] == "waiting")
            self.window.wake_toggle.click()
            self.eventually(lambda: self.controller.wake["state"] == "paused")
            self.assertIsNone(self.controller.standby)
            self.window.wake_toggle.click()
            self.eventually(lambda: self.controller.wake["state"] == "waiting")
            self.assertEqual(self.wait(self.controller.done, trigger.set)[0], "response")
            self.assertTrue(captured.is_set())
            self.assertEqual(heard, ["abra Matuto."])
            self.assertEqual(reviews, [])
            self.assertEqual(tool, [False])
            self.assertEqual(stt.return_value.transcribe.call_count, 1)
            self.assertGreaterEqual(listening.call_count, 2)
            model.assert_called_once()
            self.assertEqual(self.job("save_voice", {"wake": {"enabled": False}})[0], "admin_applied")
            self.assertEqual(self.controller.wake["state"], "disabled")
            model.return_value.close.assert_called_once()
            self.stop()

    def test_wake_discards_wake_only_and_manual_mode_requires_review(self):
        trigger = Event()
        audio = Audio(b"\xe8\x03" * 16000, 16000)

        def detect(detector, config, checkpoint, waiting, activate, emit):
            waiting()
            while not trigger.wait(.005):
                checkpoint()
            trigger.clear()
            return audio if activate() else None

        with (patch("interfaces.gui.controller.Matuto"),
              patch("interfaces.gui.controller.wait_for_wake", side_effect=detect),
              patch("interfaces.gui.controller.FasterWhisper") as stt,
              patch("core.agent.Agent.interact") as interact):
            self.wake_settings(auto_submit=False)
            stt.return_value.transcribe.return_value = Transcription(
                "Matuto.", "pt", 1, .1, .1, "fixture", "small", (), "completed",
                words=(Word(0, .2, "Matuto"), Word(.2, .8, "abra")))
            self.assertEqual(self.wait(self.controller.done, trigger.set), ("response", None))
            interact.assert_not_called()
            stt.return_value.transcribe.return_value = replace(stt.return_value.transcribe.return_value,
                                                              text="Matuto, abrir.")
            def discard(kind, payload):
                if kind == "review":
                    self.assertEqual(payload[1][0].text, "abrir.")
                    QTimer.singleShot(0, self.window.prompt.reject)
            self.controller.updated.connect(discard)
            self.addCleanup(self.controller.updated.disconnect, discard)
            self.assertEqual(self.wait(self.controller.done, trigger.set), ("response", None))
            interact.assert_not_called()
            self.stop()

    def test_shutdown_wake_at_each_stage(self):
        from core.interaction import Cancelled

        stages = iter(("waiting", "capture", "transcribe", "processing"))
        stage = "waiting"
        entered, released = Event(), Event()
        audio = Audio(b"\xe8\x03" * 16000, 16000)

        def block(checkpoint):
            entered.set()
            while True:
                sleep(.005)
                checkpoint()

        def detect(detector, config, checkpoint, waiting, activate, emit):
            try:
                waiting()
                if stage == "waiting":
                    block(checkpoint)
                if activate():
                    if stage == "capture":
                        block(checkpoint)
                    return audio
            finally:
                released.set()

        def transcribe(audio, checkpoint, *, word_timestamps):
            self.assertTrue(word_timestamps)
            self.assertTrue(released.is_set())
            if stage == "transcribe":
                block(checkpoint)
            return Transcription("Matuto, abrir.", "pt", 1, .1, .1, "fixture", "small", (), "completed",
                words=(Word(0, .2, "Matuto"), Word(.2, .8, "abra")))

        def process(agent, request, model, **kwargs):
            def checkpoint():
                if request.cancellation.is_set():
                    raise Cancelled()
            block(checkpoint)

        with (patch("interfaces.gui.controller.Matuto") as detector,
              patch("interfaces.gui.controller.wait_for_wake", side_effect=detect),
              patch("interfaces.gui.controller.FasterWhisper") as stt,
              patch("core.agent.Agent.interact", new=process)):
            stt.return_value.transcribe.side_effect = transcribe
            for stage in stages:
                with self.subTest(stage=stage):
                    entered.clear()
                    released.clear()
                    if stage == "waiting":
                        self.wake_settings()
                    else:
                        self.controller = type(self.controller)(self.paths, self.controller.thread.options)
                        self.window = type(self.window)(self.controller, self.window.set_theme)
                        self.window.show()
                        self.assertEqual(self.wait(self.controller.done)[0], "snapshot")
                    self.eventually(entered.is_set)
                    self.stop()
                    self.assertTrue(released.is_set())
                    self.assertIsNone(self.controller.thread.detector)
                    self.assertIsNone(self.controller.thread.recognizer)
            self.assertEqual(detector.return_value.close.call_count, 4)
            self.assertEqual(stt.return_value.close.call_count, 2)

    def test_markdown_table_and_list_are_isolated_and_copy_source(self):
        from PySide6.QtCore import QUrl

        transcript = self.window.chat
        source = ("| Django | FastAPI |\n| --- | --- |\n| ORM integrado | OpenAPI |\n\n"
                  "- Um item com **negrito**\n  - Item aninhado\n\n"
                  "```python\nprint('exemplo')\n```")
        transcript.append_entry("Assistente", source, markdown=True)
        transcript.append_entry("Você", "ola")
        transcript.append_entry("Assistente", "| tabela | inválida", markdown=True)
        self.assertIn("<table", transcript.toHtml())
        self.assertIn("| tabela | inválida", transcript.toPlainText())
        block = transcript.document().find("ola").block()
        self.assertIsNone(block.textList())
        transcript.activate(QUrl("assistente-copy:0"))
        self.assertEqual(self.app.clipboard().text(), source)
        self.assertNotIn("&#x20;", self.app.clipboard().text())

    def test_tool_card_expands_in_place(self):
        transcript = self.window.chat
        transcript.append_entry("Ferramenta concluída", card={"estado": "exemplo"})
        transcript.append_entry("Você", "Próxima mensagem")
        transcript.toggle_details(0)
        self.assertIn("exemplo", transcript.toPlainText())
        transcript.toggle_details(0)
        self.assertNotIn("exemplo", transcript.toPlainText())
        self.assertIn("Próxima mensagem", transcript.toPlainText())

    def test_external_config_change_expires_pending_gui_approval(self):
        from core.interaction import InteractionResponse
        from core.config_io import read_object

        actions = []
        def interact(agent, request, model, *, confirm, events):
            turn = TurnInteraction(request, request.session_id, events, confirm)
            if turn.authorize("abrir_site", {"url": "https://example.org/"}, "desktop.open_website", "web"):
                actions.append("executed")
            return InteractionResponse(request.request_id, request.session_id, "completed")

        def change_and_approve(kind, _):
            if kind == "permission":
                policies = read_object(self.paths.config / "permissions.json")
                policies["desktop"]["open_website"] = "deny"
                update_json(self.paths.config, "permissions", policies)
                QTimer.singleShot(0, lambda: self.window.prompt.commit(Decision.APPROVE))

        self.controller.updated.connect(change_and_approve)
        try:
            with patch("core.agent.Agent.interact", new=interact):
                kind, message = self.job("send", "Teste")
                self.assertEqual(kind, "error", message)
                self.assertIn("mudou", message)
                self.assertEqual(actions, [])
        finally:
            self.controller.updated.disconnect(change_and_approve)

    def test_admin_catalog_permissions_and_conflict(self):
        from core.config_io import read_object
        from core.permissions import Permissions

        kind, result = self.job("admin_view", ("skills", ""))
        self.assertEqual(kind, "admin_view", result)
        _, skills = result
        self.assertEqual(kind, "admin_view")
        self.assertIn("abrir_site", skills["desktop"]["ferramentas"])
        page = self.window.management
        page.navigate("skills")
        self.assertGreater(page.rows.topLevelItemCount(), 0)
        self.assertEqual(self.job("admin_apply", ("skills", {"desktop": False}))[0], "admin_applied")
        if self.controller.active:
            self.wait(self.controller.done)
        _, (_, tools) = self.job("admin_view", ("tools", ""))
        self.assertFalse(tools["abrir_site"]["habilitada"])
        self.assertEqual(self.job("admin_apply", ("tools", {"abrir_site": False}))[0], "admin_applied")
        _, (_, permissions) = self.job("admin_view", ("permissions", ""))
        self.assertIn("desktop.open_website", permissions)
        baseline = permissions["desktop.open_website"]["padrao"]
        external = read_object(self.paths.config / "tools.json")
        self.assertIn("abrir_site", external["disabled_tools"])
        update_json(self.paths.config, "tools", {**external, "groups": {"desktop": False}})
        self.assertEqual(self.job("admin_apply", ("permissions", {"desktop.open_website": "deny"}))[0], "error")
        self.job("admin_view", ("permissions", ""))
        self.assertEqual(self.job("admin_apply", ("permissions", {"desktop.open_website": "deny"}))[0], "admin_applied")
        policy = Permissions({}, path=self.paths.config / "permissions.json").describe("desktop.open_website")
        self.assertEqual(policy["efetiva"], "deny")
        _, (_, state) = self.job("admin_view", ("permissions", ""))
        self.assertEqual(state["desktop.open_website"]["padrao"], baseline)
        self.assertEqual(state["desktop.open_website"]["individual"], "deny")

    def test_management_checkboxes_persistence_cli_and_chat_navigation(self):
        from core.config_io import read_object
        from interfaces.gui.management import CHECK_COLUMN

        panel = self.window.management
        tools = read_object(self.paths.config / "tools.json")
        tools["skills"]["desktop"] = True
        update_json(self.paths.config, "tools", tools)
        self.window.chat.append_entry("Você", "Conversa preservada")
        skills_index = self.window.navigation.findData("skills")
        self.wait(self.controller.done, lambda: self.window.navigate(skills_index))
        self.assertTrue(self.window.sessions.isHidden())
        self.assertFalse(panel.apply.isEnabled())
        checkbox = lambda name: next(item for item in panel.rows.findItems(
            name, Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive, 1))
        item = checkbox("desktop")
        item.setCheckState(CHECK_COLUMN, Qt.CheckState.Unchecked)
        self.assertEqual(checkbox("desktop").text(CHECK_COLUMN), "Pendente")
        self.assertTrue(panel.apply.isEnabled())
        self.assertTrue(read_object(self.paths.config / "tools.json").get("skills", {}).get("desktop", True))
        panel.discard.click()
        self.assertEqual(checkbox("desktop").checkState(CHECK_COLUMN), Qt.CheckState.Checked)
        self.assertFalse(panel.discard.isEnabled())
        checkbox("desktop").setCheckState(CHECK_COLUMN, Qt.CheckState.Unchecked)
        self.assertEqual(self.wait(self.controller.done, lambda: panel.apply_pending(confirm=False))[0], "admin_applied")
        self.assertEqual(self.wait(self.controller.done)[0], "admin_view")
        self.assertFalse(panel.cache["skills"]["desktop"]["habilitada"])
        cli = [sys.executable, "main.py", "--mode", "installed", "--config-dir", str(self.paths.config),
               "--data-dir", str(self.paths.data), "--state-dir", str(self.paths.state), "--cache-dir", str(self.paths.cache)]
        import json
        output = subprocess.run([*cli, "skills", "info", "desktop"], check=True, capture_output=True, text=True)
        self.assertFalse(json.loads(output.stdout)["desktop"]["habilitada"])

        self.assertEqual(self.wait(self.controller.done, lambda: self.window.navigate(
            self.window.navigation.findData("tools")))[0], "admin_view")
        tool = panel.cache["tools"]["abrir_site"]
        self.assertTrue(tool["habilitada_individualmente"])
        self.assertIn("Skill desabilitada", tool["bloqueios"])
        self.assertFalse(tool["elegivel"])
        checkbox("abrir_site").setCheckState(CHECK_COLUMN, Qt.CheckState.Unchecked)
        self.assertEqual(self.wait(self.controller.done, lambda: panel.apply_pending(confirm=False))[0], "admin_applied")
        self.wait(self.controller.done)
        self.assertIn("abrir_site", read_object(self.paths.config / "tools.json")["disabled_tools"])
        output = subprocess.run([*cli, "tools", "info", "abrir_site"], check=True, capture_output=True, text=True)
        self.assertFalse(json.loads(output.stdout)["abrir_site"]["habilitada_individualmente"])
        subprocess.run([*cli, "skills", "enable", "desktop"], input="s\n", check=True, capture_output=True, text=True)
        self.job("admin_view", ("tools", ""))
        self.assertFalse(panel.cache["tools"]["abrir_site"]["habilitada_individualmente"])
        self.assertTrue(panel.cache["tools"]["abrir_site"]["skill_habilitada"])
        checkbox("abrir_site").setCheckState(CHECK_COLUMN, Qt.CheckState.Checked)
        self.assertEqual(self.wait(self.controller.done, lambda: panel.apply_pending(confirm=False))[0], "admin_applied")
        self.wait(self.controller.done)
        self.assertNotIn("abrir_site", read_object(self.paths.config / "tools.json")["disabled_tools"])
        subprocess.run([*cli, "tools", "disable", "abrir_site"], input="s\n", check=True, capture_output=True, text=True)
        self.job("admin_view", ("tools", ""))
        self.assertFalse(panel.cache["tools"]["abrir_site"]["habilitada_individualmente"])
        self.window.navigate(0)
        self.assertFalse(self.window.sessions.isHidden())
        self.assertIn("Conversa preservada", self.window.chat.toPlainText())

    def test_navigation_with_pending_changes_save_discard_or_stay(self):
        from PySide6.QtWidgets import QMessageBox
        from interfaces.gui.management import CHECK_COLUMN

        index = self.window.navigation.findData("skills")
        self.wait(self.controller.done, lambda: self.window.navigate(index))
        panel = self.window.management
        item = panel.rows.topLevelItem(0)
        initial = item.checkState(CHECK_COLUMN)
        opposite = Qt.CheckState.Unchecked if initial == Qt.CheckState.Checked else Qt.CheckState.Checked
        item.setCheckState(CHECK_COLUMN, opposite)
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Cancel):
            self.window.navigate(0)
        self.assertEqual(self.window.navigation_index, index)
        self.assertTrue(panel.apply.isEnabled())
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Discard):
            self.window.navigate(0)
        self.assertFalse(panel.pending)
        self.window.navigate(index)
        self.assertEqual(panel.rows.topLevelItem(0).checkState(CHECK_COLUMN), initial)
        panel.rows.topLevelItem(0).setCheckState(CHECK_COLUMN, opposite)
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Save):
            self.assertEqual(self.wait(self.controller.done, lambda: self.window.navigate(0))[0], "admin_applied")
        self.assertEqual(self.wait(self.controller.done)[0], "admin_view")
        self.assertEqual(self.window.navigation_index, 0)
        self.window.navigate(index)
        self.assertEqual(panel.rows.topLevelItem(0).checkState(CHECK_COLUMN), opposite)

    def test_help_command_catalog_and_clipboard(self):
        from interfaces.gui.administration import terminal_text

        with patch.dict(os.environ, {"PYTHON_COLORS": "1", "FORCE_COLOR": "1"}):
            _, (_, groups) = self.job("admin_view", ("help", ""))
        help_rows = groups["CLI administrativa"]
        self.assertIn("assistente voice model info", help_rows)
        self.assertNotIn("\x1b", str(help_rows))
        self.assertEqual(terminal_text("\x1b[1;34mA\x1b[0m\x1b]8;;https://example.test\x07B\x1b]8;;\x07"), "AB")
        panel = self.window.management
        panel.navigate("help")
        items = panel.rows.findItems("assistente voice model info", Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive)
        panel.rows.setCurrentItem(items[0])
        panel.copy_details()
        self.assertEqual(QApplication.clipboard().text(), "assistente voice model info --help")

    def test_close_repeated_real_playwright_driver_without_async_errors(self):
        from importlib.util import find_spec
        if find_spec("playwright") is None:
            self.skipTest("Playwright ausente")
        result = subprocess.run([sys.executable, "-m", "unittest", "test_gui.GuiTest.check_playwright_shutdown"],
                                cwd=Path(__file__).parent, env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
                                capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr[-4000:])

    def check_playwright_shutdown(self):
        from importlib.util import find_spec
        if find_spec("playwright") is None:
            self.skipTest("Playwright ausente")
        import asyncio
        import contextlib
        import io
        from interfaces.gui import administration
        from interfaces.gui.controller import Controller
        from interfaces.gui.main_window import MainWindow
        from interfaces.gui.theme import theme
        from playwright.sync_api import sync_playwright

        loops = []

        def start_driver(worker, page, query):
            if page == "diagnostics":
                browser = worker.runtime.web.browser
                browser.driver = sync_playwright().start()
                loops.append(asyncio.get_running_loop())
                self.assertTrue(browser.driver.chromium.executable_path)
            return original(worker, page, query)

        original = administration.view
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), patch.object(administration, "view", side_effect=start_driver):
            for cycle in range(3):
                if cycle:
                    self.controller = Controller(
                        self.paths, Namespace(agent=None, temporary=True, model=None, resume=None, read_memories=False))
                    self.window = MainWindow(self.controller, theme(self.app))
                    self.window.show()
                    self.assertEqual(self.wait(self.controller.done)[0], "snapshot")
                self.assertEqual(self.job("admin_view", ("diagnostics", ""))[0], "admin_view")
                self.wait(self.controller.stopped, self.window.close)
                self.assertTrue(self.controller.thread.wait(2000))
                self.assertTrue(self.window.ready_to_close)
                self.assertFalse(self.controller.submit("init"))
                self.assertTrue(loops[-1].is_closed())
                self.assertFalse(asyncio.all_tasks(loops[-1]))
        for message in ("_PidfdChildWatcher", "no running event loop", "Task was destroyed", "Falha no encerramento"):
            self.assertNotIn(message, errors.getvalue()[-4000:])

    @unittest.skipUnless(os.environ.get("BROWSER_INTEGRATION") == "1", "integração Chromium opcional")
    def test_close_after_search_navigation_and_diagnostics(self):
        from browser_fixture import serve
        from interfaces.gui import administration
        from internet.search import SearchManager, SearchQuery, WikimediaProvider
        from internet.security import NetworkPolicy
        from time import monotonic

        origin, requests = serve(self, lambda path: ("application/json", '{"pages":[{"title":"Fixture","key":"Fixture"}]}')
                                  if path.startswith("/api") else ("text/html", "<title>Fixture GUI</title>"))
        original = administration.view

        def exercise(worker, page, query):
            web = worker.runtime.web
            policy = NetworkPolicy([origin])
            browser = web.browser
            browser.policy = web.http.policy = policy
            browser.binaries = Path(os.environ.get("TEST_BROWSER_BINARIES", Path(__file__).resolve().parents[1] / "data/playwright"))
            browser.native_configured, browser.headless, browser.channel = True, True, None
            provider = WikimediaProvider(web.http)
            get = web.http.get
            with patch.object(web.http, "get", side_effect=lambda _, **options: get(origin + "/api", **options)):
                found = SearchManager([provider], interval=0).query(SearchQuery("Fixture"), monotonic() + 5)
            self.assertEqual(found[0]["titulo"], "Fixture")
            browser.browse("navigate", url=origin)
            self.assertEqual(browser.diagnostic()["titulo"], "Fixture GUI")
            return original(worker, page, query)

        import contextlib
        import io
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), patch.object(administration, "view", side_effect=exercise):
            self.assertEqual(self.job("admin_view", ("diagnostics", ""))[0], "admin_view")
            self.wait(self.controller.stopped, self.window.close)
        self.assertTrue(any(path.startswith("/api") for path in requests))
        self.assertIn("/", requests)
        self.assertNotRegex(errors.getvalue(), "no running event loop|Task was destroyed|Falha no encerramento")

    def test_web_admin_publishes_settings_with_diagnostics(self):
        from core.configuration import Configuration

        _, (_, rows) = self.job("admin_view", ("web", ""))
        before = rows["Configuração web"]
        self.assertFalse(before["accept_native_network_risk"])
        self.assertIn("google", before["sites"])
        changes = {"enabled": True, "grupo.web_report": False}
        self.assertEqual(self.job("admin_apply", ("web", changes))[0], "admin_applied")
        config = Configuration(self.paths)
        self.assertTrue(config.internet["enabled"])
        self.assertFalse(config.groups["web_report"])
        self.assertFalse(config.internet["accept_native_network_risk"])
        _, (_, report) = self.job("admin_view", ("diagnostics", ""))
        web = report["capacidades_web"]
        self.assertEqual(web["perfil_ativo"], "personal")
        self.assertEqual(web["aceite_rede_nativa"], "pendente")
        self.assertIn("playwright", web["modulos"])
        self.assertIn("browser.navigate_public", web["permissoes_por_operacao"])

    def test_admin_edit_agents_models_and_manage_memory(self):
        _, (_, agents) = self.job("admin_view", ("agents", ""))
        self.assertIn("prompt", agents["personal"])
        self.assertEqual(self.job("admin_apply", ("agents", ("personal", {"description": "Teste"})))[0], "admin_applied")
        _, (_, models) = self.job("admin_view", ("models", ""))
        model = "ollama_local/fixture"
        self.assertIn(model, models)
        self.assertEqual(self.job("admin_apply", ("models", ("models", model, {"temperature": .4})))[0], "admin_applied")
        from core.configuration import Configuration
        self.assertEqual(Configuration(self.paths).models[model].temperature, .4)
        self.job("persistent")
        def approve(kind, payload):
            if kind == "permission":
                QTimer.singleShot(0, lambda: self.window.prompt.commit(Decision.APPROVE))
        self.controller.updated.connect(approve)
        try:
            self.assertEqual(self.job("memory_action", ("salvar_memoria", {"categoria": "note", "conteudo": "Exemplo"}))[0], "admin_applied")
            _, (_, entries) = self.job("admin_view", ("memory", "Exemplo"))
            identity, entry = next(iter(entries.items()))
            self.assertEqual(entry["sources"][0]["origin"], "manual")
            self.assertEqual(self.job("memory_action", ("excluir_memoria", {"id": identity}))[0], "admin_applied")
        finally:
            self.controller.updated.disconnect(approve)

    def test_voice_test_does_not_create_turn(self):
        from voice.interaction import listen
        from unittest.mock import Mock

        audio = Audio(b"\x01\x00" * 16000, 16000)
        result = Transcription("Teste", "pt", 1, .1, .1, "fixture", "small", (), "ok")
        with (patch("interfaces.gui.controller.FasterWhisper") as model,
              patch("interfaces.gui.controller.listen", side_effect=lambda *a, **kw: listen(*a, **kw, record=Mock(return_value=audio))),
              patch("core.agent.Agent.interact") as agent):
            model.return_value.transcribe.return_value = result
            self.assertEqual(self.job("voice_test"), ("voice_test", result))
            agent.assert_not_called()
        self.assertFalse(self.paths.data.exists())

    def test_preferences_and_legacy_absence(self):
        from interfaces.gui.preferences import Preferences
        config = self.paths.config
        (config / "gui.json").unlink()
        self.assertEqual(Preferences.load(config), Preferences())
        voice = (config / "voice.json").read_bytes()
        update = replace(self.window.preferences, theme="system", font_size=12)
        self.assertEqual(self.job("preferences", update), ("preferences", update))
        self.assertEqual(Preferences.load(config), update)
        self.assertEqual((config / "voice.json").read_bytes(), voice)
