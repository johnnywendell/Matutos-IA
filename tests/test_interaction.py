from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from core.agent import Agent
from core.configuration import Configuration
from core.context import Context
from core.exceptions import ToolError
from core.inference import ChatResponse, Model
from core.installation import stage_config
from core.interaction import Decision, InteractionRequest
from core.paths import RuntimePaths
from core.permissions import Permissions, Policy, Risk
from core.tool_registry import Tool, ToolRegistry, object_schema
from core.runtime import build_harness

MODEL = Model("fixture", 0, 4096, 512, 0, False)
OPTIONS = Namespace(temporary=True, read_memories=False, model=None)


class InteractionTest(TestCase):
    def setUp(self):
        self.run_tool = Mock(return_value={"ok": True})
        self.registry = ToolRegistry()
        self.registry.register(Tool("teste", "Teste", object_schema({"value": {"type": "integer"}}, ("value",)),
                                    self.run_tool, "sistema", Risk.SYSTEM, Policy.ASK))
        self.provider = Mock()
        self.answer = ChatResponse({"role": "assistant", "content": "Fim"}, {})
        self.call = ChatResponse({"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "teste", "arguments": {"value": 7}}}]}, {})
        self.agent = Agent(self.provider, self.registry, Permissions({}), Context("Pt", 7000), {"teste"}, 2)

    def interact(self, confirm=None, *, request=None, events=None):
        self.provider.chat.side_effect = [self.call, self.answer]
        with patch("builtins.input", side_effect=AssertionError("entrada inesperada")), patch("builtins.print") as output:
            response = self.agent.interact(request or InteractionRequest("Execute."), MODEL, events=events, confirm=confirm)
            output.assert_not_called()
        return response

    def test_approval_and_events(self):
        events, prompts = [], []

        def approve(prompt):
            prompts.append(prompt)
            return Decision.APPROVE

        response = self.interact(approve, events=events.append)
        self.assertEqual(response.state, "completed")
        self.assertEqual(response.text, "Fim")
        self.assertEqual(response.results, ({"tool_id": "teste", "result": {"ok": True, "estado_execucao": "concluida"}},))
        self.run_tool.assert_called_once_with(value=7)
        self.assertEqual([event.kind for event in events], ["request_started", "inference_started",
            "tool_requested", "permission_requested", "permission_resolved", "tool_started",
            "tool_finished", "inference_started", "response_completed"])
        self.assertEqual([event.sequence for event in events], list(range(1, 10)))
        self.assertTrue(all(event.request_id == response.request_id for event in events))
        self.assertEqual(prompts[0].arguments, {"value": 7})
        self.assertEqual(events[3].data["permission_id"], prompts[0].permission_id)
        self.assertNotIn("arguments", events[3].data)

    def test_refusal_expiry_absent_interface_and_plain_text_fail_closed(self):
        for confirm in (None, lambda prompt: Decision.REFUSE, lambda prompt: Decision.EXPIRE, lambda prompt: "approve"):
            with self.subTest(confirm=confirm):
                self.assertFalse(self.interact(confirm).results[0]["result"]["ok"])
        self.run_tool.assert_not_called()

    def test_changed_preview_cannot_authorize(self):
        def alter(prompt):
            prompt.arguments["value"] = 8
            return Decision.APPROVE

        self.assertFalse(self.interact(alter).results[0]["result"]["ok"])
        self.run_tool.assert_not_called()

    def test_cancel_before_inference_and_while_awaiting_permission(self):
        request = InteractionRequest("Execute.")
        request.cancellation.set()
        self.assertEqual(self.interact(request=request).state, "cancelled")
        self.provider.chat.assert_not_called()
        response = self.interact(lambda prompt: Decision.CANCEL)
        self.assertEqual((response.state, response.cancellation), ("cancelled", "confirmed"))
        self.run_tool.assert_not_called()

    def test_noninterruptible_tool_finishes_before_cooperative_cancellation(self):
        request = InteractionRequest("Execute.")

        def execute(**args):
            request.cancellation.set()
            return {"ok": True}

        self.run_tool.side_effect = execute
        response = self.interact(lambda prompt: Decision.APPROVE, request=request)
        self.assertEqual((response.state, response.cancellation), ("cancelled", "tool_finished"))
        self.assertTrue(response.results[0]["result"]["ok"])
        self.assertIn('"ok":true', self.agent.context.turns[-1][2]["content"].replace(" ", ""))

    def test_interrupt_during_tool_marks_effect_unknown(self):
        self.run_tool.side_effect = KeyboardInterrupt
        response = self.interact(lambda prompt: Decision.APPROVE)
        self.assertEqual((response.state, response.cancellation), ("cancelled", "external_effect_unknown"))
        self.assertEqual(response.results, ())

    def test_duplicate_request_is_rejected_by_another_runtime(self):
        from concurrent.futures import ThreadPoolExecutor

        request = InteractionRequest("Execute.")
        second = Agent(self.provider, self.registry, Permissions({}), Context("Pt", 7000), {"teste"}, 2)
        rejected = []
        with ThreadPoolExecutor(max_workers=1) as executor:
            def observe(event):
                if event.kind == "request_started":
                    rejected.append(executor.submit(second.interact, request, MODEL).result(timeout=2))

            response = self.interact(lambda prompt: Decision.APPROVE, request=request, events=observe)
        self.assertEqual(response.state, "completed")
        self.assertEqual(rejected[0].error["code"], "busy")
        self.run_tool.assert_called_once()

    def test_direct_call_cannot_replace_bound_denial(self):
        self.registry.permissions = Permissions({"teste": "deny"})
        self.assertEqual(self.registry.definitions({"teste"}), [])
        with self.assertRaisesRegex(ToolError, "proibida"):
            self.registry.execute("teste", {"value": 7}, {"teste"}, Permissions({}, lambda *_: True),
                                  before_run=lambda *_: "automática")
        self.run_tool.assert_not_called()

    def test_parallel_turn_rejected_and_deny_never_asks(self):
        rejected = []

        def events(event):
            if event.kind == "request_started":
                rejected.append(self.agent.interact(InteractionRequest("Outro turno"), MODEL))

        self.agent.permissions = Permissions({"teste": "deny"})
        confirm = Mock(return_value=Decision.APPROVE)
        self.assertFalse(self.interact(confirm, events=events).results[0]["result"]["ok"])
        confirm.assert_not_called()
        self.run_tool.assert_not_called()
        self.assertEqual(rejected[0].error["code"], "busy")


class SkillsTest(TestCase):
    def make_configuration(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        paths = RuntimePaths.select("installed", Namespace(**{f"{key}_dir": str(root / key)
                                                              for key in ("config", "state", "data", "cache")}))
        with stage_config(paths) as staged:
            staged.config.rename(paths.config)
        return paths, Configuration(paths)

    def test_memory_skill_preserves_sessions_and_records(self):
        paths, config = self.make_configuration()
        options = Namespace(temporary=False, read_memories=False, model=None)
        with patch.object(config, "model_for", return_value=MODEL), patch("core.runtime.configure"):
            runtime = build_harness(options, configuration=config)
        agent = runtime.agent
        session = agent.sessions.new(MODEL.identity)
        runtime.memory.save("preference", "Prefiro um editor de texto leve.")
        self.assertTrue(agent.memory_lookup("editor"))
        config.set_skill("memory", False)
        self.assertNotIn("consultar_memorias", {tool["name"] for tool in agent.registry.definitions(agent.allowed)})
        self.assertEqual(agent.memory_lookup("editor"), [])
        self.assertEqual(agent.sessions.sessions.get(session["id"])["id"], session["id"])
        self.assertEqual(len(runtime.memory.search("editor")), 1)
        self.assertTrue(paths.database(config.settings).is_file())

    def test_catalog_configuration_and_bound_profile(self):
        paths, config = self.make_configuration()
        config.agents[config.default] = {"enabled_skills": ["system"], "disabled_tools": ["executar_comando"]}
        agent, *_ = build_harness(OPTIONS, configuration=config, inspect=True)
        registry = agent.registry
        system = "obter_informacoes_sistema"
        report = registry.skills(details=True)
        self.assertEqual(len(report), 6)
        all_names = [name for skill in report.values() for name in skill["ferramentas"]]
        self.assertEqual(len(all_names), 23)
        self.assertEqual(len(set(all_names)), len(all_names))
        self.assertEqual([item["name"] for item in registry.definitions(all_names)], [system])
        self.assertTrue(report["desktop"]["restrita_no_agente"])
        with self.assertRaisesRegex(ToolError, "perfil"):
            registry.execute("executar_comando", {}, all_names, Permissions({}))
        backup = config.set_skill("system", False)
        self.assertTrue(backup.is_dir())
        self.assertEqual(registry.definitions(all_names), [])
        with self.assertRaisesRegex(ToolError, "desabilitada"):
            registry.execute(system, {}, all_names, Permissions({}))
        self.assertFalse(Configuration(paths).skill_enabled("system"))
        config.set_skill("system", True)
        self.assertGreater(registry.execute(system, {"section": "ram"}, all_names, Permissions({}))["ram"]["total_visivel"], 0)
        self.assertFalse(paths.data.exists())
