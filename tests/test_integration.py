import os
import unittest
from unittest.mock import Mock

from core.agent import Agent
from core.context import Context
from core.inference import Model
from providers.ollama import OllamaProvider
from core.permissions import Permissions, Policy, Risk
from core.tool_registry import Tool, ToolRegistry, object_schema


@unittest.skipUnless(os.environ.get("OLLAMA_INTEGRATION") == "1", "integração opcional com Ollama")
class IntegrationTest(unittest.TestCase):
    def test_round_trip_with_real_model(self):
        client = OllamaProvider("http://127.0.0.1:11434", 180)
        name = os.environ.get("OLLAMA_TEST_MODEL", "qwen3.5:9b")
        self.assertTrue(client.version())
        self.assertIn(name, client.list_models())
        model = Model(name, 0.0, 8192, 1024, 0, False)
        registry = ToolRegistry()
        sample = Mock(return_value={"codigo": "739241"})
        registry.register(Tool("consultar_codigo", "Consulta o código de conferência.", object_schema({}),
                               sample, "teste", Risk.SYSTEM, Policy.ALLOW))
        agent = Agent(client, registry, Permissions({}, Mock()), Context("Use a ferramenta para consultar o código.", 16384),
                      {"consultar_codigo"}, 3)
        answer = agent.respond("Consulte o código de conferência por meio da ferramenta e responda com o código.", model)
        sample.assert_called_once_with()
        self.assertIn("739241", answer)

    def test_personal_profile_with_system_and_simulated_desktop(self):
        from pathlib import Path
        from dataclasses import replace
        from unittest.mock import patch

        from harness_fixture import build_cli

        with patch("core.runtime.configure"), patch("core.runtime.Environment.desktop", return_value={"estado": "ok"}), patch("environment.applications.Applications._resolve", return_value=(("/usr/bin/fixture",), "fixture")), patch("tools.desktop.launch", return_value={"ok": True}) as launch:
            cli = build_cli()
            name = os.environ.get("OLLAMA_TEST_MODEL", "qwen3.5:9b")
            config = next(model for model in cli.models.values() if model.name == name)
            model = replace(config, keep_alive=0)
            from core.interaction import InteractionRequest

            response = cli.agent.interact(InteractionRequest(
                "Abra a pasta pessoal no gerenciador de arquivos e informe a quantidade total de memória RAM."), model)
            self.assertEqual(response.state, "completed")
            answer = response.text
            launch.assert_called_once()
            program, folder = launch.call_args.kwargs["argv"]
            self.assertEqual(program, "/usr/bin/fixture")
            self.assertEqual(folder, str(Path.home().resolve()))
            results = {item["tool_id"]: item["result"] for item in response.results}
            self.assertGreater(results["obter_informacoes_sistema"]["ram"]["total_visivel"], 0)
            self.assertTrue(results.get("abrir_pasta", results.get("abrir_aplicativo", {}))["ok"])
            exchanged = cli.agent.context.turns[-1]
            self.assertTrue(any("total_visivel" in message["content"] for message in exchanged if message["role"] == "tool"))
            self.assertTrue(answer.strip())

    def test_persistent_profile_recovers_real_tool_context_and_metrics(self):
        import tempfile
        from argparse import Namespace
        from pathlib import Path
        from unittest.mock import patch

        from harness_fixture import read_config
        from harness_fixture import build_cli

        name = os.environ.get("OLLAMA_TEST_MODEL", "qwen3.5:9b")
        alias = {"qwen3.5:9b": "9b", "qwen3:14b": "14b"}[name]
        with tempfile.TemporaryDirectory() as folder:
            def config(path):
                data = read_config(path)
                if path == "config/settings.json":
                    data["database_path"] = str(Path(folder) / "data" / "assistant.db")
                if path == "config/models.json":
                    data["profiles"][data["aliases"][alias]]["keep_alive"] = 0
                return data

            options = Namespace(temporary=False, read_memories=False, model=alias, resume=None)
            with patch("core.runtime.read_config", side_effect=config), patch("core.runtime.configure"), patch("main.notify") as notify:
                cli = build_cli(options)
                cli.response("Use obter_informacoes_sistema para consultar a quantidade total de memória RAM desta máquina.")
                first = cli.manager.active
                results = [call.args[1] for call in notify.call_args_list if call.args[0] == "obter_informacoes_sistema" and call.args[1]]
                self.assertTrue(results)
                options.resume = first
                resumed = build_cli(options)
                history = resumed.manager.messages.history(first)
                self.assertEqual(history[0][1][2]["tool_name"], "obter_informacoes_sistema")
                self.assertTrue(resumed.manager.metrics.stats(first)[0]["prompt_tokens"])
                self.assertTrue(resumed.response("Resuma em uma frase o assunto da pergunta anterior."))
