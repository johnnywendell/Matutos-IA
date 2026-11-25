import json
import unittest
from unittest.mock import patch

from core.exceptions import OllamaError, OllamaHTTPError
from core.ollama_client import Model, OllamaClient

MODEL = Model("qwen3.5:9b", 0.2, 8192, 4096, "2m", False)


class OllamaTest(unittest.TestCase):
    def setUp(self):
        self.client = OllamaClient("http://127.0.0.1:11434", 2)

    @patch("core.ollama_client.http.client.HTTPConnection")
    def test_native_request_and_metrics(self, connection):
        http = connection.return_value
        response = http.getresponse.return_value
        response.status = 200
        message = {"role": "assistant", "content": "", "tool_calls": [
            {"id": "abc", "function": {"index": 0, "name": "buscar", "arguments": {}}}]}
        response.read.return_value = json.dumps({"message": message, "done": True, "eval_count": 7}).encode()
        messages = [{"role": "tool", "tool_name": "buscar", "content": "{}"}]
        definitions = [{"type": "function"}]
        answer = self.client.chat(MODEL, messages, definitions)
        method, path, body, _ = http.request.call_args.args
        self.assertEqual((method, path), ("POST", "/api/chat"))
        self.assertEqual(json.loads(body), {"model": MODEL.name, "messages": messages, "tools": definitions, "stream": False,
                                          "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": 4096},
                                          "keep_alive": "2m", "think": False})
        self.assertEqual(answer.message, message)
        self.assertEqual(answer.metrics, {"eval_count": 7})
        http.close.assert_called_once()

    @patch("core.ollama_client.http.client.HTTPConnection")
    def test_transport_errors(self, connection):
        http = connection.return_value
        http.request.side_effect = TimeoutError
        with self.assertRaisesRegex(OllamaError, "Tempo limite"):
            self.client.version()
        http.request.side_effect = None
        response = http.getresponse.return_value
        response.status = 503
        with self.assertRaisesRegex(OllamaError, "HTTP 503"):
            self.client.version()
        response.status = 200
        response.read.return_value = b"{invalid"
        with self.assertRaisesRegex(OllamaError, "JSON"):
            self.client.version()

    def test_invalid_message(self):
        for value in ({}, {"done": True, "message": {"role": "assistant", "tool_calls": [{"function": {"name": "x", "arguments": "[]"}}]}}):
            with self.subTest(value=value), patch.object(self.client, "_request", return_value=value):
                with self.assertRaises(OllamaError):
                    self.client.chat(MODEL, [], [])

    def test_models_version_and_loopback(self):
        with patch.object(self.client, "_request", side_effect=[{"models": [{"name": MODEL.name}]}, {"version": "1"}]):
            self.assertEqual(self.client.list_models(), [MODEL.name])
            self.assertEqual(self.client.version(), "1")
        with self.assertRaises(ValueError):
            OllamaClient("http://8.8.8.8", 1)

    def test_unload_tolerates_missing_model(self):
        with patch.object(self.client, "_request", side_effect=OllamaHTTPError(404, "/api/chat")):
            self.client.unload(MODEL)
        with patch.object(self.client, "_request", side_effect=OllamaHTTPError(503, "/api/chat")):
            with self.assertRaises(OllamaHTTPError):
                self.client.unload(MODEL)

    def test_invalid_values_in_chat(self):
        for arguments in ({"n": float("inf")}, {"s": chr(0xD800)}):
            message = {"role": "assistant", "tool_calls": [{"function": {"name": "x", "arguments": arguments}}]}
            with patch.object(self.client, "_request", return_value={"message": message, "done": True}):
                with self.assertRaises(OllamaError):
                    self.client.chat(MODEL, [], [])
