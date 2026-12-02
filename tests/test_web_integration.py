import os
import unittest
from time import monotonic

from browser.service import BrowserService
from browser_fixture import serve
from browser.vision import VisionService
from core.inference import Model
from core.permissions import Permissions
from core.tool_registry import ToolRegistry
from core.exceptions import ToolError
from internet.documents import pdf
from internet.http_client import HTTPClient
from internet.search import DDGSProvider, GitHubProvider, SearchManager, SearchQuery, WikimediaProvider
from internet.security import NetworkPolicy
from internet.service import WebService
from harness_fixture import BROWSER_BINARIES, ROOT, read_config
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
        result = pdf(reply.body, first=1, last=100)
        self.assertIn("Dummy PDF", result["paginas"][0]["texto"])
        self.assertEqual(result["paginas_total"], 1)
        self.assertEqual(result["ultima_pagina_solicitada"], 100)


@unittest.skipUnless(os.environ.get("BROWSER_INTEGRATION") == "1", "integração Chromium opcional")
class BrowserIntegrationTest(unittest.TestCase):
    def setUp(self):
        html = b"""<!doctype html><title>Fixture</title>
        <h1 style='color:#b00000'>Painel de exemplo</h1><form action='/buscar' method='get'>
        <label>Pesquisa <input name='q'></label><button>Enviar</button></form>
        <input type='password' value='secreto'><p>Conteudo publico</p>"""
        self.origin, self.requests = serve(self, lambda _: ("text/html; charset=utf-8", html))
        self.browser = BrowserService(NetworkPolicy([self.origin]), engine="chromium", headless=True,
                                      timeout=12, binaries=BROWSER_BINARIES, accept_native_network_risk=True)
        self.addCleanup(self.browser.close)

    def test_navigation_ids_form_denial_and_screenshot(self):
        from unittest.mock import Mock

        view = self.browser.browse("navigate", url=self.origin + "/")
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
        self.assertEqual(details[-1]["dominio"], "127.0.0.1")
        self.assertFalse(any("buscar" in url for url in self.requests))
        self.browser.prepare("click", by_tag["button"])
        self.browser.current.locator("button").evaluate("e => e.replaceWith(e.cloneNode(true))")
        with self.assertRaisesRegex(ToolError, "mudou"):
            self.browser.prepare("click", by_tag["button"])
        self.assertTrue(self.browser.capture().startswith(b"\xff\xd8"))

    def test_link_with_spa_url_change_and_stale_title_is_partial(self):
        self.browser.browse("navigate", url=self.origin + "/")
        self.browser.current.locator("body").evaluate("""body => {
            const link = document.createElement('a');
            link.href = '/resultado';
            link.textContent = 'Abrir resultado';
            link.onclick = event => {
                event.preventDefault();
                history.pushState(null, '', link.href);
            };
            body.append(link);
        }""")
        identifier = self.browser.inspect(term="Abrir resultado")["elementos"][0]["id"]
        result = self.browser.interact(**self.browser.prepare("click", identifier))
        self.assertEqual(result["url"], self.origin + "/resultado")
        self.assertEqual(result["etapa"], "pagina_parcial")

    @unittest.skipUnless(os.environ.get("VISION_INTEGRATION") == "1", "integração visual opcional")
    def test_visual_ollama(self):
        self.browser.browse("navigate", url=self.origin + "/")
        from dataclasses import replace
        from harness_fixture import build_cli
        cli = build_cli()
        model = replace(cli.models.role("vision"), keep_alive=0)
        self.assertTrue(cli.agent.client.supports(model, "vision"))
        self.assertFalse(cli.agent.client.supports(cli.models.role("reasoning"), "vision"))
        service = VisionService(cli.agent.client, "fixture", {"fixture": model})
        result = service.analyze(self.browser.capture(), "Descreva o título e a cor do cabeçalho.", model, 145)
        self.assertTrue(result["analise"])
        self.assertEqual(result["modelo"], model.identity)


