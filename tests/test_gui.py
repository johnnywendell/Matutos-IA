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
from unittest.mock import patch

from core.exceptions import AssistenteError, ProviderError
from core.inference import ChatResponse
from core.installation import seed, update_json
from core.interaction import Decision, TurnInteraction
from core.paths import RuntimePaths
from voice.audio import Audio
from voice.stt import Transcription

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
from main import main
with patch('builtins.input', return_value='/exit'):
    assert main() == 0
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
