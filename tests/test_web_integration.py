import os
import unittest
from contextlib import contextmanager
from email.message import Message
from time import monotonic

from browser.manager import BrowserManager
from browser.vision import VisionService
from core.ollama_client import Model, OllamaClient
from core.permissions import Permissions
from core.tool_registry import ToolRegistry
from core.exceptions import ToolError
from internet.documents import pdf
from internet.http_client import HTTPClient
from internet.search import DDGSProvider, GitHubProvider, SearchManager, SearchQuery, WikimediaProvider
from internet.security import NetworkPolicy
from internet.service import WebService
from main import ROOT, read_config
from tools.web import WebSelection, tools_for

MODEL = Model("qwen3.5:9b", .2, 8192, 4096, 0, False)


@unittest.skipUnless(os.environ.get("WEB_INTEGRATION") == "1", "integração pública opcional")
class PublicIntegrationTest(unittest.TestCase):
    def test_real_http(self):
        reply = HTTPClient(NetworkPolicy()).get("https://example.org/")
        self.assertIn(b"Example Domain", reply.body)

    def test_real_ddgs(self):
        rows = SearchManager([DDGSProvider()]).query(SearchQuery("Playwright browser automation", limit=2), monotonic() + 20)
        self.assertTrue(rows)

    def test_public_fallback_providers(self):
        http = HTTPClient(NetworkPolicy())
        wiki = SearchManager([WikimediaProvider(http)])
        repos = SearchManager([GitHubProvider(http)])
        query = SearchQuery("Playwright", region="us-en", limit=3)
        for manager in (wiki, repos):
            with self.subTest(provider=manager.providers[0].name):
                rows = manager.query(query, monotonic() + 20)
                self.assertTrue(rows)
                self.assertTrue(all(row["url"].startswith("https://") for row in rows))

    def test_public_pdf(self):
        url = "https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf"
        reply = HTTPClient(NetworkPolicy()).get(url)
        self.assertIn("Dummy PDF", pdf(reply.body)["paginas"][0]["texto"])


@unittest.skipUnless(os.environ.get("BROWSER_INTEGRATION") == "1", "integração Chromium opcional")
class BrowserIntegrationTest(unittest.TestCase):
    def setUp(self):
        http = HTTPClient(NetworkPolicy())
        html = b"""<!doctype html><title>Fixture</title>
        <h1 style='color:#b00000'>Painel de exemplo</h1><form action='/buscar' method='get'>
        <label>Pesquisa <input name='q'></label><button>Enviar</button></form>
        <input type='password' value='secreto'><p>Conteudo publico</p>"""
        requests = []
        self.requests = requests

        @contextmanager
        def response(url, **kwargs):
            requests.append(url)
            headers = Message()
            headers["Content-Type"] = "text/html; charset=utf-8"
            yield url, headers, iter([html])

        http.open = response
        # O Chromium executa de verdade, com respostas totalmente controladas.
        http.policy.target = lambda url: None
        self.browser = BrowserManager(http, engine="chromium", headless=True, timeout=12, binaries=ROOT / "data/playwright")
        self.addCleanup(self.browser.close)

    def test_navigation_ids_form_denial_and_screenshot(self):
        from unittest.mock import Mock

        view = self.browser.browse("navigate", url="https://example.org/")
        by_tag = {item["tag"]: item["id"] for item in view["elementos"]}
        self.assertEqual(view["titulo"], "Fixture")
        self.assertNotIn("secreto", str(view))
        web = WebService(read_config("config/internet.json"), ROOT, Mock(), {"9b": MODEL}, None, Mock(), temporary=True)
        web.browser = self.browser
        web.scope = "temporary"
        web.begin("Use a página de teste", MODEL)
        registry = ToolRegistry()
        for tool in tools_for(web, WebSelection(web, registry, set(), set())):
            registry.register(tool)
        allow = {"interagir_pagina"}
        details = []
        confirmed = Permissions({}, lambda name, arguments: details.append(arguments) or arguments["action"] == "fill")
        updated = registry.execute("interagir_pagina", {"action": "fill", "element": by_tag["input"], "value": "python"}, allow, confirmed)
        submit = next(item["id"] for item in updated["elementos"] if item["tag"] == "button")
        with self.assertRaisesRegex(ToolError, "recusada"):
            registry.execute("interagir_pagina", {"action": "click", "element": submit}, allow, confirmed)
        self.assertEqual(details[-1]["dominio"], "example.org")
        self.assertFalse(any("buscar" in url for url in self.requests))
        with self.assertRaisesRegex(ToolError, "obsoleto"):
            self.browser.prepare("click", by_tag["button"])
        self.assertTrue(self.browser.capture().startswith(b"\xff\xd8"))

    @unittest.skipUnless(os.environ.get("VISION_INTEGRATION") == "1", "integração visual opcional")
    def test_visual_ollama(self):
        self.browser.browse("navigate", url="https://example.org/")
        client = OllamaClient("http://127.0.0.1:11434", 160)
        service = VisionService(client, "9b", {"9b": MODEL})
        self.assertTrue(service.supports(MODEL.name))
        self.assertFalse(service.supports("qwen3:14b"))
        result = service.analyze(self.browser.capture(), "Descreva o título e a cor do cabeçalho.", MODEL, 145)
        self.assertTrue(result["analise"])
        self.assertEqual(result["modelo"], MODEL.name)


@unittest.skipUnless(os.environ.get("WEB_OLLAMA_INTEGRATION") == "1", "integração web e Ollama opcional")
class AgentWebIntegrationTest(unittest.TestCase):
    def test_real_agent_reads_a_public_url_and_lists_verified_source(self):
        from dataclasses import replace
        from argparse import Namespace
        from main import build_cli

        name = os.environ.get("OLLAMA_TEST_MODEL", MODEL.name)
        alias = {"qwen3.5:9b": "9b", "qwen3:14b": "14b"}[name]
        cli = build_cli(Namespace(temporary=True, read_memories=False, model=alias, resume=None))
        cli.models[alias] = replace(cli.models[alias], keep_alive=0)
        answer = cli.response("Leia a página https://example.org/ com ler_pagina e informe seu título com a referência.")
        self.assertIn("https://example.org/", answer)
        self.assertTrue(cli.web.sources.used)
