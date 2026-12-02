from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from unittest import TestCase
from unittest.mock import Mock, patch

from core.exceptions import AssistenteError
from core.paths import RuntimePaths
from internet.security import NetworkError
from voice.models import HubPolicy, ModelCancelled, ModelIntegrityError, cached_model, inspect, location, lock, manage
from voice.settings import VoiceSettings

CONTENTS = {"config.json": b"config", "model.bin": b"weights", "tokenizer.json": b"tokenizer", "vocabulary.txt": b"vocabulary"}
FILES = {name: (len(data), sha256(data).hexdigest()) for name, data in CONTENTS.items()}


class VoiceModelTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"XDG_DATA_HOME": str(self.root / "xdg"),
                                                  "HF_HUB_CACHE": str(self.root / "hub")}))
        self.enterContext(patch.dict("voice.models.CATALOG", {"base": ("Systran/fixture", "revision", FILES)}))
        self.loader = self.enterContext(patch("voice.models.load"))
        self.transfer = self.enterContext(patch("voice.models.HubClient.open", side_effect=self.response))
        self.paths = RuntimePaths.select("development", root=self.root / "checkout")
        self.config = VoiceSettings(model="base")
        self.target = location(self.paths, "base")

    @staticmethod
    @contextmanager
    def response(url, **kwargs):
        yield url, {}, iter((CONTENTS[url.rsplit("/", 1)[1]],))

    def run_model(self, operation, **kwargs):
        return manage(self.paths, self.config, operation, "base", **kwargs)

    def test_download_load_verify_and_persist_between_modes(self):
        progress = Mock()
        self.assertEqual(inspect(self.paths, "base")["estado"], "ausente")
        self.assertTrue(self.run_model("download", progress=progress)["instalado"])
        self.loader.assert_called_once()
        total = sum(map(len, CONTENTS.values()))
        progress.assert_any_call("baixando", total, total)
        other = RuntimePaths.select("installed", root=self.root / "fresh")
        self.assertEqual(location(other, "base"), self.target)
        self.assertTrue(inspect(other, "base")["instalado"])
        self.assertTrue(self.run_model("verify")["instalado"])
        (self.target / "model.bin").write_bytes(b"x" * len(CONTENTS["model.bin"]))
        with self.assertRaises(ModelIntegrityError):
            self.run_model("verify")
        self.assertEqual(inspect(other, "base")["estado"], "incompleto")
        self.assertTrue(self.run_model("repair")["instalado"])
        self.assertEqual(self.run_model("remove")["estado"], "ausente")

    def test_cancel_partial_space_failure_and_lock(self):
        def cancel_on_transfer(state, received, total):
            if state == "baixando":
                self.cancelled = True

        self.cancelled = False

        def checkpoint():
            if self.cancelled:
                raise ModelCancelled("Cancelado")

        with self.assertRaises(ModelCancelled):
            self.run_model("download", progress=cancel_on_transfer, checkpoint=checkpoint)
        self.assertEqual(inspect(self.paths, "base")["estado"], "ausente")
        self.assertTrue(self.run_model("download")["instalado"])
        original = self.target.stat().st_ino

        @contextmanager
        def truncated(*args, **kwargs):
            yield "", {}, iter((b"x",))

        with patch("voice.models.HubClient.open", side_effect=truncated), self.assertRaisesRegex(AssistenteError, "Download incompleto"):
            self.run_model("repair")
        with patch("voice.models.disk_usage", return_value=Mock(free=0)), self.assertRaisesRegex(AssistenteError, "Espaço insuficiente"):
            self.run_model("repair")
        with lock(self.target), self.assertRaisesRegex(AssistenteError, "em andamento"):
            self.run_model("remove")
        self.assertEqual(self.target.stat().st_ino, original)
        self.assertTrue(inspect(self.paths, "base")["instalado"])

    def test_reuses_hub_snapshot_without_network_and_leaves_source(self):
        cache = self.root / "hub/models--Systran--fixture/snapshots/revision"
        cache.mkdir(parents=True)
        for name, payload in CONTENTS.items():
            (cache / name).write_bytes(payload)
        self.assertEqual(cached_model("base"), cache)
        self.run_model("download")
        self.transfer.assert_not_called()
        self.assertEqual((cache / "model.bin").stat().st_ino, (self.target / "model.bin").stat().st_ino)
        self.run_model("remove")
        self.assertTrue((cache / "model.bin").is_file())

    def test_retries_interrupted_file_and_finishes_with_exact_progress(self):
        attempts = 0

        @contextmanager
        def interrupted(url, **kwargs):
            nonlocal attempts
            if url.endswith("/model.bin"):
                attempts += 1
                if attempts == 1:
                    def partial():
                        yield b"we"
                        raise NetworkError("Interrupção simulada", "leitura", "falha_transporte")

                    yield url, {}, partial()
                    return
            with self.response(url, **kwargs) as response:
                yield response

        self.transfer.side_effect = interrupted
        progress = Mock()
        self.assertTrue(self.run_model("download", progress=progress)["instalado"])
        self.assertEqual(attempts, 2)
        progress.assert_any_call("repetindo transferência de model.bin", len(CONTENTS["config.json"]), sum(map(len, CONTENTS.values())))

    def test_download_policy_limits_signed_redirects(self):
        self.assertEqual(HubPolicy.parts("https://us.aws.cdn.hf.co/file?Signature=public-signature")[1], "us.aws.cdn.hf.co")
        for url in ("http://us.aws.cdn.hf.co/file", "https://127.0.0.1/file", "https://huggingface.co/file?token=secret"):
            with self.assertRaises(AssistenteError):
                HubPolicy.parts(url)


class VoiceModelQtTests(TestCase):
    def test_cancel_from_qt_timer_while_download_is_running(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtCore import QTimer
            from PySide6.QtWidgets import QApplication, QMessageBox
            from interfaces.gui.voice_models import ModelManager
        except ImportError:
            self.skipTest("PySide6 não instalado")

        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as temp:
            with patch.dict(os.environ, {"XDG_DATA_HOME": temp}):
                paths = RuntimePaths.select("development", root=Path(temp) / "checkout")
            manager = ModelManager(None, paths, VoiceSettings(), "base")

            def running(paths, config, operation, name, checkpoint, progress):
                progress("baixando", 50, 100)
                for _ in range(100):
                    checkpoint()
                    sleep(0.01)
                self.fail("O cancelamento não chegou à thread do modelo")

            def stop_after_progress():
                if manager.progress.value() == 50:
                    timer.stop()
                    manager.cancel.click()

            timer = QTimer(manager)
            timer.timeout.connect(stop_after_progress)
            with patch("interfaces.gui.voice_models.manage", side_effect=running), \
                    patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                manager.start("download")
                manager.job.finished.connect(manager.reject)
                timer.start(10)
                manager.exec()
            self.assertEqual(manager.status.text(), "Operação cancelada.")
            self.assertIsNone(manager.job)
            app.processEvents()
