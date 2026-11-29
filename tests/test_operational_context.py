import json
import os
import unittest
from types import SimpleNamespace
from contextlib import contextmanager
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from core.agent import Agent
from core.context import Context
from core.exceptions import ToolError
from core.ollama_client import ChatResponse, Model
from core.permissions import Permissions
from core.results import render
from core.tool_registry import ToolRegistry
from internet.service import WebService
from main import ROOT, read_config
from tools.web import WebSelection, tools_for

MODEL = Model("qwen3.5:9b", .2, 8192, 4096, 0, False)


class OperationalFixture(unittest.TestCase):
    def setUp(self):
        self.permissions = Permissions({}, Mock(return_value=False), ROOT / "config/permissions.json")
        self.client = Mock()
        self.web = WebService(read_config("config/internet.json"), ROOT, self.client, {"9b": MODEL}, None,
                              self.permissions, temporary=True)
        self.registry = ToolRegistry()
        tools = tools_for(self.web, Mock())
        self.selection = WebSelection(self.web, self.registry, {"abrir_site", "obter_informacoes_sistema", "consultar_memorias"},
                                      {tool.name for tool in tools})
        for tool in tools_for(self.web, self.selection):
            self.registry.register(tool)
        self.agent = Agent(self.client, self.registry, self.permissions, Context("Responda em português.", 8192),
                           self.selection.extra, 10, lambda *_: None)
        self.agent.selection = self.selection
        self.addCleanup(self.web.browser.close)


class OperationalTest(OperationalFixture):
    def test_known_sites_compound_policy_and_failure(self):
        self.web.browser.browse = Mock(side_effect=ToolError("Indisponível"))
        answer = self.agent.respond("Abra o YouTube e pesquise nele jogos MMORPG.", MODEL)
        self.assertIn("Etapa pendente", answer)
        self.assertNotIn("pesquisa verificada", answer)
        self.assertEqual(self.web.browser.browse.call_args.kwargs["url"], "https://www.youtube.com/")
        self.assertEqual(self.web.browser.browse.call_count, 1)
        self.client.chat.assert_not_called()

    def test_unknown_domain_uses_discovery_and_source_registry(self):
        self.selection.begin("Use o navegador controlado para acessar o site Exemplo", MODEL)
        self.assertIn("pesquisar_web", self.selection.enabled_tools())
        self.assertNotIn("abrir_site", self.selection.enabled_tools())
        with self.assertRaises(ToolError):
            self.web.resolve("https://example.org/")
        source = self.web.sources.register("https://example.org/", state="encontrado")
        self.assertEqual(self.web.resolve(source["id"]), "https://example.org/")

    def test_discovery_does_not_force_browser_synthesis(self):
        self.selection.begin("Use o navegador controlado para acessar a documentação do projeto Exemplo", MODEL)
        self.selection.after("pesquisar_aprofundado", {"suficiente": True})
        self.assertFalse(self.selection.finished_research)
        self.assertIn("navegador", self.selection.enabled_tools())

    def test_failed_reference_reinspects_once_before_declaring_failure(self):
        self.selection.begin("Use o navegador controlado para acessar https://www.python.org/ e navegar ao tutorial oficial.", MODEL)
        state = self.web.operational
        state.pending[:] = [("navegador", {"action": "follow", "element": "@docs"}, "abrir documentação")]
        self.web.browser.current = SimpleNamespace(url="https://www.python.org/")
        self.addCleanup(setattr, self.web.browser, "current", None)
        self.selection.plan_elements["@docs"] = "old"
        step = ("navegador", {"action": "inspect", "term": "Docs"}, "localizar documentação")
        self.selection.plan_retry["@docs"] = (self.web.browser.current.url, step)
        failure = {"ok": False, "erro": "Elemento obsoleto. Inspecione a página novamente."}
        self.assertTrue(self.selection.retry_stale(failure, set()))
        self.assertEqual(state.pending.pop(0), step)
        self.assertFalse(self.selection.retry_stale(failure, set()))

    def test_generic_browser_answer_requires_evidence(self):
        self.client.chat.return_value = ChatResponse({"role": "assistant", "content": "Abri o site Exemplo."}, {})
        reply = self.agent.respond("Use o navegador controlado para acessar o site Exemplo", MODEL)
        self.assertIn("etapa solicitada ficou pendente", reply)
        self.assertNotIn("Abri", reply)
        self.assertEqual(self.client.chat.call_count, 2)

    def test_visual_evidence_returned_even_without_model_synthesis(self):

        self.web.browser.capture = Mock(return_value=b"jpeg")
        self.web.vision.analyze = Mock(return_value={"modelo": "qwen3.5:9b", "analise": "O cabeçalho é verde."})
        answer = self.agent.respond("Capture a screenshot da página atual e descreva visualmente seu menu.", MODEL)
        self.assertIn("cabeçalho é verde", answer)
        self.client.chat.assert_not_called()
        self.web.browser.capture.assert_called_once()

    def test_public_research_and_change_of_subject(self):
        self.selection.begin("Pesquise FastAPI e Django na internet.", MODEL)
        self.assertIn("pesquisar_aprofundado", self.selection.enabled_tools())
        self.web.browser.status = Mock(return_value={"aba": "1"})
        self.selection.begin("Qual a quantidade de RAM disponível no meu computador?", MODEL)
        self.assertIn("obter_informacoes_sistema", self.selection.enabled_tools())
        self.assertNotIn("navegador", self.selection.enabled_tools())

    def test_compaction_keeps_element_identity_and_recovers_page(self):
        payload = {"texto": "x" * 1000, "elementos": [{"id": "control-7", "tag": "input", "label": "Pesquisa",
                   "href": "https://example.org/" + "x" * 60, "tipo": "search"}] * 10, "proximo_elemento": 10}
        projected = json.loads(render(payload, 600))
        self.assertEqual(projected["elementos"][0]["id"], "control-7")
        self.assertEqual(projected["elementos"][0]["href"], payload["elementos"][0]["href"])
        self.assertEqual(projected["elementos"][0]["label"], "Pesquisa")
        self.assertIn("proximo_elemento", projected)


