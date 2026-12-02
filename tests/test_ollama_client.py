import json
import unittest
from unittest.mock import patch

from core.exceptions import ProviderError, ProviderHTTPError
from core.inference import Model
from providers.ollama import OllamaProvider

MODEL = Model("qwen3.5:9b", 0.2, 8192, 4096, "2m", False)


class OllamaTest(unittest.TestCase):
    def setUp(self):
        self.client = OllamaProvider("http://127.0.0.1:11434", 2)

    @patch("providers.http.http.client.HTTPConnection")
    def test_native_request_and_metrics(self, connection):
        http = connection.return_value
        response = http.getresponse.return_value
        response.status = 200
        message = {"role": "assistant", "content": "", "tool_calls": [
            {"id": "abc", "function": {"index": 0, "name": "buscar", "arguments": {}}}]}
        response.read.return_value = json.dumps({"message": message, "done": True, "eval_count": 7}).encode()
        messages = [{"role": "tool", "tool_name": "buscar", "content": "{}"}]
        definitions = [{"name": "buscar", "description": "Busca.", "parameters": {}}]
        answer = self.client.chat(MODEL, messages, definitions)
        method, path, body, _ = http.request.call_args.args
        self.assertEqual((method, path), ("POST", "/api/chat"))
        self.assertEqual(json.loads(body), {"model": MODEL.name, "messages": messages, "tools": [{"type": "function", "function": definitions[0]}], "stream": False,
                                          "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": 4096},
                                          "keep_alive": "2m", "think": False})
        del message["tool_calls"][0]["function"]["index"]
        self.assertEqual(answer.message, message)
        self.assertEqual(answer.metrics, {"output_tokens": 7})
        http.close.assert_called_once()

    @patch("providers.http.http.client.HTTPConnection")
    def test_transport_errors(self, connection):
        http = connection.return_value
        http.request.side_effect = TimeoutError
        with self.assertRaisesRegex(ProviderError, "Tempo limite"):
            self.client.version()
        http.request.side_effect = None
        response = http.getresponse.return_value
        response.status = 503
        with self.assertRaisesRegex(ProviderError, "HTTP 503"):
            self.client.version()
        response.status = 200
        response.read.return_value = b"{invalid"
        with self.assertRaisesRegex(ProviderError, "JSON"):
            self.client.version()

    def test_invalid_message(self):
        for value in ({}, {"done": True, "message": {"role": "assistant", "tool_calls": [{"function": {"name": "x", "arguments": "[]"}}]}}):
            with self.subTest(value=value), patch.object(self.client, "_request", return_value=value):
                with self.assertRaises(ProviderError):
                    self.client.chat(MODEL, [], [])

    def test_models_version_and_loopback(self):
        with patch.object(self.client, "_request", side_effect=[{"models": [{"name": MODEL.name}]}, {"version": "1"}]):
            self.assertEqual(self.client.list_models(), [MODEL.name])
            self.assertEqual(self.client.version(), "1")
        with self.assertRaises(ValueError):
            OllamaProvider("http://8.8.8.8", 1)

    def test_unload_tolerates_missing_model(self):
        with patch.object(self.client, "_request", side_effect=ProviderHTTPError(404, "/api/chat")):
            self.client.unload(MODEL)
        with patch.object(self.client, "_request", side_effect=ProviderHTTPError(503, "/api/chat")):
            with self.assertRaises(ProviderHTTPError):
                self.client.unload(MODEL)

    def test_invalid_values_in_chat(self):
        for arguments in ({"n": float("inf")}, {"s": chr(0xD800)}):
            message = {"role": "assistant", "tool_calls": [{"function": {"name": "x", "arguments": arguments}}]}
            with patch.object(self.client, "_request", return_value={"message": message, "done": True}):
                with self.assertRaises(ProviderError):
                    self.client.chat(MODEL, [], [])


class OllamaInstallationTest(unittest.TestCase):
    def test_doctor_catalog_empty_multiple_missing_refused_and_timeout(self):
        from core.models import Models
        from interfaces.admin import provider_catalog
        from providers.registry import Providers

        providers = Providers({"default": "fixture", "providers": {"fixture": {
            "type": "ollama", "endpoint": "http://localhost:18123", "timeout_seconds": 17,
        }}})
        models = Models({"roles": {"default": "fixture/antigo"}}, providers)
        with patch("providers.http.http.client.HTTPConnection") as connect:
            conn = connect.return_value
            response = conn.getresponse.return_value
            response.status = 200
            for names in ([], ["um:latest", "dois:latest"]):
                with self.subTest(names=names):
                    response.read.return_value = json.dumps({"models": [{"name": name} for name in names]}).encode()
                    report = provider_catalog(models, probe=True)["fixture"]
                    self.assertEqual(report["estado"], "consultado")
                    self.assertEqual(report["modelos"], sorted("fixture/" + name for name in names))
                    self.assertEqual(report["configurados_ausentes"], ["fixture/antigo"])
                    connect.assert_called_with("127.0.0.1", 18123, timeout=4)
                    self.assertEqual(conn.request.call_args.args[:2], ("GET", "/api/tags"))
            for error, message in ((ConnectionRefusedError(), "Conexão recusada"), (TimeoutError(), "Tempo limite")):
                with self.subTest(error=type(error)):
                    conn.request.side_effect = error
                    report = provider_catalog(models, probe=True)["fixture"]
                    self.assertEqual(report["estado"], "indisponível")
                    self.assertIn(message, report["motivo"])
                    self.assertIsNone(report["configurados_ausentes"])
            conn.request.side_effect = None
            self.assertEqual(provider_catalog(models)["fixture"]["estado"], "consultado")