@unittest.skipUnless(os.environ.get("WEB_OLLAMA_INTEGRATION") == "1", "integração web e Ollama opcional")
class AgentWebIntegrationTest(unittest.TestCase):
    def test_real_agent_reads_a_public_url_and_lists_verified_source(self):
        from dataclasses import replace
        from argparse import Namespace
        from harness_fixture import build_cli

        name = os.environ.get("OLLAMA_TEST_MODEL", MODEL.name)
        alias = {"qwen3.5:9b": "9b", "qwen3:14b": "14b"}[name]
        cli = build_cli(Namespace(temporary=True, read_memories=False, model=alias, resume=None))
        cli.models[alias] = replace(cli.models[alias], keep_alive=0)
        answer = cli.response("Leia a página https://example.org/ com ler_pagina e informe seu título com a referência.")
        self.assertIn("https://example.org/", answer)
        self.assertTrue(cli.web.sources.used)


@unittest.skipUnless(os.environ.get("BROWSER_INTEGRATION") == "1", "integração Chromium opcional")
class NativeBrowserIntegrationTest(unittest.TestCase):
    def test_native_assets_and_blocked_direct_destination(self):
        assets, requests = serve(self, lambda _: ("application/javascript", "window.fixtureLoaded = true"))
        origin, _ = serve(self, lambda _: ("text/html",
            f"<title>Native</title><script defer src='{assets}/app.js'></script><a href='{assets}/direct'>Interno</a>"))
        browser = BrowserService(NetworkPolicy([origin]), engine="chromium", headless=True, timeout=8,
                                 binaries=BROWSER_BINARIES, accept_native_network_risk=True)
        self.addCleanup(browser.close)
        self.assertEqual(browser.browse("navigate", url=origin)["etapa"], "pagina_carregada")
        self.assertTrue(browser.current.evaluate("window.fixtureLoaded"))
        self.assertIn("/app.js", requests)
        with self.assertRaisesRegex(ToolError, "política|interno|reservado"):
            browser.browse("navigate", url=assets + "/direct")
        with self.assertRaises(ToolError):
            browser.browse("navigate", url="file:///tmp/fixture")
        link = browser.inspect(term="Interno")["elementos"][0]["id"]
        with self.assertRaises(ToolError):
            browser.prepare("click", link)
        browser.current.locator("body").evaluate("""body => body.insertAdjacentHTML('beforeend',
            '<form action=/send><input type=hidden name=private value=fixture><button>Enviar</button></form>')""")
        submit = browser.inspect(term="Enviar")["elementos"][0]["id"]
        with self.assertRaisesRegex(ToolError, "oculto"):
            browser.prepare("click", submit)
        self.assertNotIn("/direct", requests)

    def test_title_only_is_partial_and_native_wait_finds_late_control(self):
        def reply(path):
            body = "<title>Fixture</title><body></body>"
            if path == "/dynamic":
                body += "<script>setTimeout(() => document.body.innerHTML = '<input type=search>', 300)</script>"
            return "text/html", body
        origin, _ = serve(self, reply)
        browser = BrowserService(NetworkPolicy([origin]), engine="chromium", headless=True, timeout=8,
                                 binaries=BROWSER_BINARIES, accept_native_network_risk=True)
        self.addCleanup(browser.close)
        self.assertEqual(browser.browse("navigate", url=origin + "/blank")["etapa"], "pagina_parcial")
        browser.browse("navigate", url=origin + "/dynamic")
        self.assertEqual(browser.search_control()[1].data["tipo"], "search")
        browser.current.close()
        self.assertEqual(len(browser.browse("new")["abas"]), 1)


class NativeBrowserConsentTest(unittest.TestCase):
    def test_native_requires_operator_opt_in(self):
        browser = BrowserService(NetworkPolicy(), engine="chromium", headless=True, timeout=8,
                                 binaries=BROWSER_BINARIES)
        with self.assertRaisesRegex(ToolError, "accept_native_network_risk"):
            browser.start()
        self.assertFalse(browser.status()["ativo"])
