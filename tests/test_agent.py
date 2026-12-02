import json
import unittest
from unittest.mock import Mock, patch

from core.agent import Agent
from core.context import Context
from core.exceptions import AssistenteError
from core.inference import ChatResponse, Model
from core.permissions import Permissions, Policy, Risk
from core.tool_registry import Tool, ToolRegistry, object_schema
from interfaces.cli import CLI

MODEL = Model("qwen3.5:9b", 0.2, 8192, 4096, "2m", False)


def reply(content="", *calls):
    return ChatResponse({"role": "assistant", "content": content, "tool_calls": [
        {"id": str(i), "function": {"index": i, "name": name, "arguments": {}}} for i, name in enumerate(calls)]}, {})


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.run_a = Mock(return_value={"ram": 32})
        self.run_b = Mock(return_value={"ok": True})
        self.confirm = Mock(return_value=False)
        registry = ToolRegistry()
        registry.register(Tool("a", "Sistema", object_schema({}), self.run_a, "teste", Risk.SYSTEM, Policy.ALLOW))
        registry.register(Tool("b", "Abrir", object_schema({}), self.run_b, "teste", Risk.APP, Policy.ASK))
        self.context = Context("Responda em português.", 32768)
        self.agent = Agent(self.client, registry, Permissions({}, self.confirm), self.context, {"a", "b"}, 2)

    def test_multiple_tools_and_native_messages(self):
        first = reply("", "a", "b")
        self.client.chat.side_effect = [first, reply("Concluído.")]
        self.confirm.return_value = True
        self.assertEqual(self.agent.respond("Abrir e consultar RAM", MODEL), "Concluído.")
        self.run_a.assert_called_once()
        self.run_b.assert_called_once()
        _, messages, _ = self.client.chat.call_args.args
        self.assertEqual(messages[2], first.message)
        self.assertEqual([m["tool_name"] for m in messages[3:]], ["a", "b"])
        self.assertEqual(json.loads(messages[3]["content"]), {"ram": 32, "ok": True, "estado_execucao": "concluida"})

    def test_failed_tool_prevents_success_claim_without_evidence(self):
        self.run_a.return_value = {"ok": False, "estado_execucao": "concluida", "arquivo": "fantasma.txt",
                                   "erro": "Gravação falhou."}
        self.client.chat.side_effect = [reply("", "a"), reply("Arquivo criado.")]
        self.assertEqual(self.agent.respond("Crie o arquivo", MODEL), "Gravação falhou.")
        result = json.loads(self.context.turns[-1][2]["content"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["estado_execucao"], "falha")

    def test_external_launch_only_confirms_dispatch(self):
        self.run_a.return_value = {"ok": True, "estado": "solicitacao_enviada", "janela_verificada": False,
                                   "status": "Solicitação de abertura enviada."}
        self.client.chat.side_effect = [reply("", "a"), reply("Página carregada.")]
        self.assertEqual(self.agent.respond("Abra o site", MODEL), "Solicitação de abertura enviada.")
        result = json.loads(self.context.turns[-1][2]["content"])
        self.assertEqual(result["estado_execucao"], "solicitada")

    def test_denied_unknown_failure_and_repetition(self):
        self.run_a.side_effect = OSError
        self.client.chat.side_effect = [reply("", "b", "inexistente", "a", "a"), reply("Houve falhas.")]
        self.agent.respond("Faça", MODEL)
        self.run_b.assert_not_called()
        self.run_a.assert_called_once()
        errors = [json.loads(m["content"])["erro"] for m in self.context.turns[0] if m["role"] == "tool"]
        self.assertEqual(len(errors), 4)
        for expected, error in zip(("recusada", "inexistente", "Falha", "repetida"), errors):
            self.assertIn(expected, error)

    def test_iteration_limit(self):
        self.client.chat.return_value = reply("", "a")
        with self.assertRaisesRegex(AssistenteError, "Limite"):
            self.agent.respond("Faça", MODEL)
        self.assertEqual(self.client.chat.call_count, 3)
        self.run_a.assert_called_once()
        self.assertEqual(sum(m["role"] == "tool" for m in self.context.turns[0]), 2)

    def test_interruption_preserves_complete_pairs(self):
        self.run_a.side_effect = KeyboardInterrupt
        self.client.chat.return_value = reply("", "a", "b")
        with self.assertRaises(KeyboardInterrupt):
            self.agent.respond("Faça", MODEL)
        self.assertEqual([m["role"] for m in self.context.turns[0]], ["user", "assistant", "tool", "tool", "assistant"])
        self.run_b.assert_not_called()

    def test_switch_keeps_context(self):
        self.client.chat.side_effect = [reply("Um"), reply("Dois")]
        alternative = Model("qwen3:14b", 0.2, 4096, 1024, 0, False)
        cli = CLI(self.agent, {"9b": MODEL, "14b": alternative}, "9b")
        self.agent.respond("Primeiro", MODEL)
        cli.change_model("14b")
        self.assertEqual(cli.alias, "14b")
        self.client.unload.assert_not_called()
        self.agent.respond("Segundo", cli.models[cli.alias])
        model, messages, _ = self.client.chat.call_args.args
        self.assertEqual(model, alternative)
        self.assertEqual([m["content"] for m in messages[1:]], ["Primeiro", "Um", "Segundo"])

    def test_context_discards_whole_turns(self):
        self.context.save([{"role": "user", "content": "a" * 500}, reply("", "a").message,
                           {"role": "tool", "tool_name": "a", "content": "{}"}])
        messages = self.context.messages([{"role": "user", "content": "novo"}], [], 1024, 512)
        self.assertEqual([m["role"] for m in messages], ["system", "user"])

    def test_personal_defaults_allow_multi_tool_round_trip(self):
        from harness_fixture import build_cli

        with patch("core.runtime.configure"), patch("main.notify"), patch("core.runtime.Environment.desktop", return_value={"estado": "ok"}), patch("environment.applications.Applications._resolve", return_value=(("/usr/bin/fixture",), "fixture")), patch("tools.desktop.launch", return_value={"ok": True}):
            cli = build_cli()
            cli.agent.client = self.client
            self.client.chat.side_effect = [
                ChatResponse({"role": "assistant", "content": "", "tool_calls": [
                    {"function": {"name": "abrir_pasta", "arguments": {"path": "~"}}},
                    {"function": {"name": "obter_informacoes_sistema", "arguments": {"section": "ram"}}}]}, {}),
                reply("Pasta aberta e RAM consultada."),
            ]
            self.assertEqual(cli.agent.respond("Abra a pasta pessoal e consulte a RAM.", MODEL), "Pasta aberta e RAM consultada.")
            _, messages, _ = self.client.chat.call_args.args
            tools = [json.loads(m["content"]) for m in messages if m["role"] == "tool"]
            self.assertEqual(tools[0], {"ok": True, "estado_execucao": "concluida"})
            self.assertGreater(tools[1]["ram"]["total_visivel"], 0)