@unittest.skipUnless(os.environ.get("BROWSER_INTEGRATION") == "1", "Chromium opcional")
class BrowserOperationalTest(OperationalFixture):
    def fixture(self):
        @contextmanager
        def response(url, **_):
            self.requests.append(url)
            headers = Message()
            headers["Content-Type"] = "text/html; charset=utf-8"
            html = """<title>Fixture</title><form role=search action=/search/ method=get>
            <label>Search <input type=search name=q></label><button name=submit value=''>Go</button></form>
            <a href=https://docs.python.org/3/>Docs</a>
            <form action=/unknown><input name=other><button>Send</button></form>"""
            if "/search/?" in url:
                html += "<main><h1>Search results</h1><ul><li>Django</li></ul></main>"
            yield url, headers, iter([html.encode()])
        self.requests = []
        self.web.http.open = response
        self.web.http.policy.target = lambda _: None

    def test_continuity_tab_invalidation(self):
        self.fixture()
        answer = self.agent.respond("Abra o navegador controlado do assistente no Python.org.", MODEL)
        self.assertIn("Página carregada", answer)
        self.agent.respond("Encontre a barra de pesquisa.", MODEL)
        self.agent.context.clear()
        answer = self.agent.respond("Escreva Django nela.", MODEL)
        self.assertIn("Campo preenchido", answer)
        page = self.web.browser.current
        field, item = self.web.browser.search_control()
        self.assertEqual(item.handle.input_value(), "Django")
        self.assertEqual(page.url, "https://www.python.org/")
        answer = self.agent.respond("Agora pesquise.", MODEL)
        self.assertIn("Página de resultados verificada", answer)
        self.assertIn("q=Django", page.url)
        self.assertEqual(self.permissions.counts["solicitacoes"], 0)
        self.agent.respond("Volte.", MODEL)
        answer = self.agent.respond("Agora busque FastAPI.", MODEL)
        self.assertIn("q=FastAPI", page.url)
        self.assertIn("verificada", answer)
        first = self.web.browser.status()["aba"]
        self.web.browser.browse("new")
        self.web.browser.browse("switch", tab=first)
        self.assertNotIn(field, self.web.browser.elements.items)
        page.close()
        self.assertNotEqual(self.web.browser.status()["aba"], first)
        self.web.browser.close()
        self.assertFalse(self.web.browser.status()["ativo"])

    def test_public_link_and_unknown_form_policy(self):
        self.fixture()
        self.agent.respond("Abra o navegador controlado do assistente no Python.org.", MODEL)
        browser = self.web.browser
        for label, expected in (("Send", "recusada"), ("Docs", None)):
            self.web.begin("Use a página de teste.", MODEL)
            view = browser.inspect(term=label)
            control = next(item["id"] for item in view["elementos"] if item.get("texto") == label)
            args = {"action": "click", "element": control}
            if expected:
                with self.assertRaisesRegex(ToolError, expected):
                    self.registry.execute("interagir_pagina", args, self.selection.extra, self.permissions)
            else:
                result = self.registry.execute("interagir_pagina", args, self.selection.extra, self.permissions)
                self.assertEqual(result["url"], "https://docs.python.org/3/")
        self.assertEqual(self.permissions.counts["recusada"], 1)
        self.assertFalse(any("/unknown" in url for url in self.requests))

    def test_search_guard_rejects_extra_query_and_origin(self):
        browser = self.web.browser
        browser.search_target = ("https://www.python.org/search/", "q", "Django", {}, {"submit": ""})
        self.assertTrue(browser._matches_search("https://www.python.org/search/?q=Django&submit="))
        self.assertTrue(browser._matches_search("https://www.python.org/search/?q=Django"))
        self.assertFalse(browser._matches_search("https://www.python.org/search/?q=Django&other=private"))
        self.assertFalse(browser._matches_search("https://example.org/search/?q=Django"))

    def test_download_link_source_and_read_last_pdf(self):
        import pymupdf

        self.fixture()
        browser = self.web.browser
        fixture = self.web.http.open
        with pymupdf.open() as document:
            document.new_page().insert_text((40, 40), "PDF da fixture operacional")
            data = document.tobytes()

        @contextmanager
        def response(url, **kwargs):
            if url.endswith("/fixture.pdf"):
                headers = Message()
                headers["Content-Type"] = "application/pdf"
                yield url, headers, iter([data])
            else:
                with fixture(url, **kwargs) as item:
                    yield item

        self.web.http.open = response
        self.permissions._confirm = lambda name, args: name == "baixar_arquivo"
        with TemporaryDirectory() as folder:
            self.web.downloads.directory = Path(folder)
            self.agent.respond("Abra o navegador controlado do assistente no Python.org.", MODEL)
            browser.current.locator("body").evaluate("el => el.insertAdjacentHTML('afterbegin', '<a download href=/fixture.pdf>PDF fixture</a>')")
            link = browser.inspect(term="PDF fixture")["elementos"][0]
            self.web.begin("Baixe o link da página.", MODEL)
            download = self.registry.execute("baixar_arquivo", {"element": link["id"]}, self.selection.extra, self.permissions)
            self.assertTrue((Path(folder) / download["arquivo"]).is_file())
            source = self.web.sources.register("https://www.python.org/fixture.pdf", state="encontrado")
            download = self.registry.execute("baixar_arquivo", {"reference": source["id"]}, self.selection.extra, self.permissions)
            self.agent.context.clear()
            reply = self.agent.respond("Agora leia o arquivo que você acabou de baixar.", MODEL)
            self.assertIn("PDF da fixture operacional", reply)
            (Path(folder) / download["arquivo"]).write_bytes(data + b"alterado")
            reply = self.agent.respond("Agora leia o último arquivo baixado.", MODEL)
            self.assertIn("SHA-256", reply)
            self.assertIn("pendente", reply)
