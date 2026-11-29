import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from core.agent import Agent
from core.context import Context
from core.exceptions import AssistenteError, ToolError
from core.ollama_client import ChatResponse, Model
from core.permissions import Permissions, Policy, Risk
from core.results import render
from core.session import SessionManager
from core.tool_registry import Tool, ToolRegistry, object_schema
from interfaces.cli import CLI
from internet.http_client import Response
from internet.service import WebService
from main import ROOT, read_config
from storage.database import Database
from tools.web import WebSelection, tools_for

MODEL = Model("qwen3.5:9b", .2, 32768, 4096, 0, False, 8192)


def policies(path, data):
    path.write_text(json.dumps(data))
    return path


class OptimizationTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.confirm = Mock(return_value=True)
        self.path = policies(self.root / "permissions.json", {})

    def test_reload_category_operation_precedence_and_mandatory_constraints(self):
        perms = Permissions({"abrir_site": "deny"}, self.confirm, self.path)
        path = policies(self.path, {"desktop": {"*": "allow", "open_folder": "deny"},
                                   "internet": {"*": "deny", "search_public": "allow"},
                                   "terminal": {"execute": "allow"}, "memory": {"create": "allow"}})
        cli = CLI(Mock(permissions=perms), {"9b": MODEL}, "9b")
        with patch("sys.stdout", new_callable=io.StringIO):
            cli.command("/permissions reload")
        self.assertEqual(perms.describe("desktop.open_website")["efetiva"], Policy.DENY)
        self.assertEqual(perms.describe("desktop.open_folder")["efetiva"], Policy.DENY)
        self.assertEqual(perms.describe("internet.search_news")["efetiva"], Policy.DENY)
        self.assertEqual(perms.describe("internet.search_public")["efetiva"], Policy.ALLOW)
        self.assertEqual(perms.check("executar_comando", {}, Policy.ASK, Risk.COMMAND), "confirmada")
        self.assertEqual(perms.describe("memory.create")["efetiva"], Policy.ASK)
        path.write_text('{"internet":{"search_public":"inválido"}}')
        with self.assertRaises(AssistenteError):
            cli.command("/permissions reload")
        self.assertEqual(perms.describe("internet.search_public")["efetiva"], Policy.ALLOW)
        with self.assertRaises(AssistenteError):
            Permissions({}, self.confirm, path)

    def test_configurable_ask_and_legacy_floor(self):
        legacy = Permissions({}, self.confirm)
        self.assertEqual(legacy.check("abrir_site", {}, Policy.ASK, Risk.WEB), "confirmada")
        explicit = Permissions({}, self.confirm, policies(self.path, {"desktop": {"open_website": "allow"}}))
        self.assertEqual(explicit.check("abrir_site", {}, Policy.ASK, Risk.WEB), "automática")
        allowed = Permissions({"custom": "allow"}, self.confirm)
        self.assertEqual(allowed.check("custom", {}, Policy.ASK, Risk.WRITE), "confirmada")

    def web(self, overrides=None, *, session=None, temporary=True):
        settings = read_config("config/internet.json")
        perms = Permissions({}, self.confirm, policies(self.path, overrides or {}))
        web = WebService(settings, self.root, Mock(), {"9b": MODEL}, session, perms, temporary=temporary)
        web.searcher = Mock()
        web.searcher.query.return_value = [{"url": "https://example.org/", "dominio": "example.org", "titulo": "Python"}]
        registry = ToolRegistry()
        for tool in tools_for(web, WebSelection(web, registry, set(), set())):
            registry.register(tool)
        return web, perms, registry

    def test_public_search_modes_single_central_confirmation_and_no_network_on_deny(self):
        for option, count in (("allow", 0), ("ask", 1), ("deny", 0)):
            with self.subTest(option=option):
                self.confirm.reset_mock()
                web, perms, registry = self.web({"internet": {"search_public": option}})
                web.begin("Pesquise FastAPI e Django na internet", MODEL)
                args = {"queries": ["FastAPI asynchronous OpenAPI", "Django template documentation"]}
                web.read = Mock(return_value={"fonte": {"id": "w123"}, "texto": "evidência"})
                if option == "deny":
                    with self.assertRaises(ToolError):
                        registry.execute("pesquisar_aprofundado", args, {"pesquisar_aprofundado"}, perms)
                    web.searcher.query.assert_not_called()
                else:
                    registry.execute("pesquisar_aprofundado", args, {"pesquisar_aprofundado"}, perms)
                    self.assertEqual(web.searcher.query.call_count, 2)
                self.assertEqual(self.confirm.call_count, count)

    def test_unrelated_and_private_terms_fail_closed(self):
        web, perms, registry = self.web()
        web.begin("Pesquise FastAPI usando minhas memórias", MODEL)
        self.confirm.return_value = False
        with self.assertRaises(ToolError):
            registry.execute("pesquisar_web", {"queries": ["FastAPI nome da equipe interna"]}, {"pesquisar_web"}, perms)
        self.confirm.assert_called_once()
        self.confirm.reset_mock()
        with self.assertRaisesRegex(ToolError, "protegido"):
            registry.execute("pesquisar_web", {"queries": ["FastAPI email pessoa@example.org"]}, {"pesquisar_web"}, perms)
        self.confirm.assert_not_called()
        web.searcher.query.assert_not_called()

    def test_cache_dedup_fast_budget_and_expiry_of_temporary_cache(self):
        web, _, _ = self.web()
        web.mode = "fast"
        web.begin("Pesquise Python", MODEL)
        web.search(["Python", " python "])
        self.assertEqual(web.searcher.query.call_count, 1)
        self.assertEqual(web.totals["consultas_reutilizadas"], 1)
        self.assertEqual(web.task_limits[:2], (2, 3))
        web.begin("Pesquise Python outra vez", MODEL)
        web.search(["Python"])
        self.assertEqual(web.searcher.query.call_count, 2)

    def test_retained_source_read_without_network_and_isolation(self):
        database = Database(self.root / "private" / "test.db")
        service = SessionManager(database, "personal")
        service.new(MODEL.name)
        web, _, _ = self.web(session=service, temporary=False)
        web.begin("Leia https://example.org/", MODEL)
        web.http.get = Mock(return_value=Response("https://example.org/", "text/plain", "utf-8", "", b"x" * 5000 + b" useful section"))
        result = web.read("https://example.org/")
        web.cache.clear()
        portion = web.read(result["fonte"]["id"], term="useful section")
        self.assertIn("useful section", portion["texto"])
        web.http.get.assert_called_once()
        service.new(MODEL.name)
        web.begin("Pesquise Python", MODEL)
        with self.assertRaises(ToolError):
            web.read(result["fonte"]["id"])

    def test_accumulated_results_recover_without_replaying_calls(self):
        registry = ToolRegistry()
        long_result = Mock(return_value={"texto": "x" * 9000, "fonte": {"id": "w12345678", "titulo": "fonte", "url": "https://example.org/"}})
        registry.register(Tool("demo", "Teste", object_schema({"n": {"type": "integer"}}, ("n",)), long_result,
                               "teste", Risk.READ, Policy.ALLOW))
        client = Mock()
        calls = [{"function": {"name": "demo", "arguments": {"n": index}}, "id": f"call-{index}"} for index in range(5)]
        client.chat.side_effect = [
            ChatResponse({"role": "assistant", "thinking": "x" * 9000, "tool_calls": calls}, {}),
            ChatResponse({"role": "assistant", "content": "Resposta final."}, {"eval_count": 12}),
        ]
        agent = Agent(client, registry, Permissions({}, self.confirm), Context("Português", 8192, 2), {"demo"}, 4, Mock())
        self.assertEqual(agent.respond("Consulta", MODEL), "Resposta final.")
        self.assertEqual(long_result.call_count, 5)
        sent = client.chat.call_args.args[1]
        self.assertEqual(next(item["tool_calls"] for item in sent if item.get("tool_calls")), calls)
        self.assertEqual(len([item for item in sent if item["role"] == "tool"]), 5)
        self.assertGreater(agent.context.task["recuperacoes"], 0)
        self.assertIn("w12345678", render(long_result.return_value, 140))
        self.assertIsNone(agent.context.task["tokens_entrada"])

    def test_explicit_dedicated_download_and_sensitive_browser_floor(self):
        policy = {"documents": {"download_requested": "allow"}, "browser": {"fill_form": "allow"}}
        web, perms, registry = self.web(policy, temporary=False)
        web.download = Mock(return_value={"arquivo": "arquivo.pdf"})
        web.begin("Baixe https://example.org/arquivo.pdf", MODEL)
        args = {"reference": "https://example.org/arquivo.pdf"}
        registry.execute("baixar_arquivo", args, {"baixar_arquivo"}, perms)
        self.confirm.assert_not_called()
        web.begin("Leia https://example.org/arquivo.pdf, não baixe o arquivo", MODEL)
        registry.execute("baixar_arquivo", args, {"baixar_arquivo"}, perms)
        self.confirm.assert_called_once()
        self.assertEqual(perms.describe("browser.fill_form")["efetiva"], Policy.ASK)

    def test_public_turn_omits_private_history_and_memory_from_model(self):
        web, permissions, registry = self.web()
        selected = WebSelection(web, registry, set(), {"pesquisar_web", "pesquisar_aprofundado", "capacidades_web"})
        client = Mock()
        client.chat.return_value = ChatResponse({"role": "assistant", "content": "Resposta."}, {})
        context = Context("Regras do agente", 8192, 2)
        context.turns = [[{"role": "user", "content": "PRIVATE_HISTORY"}, {"role": "assistant", "content": "Ok"}]]
        agent = Agent(client, registry, permissions, context, set(), 3, Mock())
        agent.selection = selected
        agent.memory_lookup = Mock(return_value=[{"texto": "PRIVATE_MEMORY"}])
        agent.respond("Pesquise FastAPI na internet", MODEL)
        sent = client.chat.call_args.args[1]
        self.assertNotIn("PRIVATE_", str(sent))
        agent.memory_lookup.assert_not_called()
        with self.assertRaisesRegex(ToolError, "expirou"):
            web.search(["FastAPI"])
