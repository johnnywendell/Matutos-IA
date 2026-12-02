import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from core.configuration import Configuration
from core.inference import Model
from core.installation import seed, update_json
from core.interaction import Decision, InteractionRequest
from core.paths import RuntimePaths
from core.runtime import build_harness

from harness_fixture import BROWSER_BINARIES

MODEL = Model("fixture", .2, 8192, 4096, 0, False)


class WebAuthorizationTest(unittest.TestCase):
    def setUp(self):
        sandbox = self.enterContext(TemporaryDirectory())
        variables = {f"XDG_{kind.upper()}_HOME": str(Path(sandbox) / kind) for kind in ("config", "data", "state", "cache")}
        with patch.dict(os.environ, variables):
            self.paths = RuntimePaths.select("installed")
        seed(self.paths.config)

    def runtime(self, *, configured=True, browser_found=True, excluded=False, policy="ask", real=False):
        if configured:
            config = Configuration(self.paths)
            internet = {**config.internet, "enabled": True, "browser_binaries": str(BROWSER_BINARIES)}
            update_json(self.paths.config, "internet", internet)
            update_json(self.paths.config, "tools", {"skills": {"internet": True, "browser": True}})
            update_json(self.paths.config, "permissions", {"browser": {"navigate_public": policy}})
            if excluded:
                config.agents["personal"]["enabled_skills"] = ["system", "internet"]
                update_json(self.paths.config, "agents", {"default": "personal", "agents": config.agents})
        if not real:
            self.enterContext(patch("core.runtime.browser_availability", return_value=(
                browser_found, "binário localizado" if browser_found else "Chromium ausente")))
        runtime = build_harness(configuration=Configuration(self.paths), inspect=True)
        runtime.agent.client = Mock()
        self.addCleanup(runtime.web.browser.close)
        return runtime

    def interact(self, runtime, text, confirm=None):
        return runtime.agent.interact(InteractionRequest(text, agent_id="personal"), MODEL, confirm=confirm)

    def test_clean_profile_rejects_disabled_skill_before_prompt(self):
        runtime = self.runtime(configured=False)
        approve = Mock(return_value=Decision.APPROVE)
        outcome = self.interact(runtime, "Abra o navegador do assistente", approve)
        self.assertEqual(outcome.state, "failed")
        self.assertIn("Skill desabilitada", outcome.text)
        self.assertEqual(outcome.results[0]["result"]["estado_execucao"], "indisponivel")
        approve.assert_not_called()

    def test_pending_discovery_is_distinct_from_profile_and_dependencies(self):
        runtime = self.runtime(policy="allow")
        selection = runtime.agent.selection
        selection.begin("Abra o navegador do assistente", MODEL)
        schemas = {definition["name"]: definition for definition in runtime.agent.registry.definitions(selection.enabled_tools())}
        self.assertEqual(schemas["navegador"]["parameters"]["properties"]["action"]["enum"], ["start", "navigate"])
        self.assertEqual(selection.enable("navegador")["estado"], "autorizacao_pendente")
        outcome = self.interact(runtime, "Abra o navegador do assistente")
        self.assertEqual(outcome.results[0]["result"]["estado_execucao"], "autorizacao_pendente")

    def test_missing_binary_and_profile_provide_distinct_guidance(self):
        runtime = self.runtime(browser_found=False)
        selection = runtime.agent.selection
        selection.begin("Abra o navegador do assistente", MODEL)
        self.assertIn("Chromium ausente", selection.enable("navegador")["erro"])
        self.assertNotIn("navegador", selection.enabled_tools())
        runtime = self.runtime(excluded=True)
        runtime.agent.selection.begin("Abra o navegador do assistente", MODEL)
        self.assertIn("perfil ativo personal", runtime.agent.selection.enable("navegador")["erro"])

    def test_policy_denial_precedes_native_prompt(self):
        runtime = self.runtime(policy="deny")
        approve = Mock(return_value=Decision.APPROVE)
        outcome = self.interact(runtime, "Abra o navegador do assistente", approve)
        self.assertEqual(outcome.results[0]["result"]["estado_execucao"], "proibida")
        approve.assert_not_called()

    def test_refusal_stops_planned_navigation_before_execution(self):
        runtime = self.runtime()
        approve = Mock(side_effect=[Decision.APPROVE, Decision.REFUSE])
        with patch.object(runtime.web.browser, "browse") as browse:
            outcome = self.interact(runtime, "Pesquise no Google qual a média de habitantes em Camaçari-BA", approve)
        self.assertEqual([call.args[0].operation for call in approve.call_args_list],
                         ["browser.navigate_public", "browser.native_network"])
        self.assertEqual(approve.call_args.args[0].arguments["reference"], "https://www.google.com/")
        self.assertIn("rede local", approve.call_args.args[0].arguments["escopo"])
        self.assertEqual(outcome.results[0]["result"]["estado_execucao"], "recusada")
        self.assertNotIn("página carregada", outcome.text.casefold())
        self.assertFalse(runtime.web.operational.pending)
        self.assertFalse(runtime.web.browser.enabled)
        browse.assert_not_called()

    def test_approval_resumes_once_and_contradictory_failure_stays_failed(self):
        runtime = self.runtime(policy="allow")
        approve = Mock(return_value=Decision.APPROVE)

        def fail_connection(action, **options):
            self.assertTrue(runtime.web.browser.enabled)
            return {"ok": False, "erro": "Conexão falhou.", "etapa": "pagina_carregada", "url": options["url"]}

        with patch.object(runtime.web.browser, "browse", side_effect=fail_connection) as browse:
            outcome = self.interact(runtime, "Abra o Google no navegador do assistente", approve)
        browse.assert_called_once()
        approve.assert_called_once()
        self.assertEqual(outcome.state, "failed")
        self.assertEqual(outcome.results[0]["result"]["estado_execucao"], "falha")
        self.assertNotIn("página carregada", outcome.text.casefold())
        self.assertFalse(runtime.web.browser.enabled)

    def test_during_native_confirmation_changed_policy_blocks_execution(self):
        runtime = self.runtime(policy="allow")

        def approve(_):
            update_json(self.paths.config, "permissions", {"browser": {"navigate_public": "deny"}})
            return Decision.APPROVE

        with patch.object(runtime.web.browser, "start") as start:
            outcome = self.interact(runtime, "Abra o navegador do assistente", approve)
        start.assert_not_called()
        self.assertEqual(outcome.state, "failed")
        self.assertIn("configuração mudou", outcome.text)
        self.assertFalse(runtime.web.browser.enabled)

    @unittest.skipUnless(os.environ.get("BROWSER_INTEGRATION") == "1", "integração Chromium opcional")
    def test_real_launch_navigate_read_and_close_with_temporary_consent(self):
        from socket import socket
        from browser_fixture import serve

        origin, requests = serve(self, lambda _: ("text/html; charset=utf-8", "<title>Fixture</title><p>Leitura local</p>"))
        runtime = self.runtime(policy="allow", real=True)
        runtime.web.browser.policy.local.add(("http", "127.0.0.1", int(origin.rsplit(":", 1)[1])))
        approve = Mock(return_value=Decision.APPROVE)
        start = self.interact(runtime, "Abra o navegador do assistente", approve)
        self.assertEqual(start.state, "completed", start.error)
        self.assertIn("iniciado", start.text)
        self.assertEqual(start.results[0]["result"]["estado_execucao"], "iniciada")
        opened = self.interact(runtime, f"Abra {origin}/ no navegador do assistente", approve)
        self.assertEqual(opened.state, "completed", opened.text)
        self.assertEqual(opened.results[0]["result"]["etapa"], "pagina_carregada")
        self.assertIn("Leitura local", opened.results[0]["result"]["texto"])
        self.assertIn("/", requests)
        with socket() as offline:
            offline.bind(("127.0.0.1", 0))
            port = offline.getsockname()[1]
            runtime.web.browser.policy.local.add(("http", "127.0.0.1", port))
            failed = self.interact(runtime, f"Abra http://127.0.0.1:{port}/ no navegador do assistente", approve)
            self.assertEqual(failed.state, "failed")
            self.assertEqual(failed.results[0]["result"]["estado_execucao"], "falha")
            self.assertNotIn("página carregada", failed.text.casefold())
        ended = self.interact(runtime, "Feche o navegador do assistente", approve)
        self.assertEqual(ended.state, "completed", ended.error)
        self.assertIn("encerrado", ended.text)
        self.assertFalse(runtime.web.browser.enabled)
        self.assertIsNone(runtime.web.browser.driver)
        approve.assert_called_once()
