import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

from core.configuration import Configuration
from core.exceptions import AssistenteError, ProviderError
from harness_fixture import ROOT, read_config
from harness_fixture import build_cli
from providers.openai_compatible import OpenAICompatibleProvider


def reply(text=None, *calls):
    return {"choices": [{"message": {"role": "assistant", "content": text, "tool_calls": list(calls),
                                   "reasoning_content": "privado"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 30, "completion_tokens": 5}}


def call(identifier, name, arguments):
    return {"id": identifier, "type": "function", "function": {"name": name, "arguments": arguments}}


class ProviderTest(unittest.TestCase):
    def config(self, folder=None):
        def read(path):
            data = read_config(path)
            if path == "config/providers.json":
                data["providers"]["compatible_local"]["enabled"] = True
            elif path == "config/models.json":
                data["profiles"]["compatible_local/fixture/chat"] = {"capabilities": {"tools": True}}
                data["roles"]["fast"] = "compatible_local/fixture/chat"
            elif path == "config/agents.json":
                data["agents"]["fixture"] = {"name": "Fixture", "prompt_file": "config/prompts/personal.md",
                                             "model_role": "fast", "tools": ["obter_informacoes_sistema", "executar_comando"],
                                             "permissions": {"executar_comando": "deny"}}
            elif path == "config/tools.json":
                data["disabled_tools"] = ["abrir_site"]
            elif path == "config/settings.json" and folder:
                data["database_path"] = str(Path(folder) / "test.db")
            return data
        return read

    def test_chat_round_trip_persists_ids_and_central_policy(self):
        with tempfile.TemporaryDirectory() as folder, patch("core.runtime.configure"), patch("main.notify"):
            config = Configuration(ROOT, self.config(folder))
            cli = build_cli(Namespace(temporary=False, read_memories=False, model=None, resume=None),
                            configuration=config, agent_id="fixture")
            compatible = config.providers.get("compatible_local")
            with patch.object(compatible, "_request", side_effect=[
                    {"id": "fixture/chat"},
                    reply(None, call("a", "obter_informacoes_sistema", '{"section":"ram"}'),
                          call("b", "executar_comando", '{"command":"uname","cwd":"~"}'),
                          call("c", "abrir_site", '{"url":"https://example.org/"}'),
                          call("d", "obter_informacoes_sistema", '{"extra":true}')),
                    reply("Concluído")]) as request:
                self.assertEqual(cli.response("Teste controlado."), "Concluído")
                sent = request.call_args.args[1]
                results = [message for message in sent["messages"] if message["role"] == "tool"]
                self.assertEqual([message["tool_call_id"] for message in results], ["a", "b", "c", "d"])
                parameters = sent["tools"][0]["function"]["parameters"]
                self.assertEqual(parameters["required"], ["section"])
                self.assertIn("gpu", parameters["properties"]["section"]["enum"])
                values = [json.loads(message["content"]) for message in results]
                self.assertGreater(values[0]["ram"]["total_visivel"], 0)
                for result in values[1:]:
                    self.assertIs(result["ok"], False)
                history = cli.manager.messages.history(cli.manager.active)[0][1]
                self.assertEqual([message["tool_call_id"] for message in history if message["role"] == "tool"],
                                 ["a", "b", "c", "d"])
                self.assertNotIn("privado", repr(history))
                self.assertEqual(cli.manager.metrics.requests(cli.manager.active)[0]["output_tokens"], 5)
                self.assertIsNone(cli.manager.metrics.requests(cli.manager.active)[0]["total_seconds"])
            with self.assertRaisesRegex(AssistenteError, "indisponível"):
                cli.agent.registry.execute("abrir_site", {"url": "https://example.org/"}, {"abrir_site"}, cli.agent.permissions)

    def test_discovery_ambiguity_chat_only_and_no_provider_fallback(self):
        config = Configuration(ROOT, self.config())
        native = config.providers.get("ollama_local")
        compatible = config.providers.get("compatible_local")
        with patch.object(native, "list_models", return_value=["fixture/chat"]), patch.object(
                compatible, "list_models", return_value=["extra", "fixture/chat"]):
            self.assertEqual(config.models.refresh(), {})
        with self.assertRaisesRegex(AssistenteError, "ambíguo"):
            config.models.select("fixture/chat")
        with self.assertRaisesRegex(AssistenteError, "não apareceu"):
            config.models.select("9b")
        cli = build_cli(Namespace(temporary=True, read_memories=False, model="extra", resume=None),
                        configuration=config, agent_id="fixture")
        with patch.object(native, "chat") as fallback, patch.object(compatible, "_request", side_effect=[
                {"id": "extra"}, reply('{"tool":"executar_comando"}'), ProviderError("Falha de teste.")]) as request:
            self.assertEqual(cli.response("Teste textual"), '{"tool":"executar_comando"}')
            self.assertNotIn("tools", request.call_args.args[1])
            with self.assertRaisesRegex(ProviderError, "Falha de teste"):
                cli.response("Teste de falha")
            fallback.assert_not_called()
        with patch.object(native, "list_models", return_value=["qwen3.5:9b"]), patch.object(
                compatible, "list_models", return_value=[]):
            self.assertEqual(config.models.refresh(), {})
        with self.assertRaisesRegex(AssistenteError, "não apareceu"):
            cli.model()
        cli.change_model("9b")
        self.assertEqual(cli.model().identity, "ollama_local/qwen3.5:9b")

    def test_switching_agent_uses_its_profile_and_isolates_history(self):
        with tempfile.TemporaryDirectory() as folder, patch("core.runtime.configure"), redirect_stdout(StringIO()):
            config = Configuration(ROOT, self.config(folder))
            cli = build_cli(Namespace(temporary=False, read_memories=False, model=None, resume=None), configuration=config)
            original = cli.manager.active
            cli.command("/agent fixture")
            self.assertEqual(cli.model().identity, "compatible_local/fixture/chat")
            self.assertEqual(cli.agent.allowed, {"obter_informacoes_sistema", "executar_comando"})
            self.assertEqual(cli.agent.permissions.describe("terminal.execute")["efetiva"], "deny")
            with self.assertRaises(AssistenteError):
                cli.manager.sessions.get(original)
            cli.command("/agent personal")
            cli.command(f"/resume {original}")
            self.assertEqual(cli.manager.active, original)

    def test_malformed_calls_and_image_encoding(self):
        client = OpenAICompatibleProvider("http://127.0.0.1:11434/v1", 5)
        config = Configuration(ROOT, self.config())
        model = config.models.role("fast")
        messages = [{"role": "user", "content": "imagem", "images": ["iVBORw0KGgoAAAANSUhEUg=="]}]
        with patch.object(client, "_request", return_value=reply("imagem")) as request:
            client.chat(model, messages, [])
            parts = request.call_args.args[1]["messages"][0]["content"]
            self.assertTrue(parts[1]["image_url"]["url"].startswith("data:image/png;base64,"))
        for response in (reply(None, call("a", "x", "[]")), reply(None, call("a", "x", "{}"), call("a", "y", "{}"))):
            with patch.object(client, "_request", return_value=response), self.assertRaises(ProviderError):
                client.chat(model, [], [])

    def test_remote_opt_in_and_credential_redaction(self):
        with self.assertRaises(ValueError):
            OpenAICompatibleProvider("https://example.org/v1", 5)
        with self.assertRaises(ValueError):
            OpenAICompatibleProvider("http://example.org/v1", 5, allow_remote=True)
        with self.assertRaises(ValueError):
            OpenAICompatibleProvider("https://secret@example.org/v1", 5, allow_remote=True)
        client = OpenAICompatibleProvider("https://example.org/v1", 5, allow_remote=True, api_key_env="TEST_PROVIDER_KEY")
        with patch.dict("os.environ", {"TEST_PROVIDER_KEY": "fixture-secret"}), patch("providers.http.http.client.HTTPSConnection") as transport:
            connection = transport.return_value
            connection.getresponse.return_value.status = 401
            with self.assertRaisesRegex(ProviderError, "^Provedor retornou HTTP 401"):
                client.health()
            args = connection.request.call_args.args
            self.assertEqual(args[1], "/v1/models")
            self.assertEqual(args[3]["Authorization"], "Bearer fixture-secret")

    def test_legacy_configuration_and_bad_agent_reference(self):
        read = self.config()
        def legacy(path):
            if path == "config/models.json":
                return {"default": "ajuste", "models": {"ajuste": {"name": "fixture", "num_ctx": 12288, "temperature": 0.6}}}
            if path == "config/agents.json":
                return read_config(path)
            return read(path)
        config = Configuration(ROOT, legacy)
        model = config.models.select("ajuste")
        self.assertEqual((model.identity, model.context_size, model.temperature), ("ollama_local/fixture", 12288, 0.6))

        def invalid(path):
            data = read(path)
            if path == "config/agents.json":
                data["agents"]["fixture"]["model_role"] = "inválido"
            return data
        with self.assertRaisesRegex(AssistenteError, "Responsabilidade"):
            Configuration(ROOT, invalid)
