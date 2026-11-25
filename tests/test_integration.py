import os
import unittest
from unittest.mock import Mock

from core.agent import Agent
from core.context import Context
from core.ollama_client import Model, OllamaClient
from core.permissions import Permissions, Policy, Risk
from core.tool_registry import Tool, ToolRegistry, object_schema


@unittest.skipUnless(os.environ.get("OLLAMA_INTEGRATION") == "1", "integração opcional com Ollama")
class IntegrationTest(unittest.TestCase):
    def test_round_trip_with_real_model(self):
        client = OllamaClient("http://127.0.0.1:11434", 180)
        name = os.environ.get("OLLAMA_TEST_MODEL", "qwen3.5:9b")
        self.assertTrue(client.version())
        self.assertIn(name, client.list_models())
        model = Model(name, 0.0, 8192, 1024, 0, False)
        registry = ToolRegistry()
        sample = Mock(return_value={"codigo": "739241"})
        registry.register(Tool("consultar_codigo", "Consulta o código de conferência.", object_schema({}),
                               sample, "teste", Risk.SYSTEM, Policy.ALLOW))
        agent = Agent(client, registry, Permissions({}, Mock()), Context("Use a ferramenta para consultar o código.", 16384),
                      {"consultar_codigo"}, 3, Mock())
        answer = agent.respond("Consulte o código de conferência por meio da ferramenta e responda com o código.", model)
        sample.assert_called_once_with()
        self.assertIn("739241", answer)

    def test_personal_profile_with_system_and_simulated_desktop(self):
        from pathlib import Path
        from unittest.mock import patch

        from main import build_cli

        with patch("main.configure"), patch("main.notify") as notify, patch("tools.desktop.launch", return_value={"ok": True}) as launch:
            cli = build_cli()
            name = os.environ.get("OLLAMA_TEST_MODEL", "qwen3.5:9b")
            config = next(model for model in cli.models.values() if model.name == name)
            model = Model(name, config.temperature, config.num_ctx, config.num_predict, 0, config.think)
            answer = cli.agent.respond("Abra o Dolphin na minha pasta pessoal e informe a quantidade total de memória RAM.", model)
            launch.assert_called_once()
            program, folder = launch.call_args.args
            self.assertIn(program, {"dolphin", "xdg-open"})
            self.assertEqual(folder, str(Path.home().resolve()))
            results = {call.args[0]: call.args[1] for call in notify.call_args_list if call.args[1] is not None}
            self.assertGreater(results["obter_informacoes_sistema"]["ram_bytes"]["MemTotal"], 0)
            self.assertTrue(results.get("abrir_pasta", results.get("abrir_aplicativo", {}))["ok"])
            exchanged = cli.agent.context.turns[-1]
            self.assertTrue(any("ram_bytes" in message["content"] for message in exchanged if message["role"] == "tool"))
            self.assertTrue(answer.strip())
