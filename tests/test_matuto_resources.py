from argparse import Namespace
from contextlib import contextmanager
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from core.exceptions import AssistenteError
from core.paths import RuntimePaths
from voice import matuto_resources as matuto


class MatutoResourceTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.paths = RuntimePaths.select("installed", Namespace(data_dir=str(root / "data")))
        self.source = matuto.model_source(self.paths, "matuto")

    @skipUnless(find_spec("onnxruntime"), "ONNX Runtime opcional")
    def test_native_classifier_and_component_diagnosis(self):
        self.assertEqual(matuto.model_source(self.paths, matuto.LEGACY_DEFAULT), self.source)
        report = matuto.report(self.paths, "matuto")
        self.assertFalse(report["disponivel"])
        classifier = report["componentes"]["matuto.onnx"]
        self.assertEqual((classifier["versao"], classifier["onnx"]), ("0.3.0", "carregável em CPU"))
        path = self.source["embedding_model.onnx"]
        path.parent.mkdir(parents=True)
        path.write_bytes(b"corrompido")
        report = matuto.report(self.paths, "matuto")
        self.assertEqual(report["componentes"]["embedding_model.onnx"]["integridade"], "divergente do catálogo")
        self.assertEqual(report["componentes"]["melspectrogram.onnx"]["integridade"], "ausente")

    def test_preparation_validates_before_publishing_and_reuses_healthy_files(self):
        contents = {name: name.encode() for name in matuto.EXTRACTORS}
        catalog = {name: (len(data), sha256(data).hexdigest()) for name, data in contents.items()}
        corrupt = {"embedding_model.onnx"}

        @contextmanager
        def download(url, **kwargs):
            name = url.rsplit("/", 1)[-1]
            yield url, {}, iter((b"corrompido" if name in corrupt else contents[name],))

        def validates(backend, name, path, *, pinned):
            matuto.read_verified(path, name)

        with (patch.dict(matuto.COMPONENTS, catalog), patch.object(matuto, "runtime"),
              patch.object(matuto, "session", side_effect=validates),
              patch.object(matuto.ReleaseClient, "open", side_effect=download) as transport):
            with self.assertRaisesRegex(AssistenteError, "SHA-256"):
                matuto.prepare(self.paths)
            self.assertTrue(all(not self.source[name].exists() for name in matuto.EXTRACTORS))
            corrupt.clear()
            self.assertTrue(matuto.prepare(self.paths))
            self.assertFalse(matuto.needs_preparation(self.paths))
            transport.reset_mock()
            self.assertFalse(matuto.prepare(self.paths))
            transport.assert_not_called()
            self.source["embedding_model.onnx"].write_bytes(b"corrompido")
            self.assertTrue(matuto.prepare(self.paths))
            transport.assert_called_once()

    def test_release_redirect_policy(self):
        cdn = "https://release-assets.githubusercontent.com/file?sig=public-signature"
        self.assertEqual(matuto.ReleasePolicy.parts(cdn)[1], "release-assets.githubusercontent.com")
        for url in ("http://github.com/dscripka/openWakeWord/releases/download/model",
                    "https://github.com/other/project/releases/download/model",
                    "https://127.0.0.1/model"):
            with self.assertRaises(AssistenteError):
                matuto.ReleasePolicy.parts(url)
