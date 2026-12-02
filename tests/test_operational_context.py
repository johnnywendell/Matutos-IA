import json
import os
import unittest
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from browser_fixture import serve

from core.agent import Agent
from core.context import Context
from core.exceptions import ToolError
from core.inference import ChatResponse, Model
from core.interaction import Decision, InteractionRequest
from core.permissions import Permissions
from core.results import render
from core.tool_registry import ToolRegistry
from internet.service import WebService
from harness_fixture import BROWSER_BINARIES, ROOT, read_config
from tools.web import WebSelection, tools_for

MODEL = Model("qwen3.5:9b", .2, 8192, 4096, 0, False)


class OperationalFixture(unittest.TestCase):
    def setUp(self):
        self.permissions = Permissions({}, Mock(return_value=False), ROOT / "config/permissions.json")
        self.client = Mock()
        self.web = WebService({**read_config("config/internet.json"), "accept_native_network_risk": True}, ROOT, self.client, {"9b": MODEL}, None,
                              self.permissions, temporary=True)
        self.web.browser.binaries = BROWSER_BINARIES
        self.web.browser.headless = True
        self.web.browser.channel = None
        self.registry = ToolRegistry()
        tools = tools_for(self.web, Mock())
        self.selection = WebSelection(self.web, self.registry, {"abrir_site", "obter_informacoes_sistema", "consultar_memorias"},
                                      {tool.name for tool in tools})
        for tool in tools_for(self.web, self.selection):
            self.registry.register(tool)
        self.agent = Agent(self.client, self.registry, self.permissions, Context("Responda em português.", 8192),
                           self.selection.extra, 10)
        self.agent.selection = self.selection
        self.addCleanup(self.web.browser.close)


    def serve(self, reply):
        self.origin, self.requests = serve(self, reply)
        self.web.browser.policy.local.add(("http", "127.0.0.1", int(self.origin.rsplit(":", 1)[1])))
        return self.origin


class OperationalTest(OperationalFixture):
    def test_simple_open_desktop_and_fresh_turn_after_browser_failure(self):
        from core.permissions import Policy, Risk
        from core.tool_registry import Tool, object_schema

        run = Mock(return_value={"ok": True, "estado": "solicitacao_enviada"})
        self.registry.register(Tool("abrir_site", "Abre no navegador padrão.",
                                    object_schema({"url": {"type": "string"}}, ("url",)),
                                    run, "desktop", Risk.WEB, Policy.ALLOW))
        self.agent.allowed |= {"abrir_site"}
        call = {"function": {"name": "abrir_site", "arguments": {"url": "https://www.youtube.com/"}}}
        self.client.chat.side_effect = [ChatResponse({"role": "assistant", "content": "", "tool_calls": [call]}, {}),
                                        ChatResponse({"role": "assistant", "content": "Solicitação enviada."}, {}),
                                        ChatResponse({"role": "assistant", "content": "Olá!"}, {})]
        self.web.browser.browse = Mock(side_effect=ToolError("Indisponível"))
        self.assertEqual(self.agent.respond("abra o youtube para mim", MODEL), "Solicitação enviada.")
        run.assert_called_once_with(url="https://www.youtube.com/")
        self.web.browser.browse.assert_not_called()
        self.assertIn("Etapa pendente", self.agent.respond("Abra o YouTube no navegador controlado.", MODEL))
        self.assertEqual(self.agent.respond("ola", MODEL), "Olá!")
        messages = self.client.chat.call_args.args[1]
        self.assertEqual(messages[-1]["content"], "ola")
        self.assertFalse(self.web.operational.pending)
        self.assertEqual(self.agent.context.operational, {})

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

    def test_active_tab_does_not_route_public_search(self):
        self.web.browser.status = Mock(return_value={"aba": "1"})
        self.selection.begin("Pesquise informações públicas sobre Godot Engine.", MODEL)
        self.assertFalse(self.selection.browser_task)
        self.assertIn("pesquisar_aprofundado", self.selection.enabled_tools())

    def test_named_site_leaves_query_to_tool_call(self):
        self.selection.begin("Pesquise por Godot Engine no YouTube e me informe três títulos encontrados.", MODEL)
        self.assertTrue(self.selection.browser_task)
        self.assertTrue(self.selection.model_search)
        self.assertEqual(self.selection.next_step()[1], {"action": "navigate", "reference": "https://www.youtube.com/"})
        self.assertIn("pesquisar_no_site", self.selection.enabled_tools())
        self.assertEqual(self.web.operational.evidence["destino_solicitado"], "https://www.youtube.com/")

    def test_invalid_browser_argument_can_be_repaired_without_repeating_effects(self):
        self.web.browser.browse = Mock(return_value={"etapa": "pagina_carregada", "url": "https://example.org/"})

        def call(args):
            return ChatResponse({"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "navegador", "arguments": args}}]}, {})

        self.client.chat.side_effect = [call({"action": "navigate", "url": "https://example.org/"}),
                                        call({"action": "navigate", "reference": "https://example.org/"}),
                                        ChatResponse({"role": "assistant", "content": "Página carregada."}, {})]
        result = self.agent.interact(InteractionRequest("No navegador controlado, use https://example.org/"), MODEL)
        self.assertEqual(result.state, "completed")
        self.assertFalse(result.results[0]["result"]["ok"])
        self.web.browser.browse.assert_called_once()

    def test_pdf_download_then_read_with_original_reference(self):
        url = "https://example.org/catalog.pdf"
        file_id = "a1b2c3d4e5f6"

        def call(name, **args):
            return ChatResponse({"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": name, "arguments": args}}]}, {})

        with TemporaryDirectory() as folder:
            self.web.downloads.directory = Path(folder)
            data = b"%PDF-1.0 fixture"
            from hashlib import sha256
            item = {"id": file_id, "arquivo": file_id + "-catalog.pdf", "sha256": sha256(data).hexdigest(),
                    "bytes": len(data), "tipo": "application/pdf", "url": url}
            (Path(folder) / item["arquivo"]).write_bytes(data)
            self.web.downloads.download = Mock(return_value=item)
            request = InteractionRequest(f"Baixe {url} e informe o conteúdo do PDF.")
            self.client.chat.side_effect = [call("ler_pdf", reference=file_id),
                                            ChatResponse({"role": "assistant", "content": "Catálogo de teste."}, {})]
            with patch("internet.service.pdf", return_value={"metadados": {}, "paginas": [{"texto": "Catálogo de teste."}]}) as extract:
                response = self.agent.interact(request, MODEL, confirm=lambda _: Decision.APPROVE)
            self.assertEqual(response.state, "completed")
            self.assertEqual([entry["tool_id"] for entry in response.results], ["baixar_arquivo", "ler_pdf"])
            self.assertEqual(extract.call_args.args[0], data)
            previous = self.client.chat.call_args_list[0].args[1]
            self.assertIn(file_id, next(item["content"] for item in previous if item["role"] == "tool"))

            self.client.chat.reset_mock(side_effect=True)
            denied = self.agent.interact(InteractionRequest(request.text), MODEL, confirm=lambda _: Decision.REFUSE)
            self.assertEqual(denied.state, "failed")
            self.assertEqual(len(denied.results), 1)
            self.web.downloads.download.assert_called_once()
            self.client.chat.assert_not_called()

            cancelled_request = InteractionRequest(request.text)
            def cancel_after_download(event):
                if event.kind == "tool_finished":
                    cancelled_request.cancellation.set()
            cancelled = self.agent.interact(cancelled_request, MODEL, confirm=lambda _: Decision.APPROVE,
                                           events=cancel_after_download)
            self.assertEqual(cancelled.state, "cancelled")
            self.assertEqual([entry["tool_id"] for entry in cancelled.results], ["baixar_arquivo"])
            self.client.chat.assert_not_called()

            (Path(folder) / item["arquivo"]).write_bytes(b"%PDF-1.0 other!!")
            self.client.chat.side_effect = [call("ler_pdf", reference=file_id),
                                            ChatResponse({"role": "assistant", "content": "O PDF não foi lido."}, {})]
            corrupted = self.agent.interact(InteractionRequest(request.text), MODEL, confirm=lambda _: Decision.APPROVE)
            self.assertEqual(corrupted.state, "failed")
            self.assertTrue(corrupted.results[-1]["result"]["ok"] is False)
            self.assertEqual(len(corrupted.results), 2)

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
        def response(path):
            html = """<title>Fixture</title><form role=search action=/search/ method=get>
            <label>Search <input type=search name=q></label><button name=submit value=''>Go</button></form>
            <a href=https://docs.python.org/3/>Docs</a>
            <form action=/unknown><input name=other><button>Send</button></form>"""
            if path.startswith("/search/?"):
                html += "<main><h1>Search results</h1><ul><li>Django</li></ul></main>"
            return "text/html; charset=utf-8", html
        self.serve(response)

    def test_continuity_tab_invalidation(self):
        self.fixture()
        self.permissions._confirm.return_value = True
        answer = self.agent.respond(f"Abra {self.origin}/ no navegador do assistente.", MODEL)
        self.assertIn("Página carregada", answer)
        self.agent.respond("Encontre a barra de pesquisa.", MODEL)
        self.agent.context.clear()
        answer = self.agent.respond("Escreva Django nela.", MODEL)
        self.assertIn("Campo preenchido", answer)
        page = self.web.browser.current
        field, item = self.web.browser.search_control()
        self.assertEqual(item.handle.input_value(), "Django")
        self.assertEqual(page.url, self.origin + "/")
        answer = self.agent.respond("Agora pesquise.", MODEL)
        self.assertIn("Página de resultados verificada", answer)
        self.assertIn("q=Django", page.url)
        self.assertEqual(self.permissions.counts["confirmada"], 2)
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
        self.agent.respond(f"Abra {self.origin}/ no navegador do assistente.", MODEL)
        browser = self.web.browser
        browser.current.locator("body").evaluate("e => e.insertAdjacentHTML('beforeend', '<a href=/docs>Guia local</a>')")
        for label, expected in (("Send", "recusada"), ("Docs", "recusada"), ("Guia local", None)):
            self.web.begin("Use a página de teste.", MODEL)
            view = browser.inspect(term=label)
            control = next(item["id"] for item in view["elementos"] if item.get("texto") == label)
            args = {"action": "click", "element": control}
            if expected:
                with self.assertRaisesRegex(ToolError, expected):
                    self.registry.execute("interagir_pagina", args, self.selection.extra, self.permissions)
            else:
                result = self.registry.execute("interagir_pagina", args, self.selection.extra, self.permissions)
                self.assertEqual(result["url"], self.origin + "/docs")
        self.assertEqual(self.permissions.counts["recusada"], 2)
        self.assertFalse(any("/unknown" in url for url in self.requests))

    def test_download_link_source_and_read_last_pdf(self):
        import pymupdf

        browser = self.web.browser
        with pymupdf.open() as document:
            document.new_page().insert_text((40, 40), "PDF da fixture operacional")
            data = document.tobytes()
        self.serve(lambda path: ("application/pdf", data) if path == "/fixture.pdf"
                   else ("text/html", "<title>Fixture</title><p>PDF</p>"))

        self.permissions._confirm = lambda name, args: name == "baixar_arquivo"
        with TemporaryDirectory() as folder:
            self.web.downloads.directory = Path(folder)
            self.agent.respond(f"Abra {self.origin}/ no navegador do assistente.", MODEL)
            browser.current.locator("body").evaluate("el => el.insertAdjacentHTML('afterbegin', '<a download href=/fixture.pdf>PDF fixture</a>')")
            link = browser.inspect(term="PDF fixture")["elementos"][0]
            self.web.begin("Baixe o link da página.", MODEL)
            download = self.registry.execute("baixar_arquivo", {"element": link["id"]}, self.selection.extra, self.permissions)
            self.assertTrue((Path(folder) / download["arquivo"]).is_file())
            source = self.web.sources.register(self.origin + "/fixture.pdf", state="encontrado")
            download = self.registry.execute("baixar_arquivo", {"reference": source["id"]}, self.selection.extra, self.permissions)
            self.agent.context.clear()
            reply = self.agent.respond("Agora leia o arquivo que você acabou de baixar.", MODEL)
            self.assertIn("PDF da fixture operacional", reply)
            (Path(folder) / download["arquivo"]).write_bytes(data + b"alterado")
            reply = self.agent.respond("Agora leia o último arquivo baixado.", MODEL)
            self.assertIn("SHA-256", reply)
            self.assertIn("pendente", reply)


class Browser033RoutingTest(OperationalFixture):
    def test_bare_domain_and_continuation(self):
        self.selection.begin("Abre youtube.com no navegador do assistente.", MODEL)
        self.assertEqual(self.selection.next_step()[1]["reference"], "https://youtube.com/")
        self.assertEqual(self.web.resolve("youtube.com", browser=True), "https://youtube.com/")
        self.selection.begin("Abra pypi.org/project/Django/?tab=files no navegador do assistente.", MODEL)
        self.assertEqual(self.web.resolve("pypi.org/project/Django/?tab=files", browser=True),
                         "https://pypi.org/project/Django/?tab=files")
        for invalid in ("https://example.org", "ftp://pypi.org", "github", "https://user@pypi.org", "pypi.org/?token=fake"):
            with self.assertRaises(ToolError):
                self.web.resolve(invalid, browser=True)
        self.selection.after("abrir_site", {"ok": True}, {"url": "https://www.youtube.com/"})
        self.selection.begin("Procure uns vídeos de jogos de estratégia.", MODEL)
        self.assertEqual(self.selection.next_step()[1]["reference"], "https://www.youtube.com/")
        self.assertEqual(self.web.operational.pending[-1][0], "pesquisar_no_site")
        self.selection.begin("Troca a pesquisa para jogos de sobrevivência.", MODEL)
        self.assertEqual(self.web.operational.pending[-1][1]["term"], "jogos de sobrevivência")
        self.selection.begin("No navegador do assistente, diga quais controles você vê nessa página.", MODEL)
        self.assertEqual(self.web.operational.pending, [])

    def test_discovery_is_not_browser_evidence(self):
        self.selection.begin("Veja o que diz essa página no navegador do assistente.", MODEL)
        self.selection.after("capacidades_web", {"ok": True, "grupo": "navegador"})
        self.assertIn("não confirmou", self.selection.verify_browser_answer("Concluído."))


@unittest.skipUnless(os.environ.get("BROWSER_INTEGRATION") == "1", "Chromium opcional")
class Browser033RecoveryTest(OperationalFixture):
    def test_recovery_reinspects_after_authorized_opener_and_stops_after_denial(self):
        def response(url):
            body = ('''<title>Busca</title><button type=button onclick="document.querySelector('form').hidden=false">Abrir pesquisa</button>
                       <form hidden action=/search><input name=q><input name=language value=pt type=hidden></form>'''
                    if "/search?" not in url else "<title>Resultados</title><main><h1>Resultados</h1><p>Django</p></main>")
            return "text/html; charset=utf-8", body

        self.serve(response)
        request = f"Abra {self.origin}/ no navegador do assistente e pesquise Django usando os elementos da página."
        reply = self.agent.respond(request, MODEL)
        self.assertIn("recusada", reply)
        self.assertFalse(any("/search?" in url for url in self.requests))
        self.permissions._confirm.return_value = True  # Somente a fixture local simulada.
        reply = self.agent.respond(request, MODEL)
        self.assertIn("Página de resultados verificada", reply)
        self.assertEqual([path for path in self.requests if "/search?" in path], ["/search?q=Django&language=pt"])
        self.client.chat.assert_not_called()


class Browser034PlanningTest(OperationalFixture):
    def test_extracts_only_term_from_explicit_fill(self):
        self.selection.begin("Digite na caixa de pesquisa do Google no navegador do assistente o termo construção civil.", MODEL)
        self.assertEqual(self.web.operational.pending[-1][1], {"action": "fill", "term": "construção civil"})

    def test_reinspection_keys_include_document_and_allow_one_retry(self):
        self.web.enabled = True
        self.selection.begin("Inspecione a página no navegador do assistente.", MODEL)
        original = self.web.browser.browse
        self.web.browser.browse = Mock(return_value={"etapa": "pagina_inspecionada"})
        self.addCleanup(setattr, self.web.browser, "browse", original)
        seen = set()
        args = {"action": "inspect"}
        self.assertEqual(self.agent._execute("navegador", args, seen)["etapa"], "pagina_inspecionada")
        self.assertEqual(self.agent._execute("navegador", args, seen)["etapa"], "pagina_inspecionada")
        self.assertIn("repetida", self.agent._execute("navegador", args, seen)["erro"])
        self.web.browser.elements.invalidate()
        self.assertEqual(self.agent._execute("navegador", args, seen)["etapa"], "pagina_inspecionada")


@unittest.skipUnless(os.environ.get("BROWSER_INTEGRATION") == "1", "Chromium opcional")
class Browser034ReferenceTest(OperationalFixture):
    def test_textarea_identity_survives_projection_and_invalidates_on_replacement(self):
        self.serve(lambda _: ("text/html; charset=utf-8", """<title>Fixture</title><form action=/search>
                   <textarea role=combobox name=q aria-label=Pesquisar></textarea><button>Pesquisar</button></form>"""))
        browser = self.web.browser
        view = browser.browse("navigate", url=self.origin + "/")
        ref = next(item["id"] for item in view["elementos"] if item["tag"] == "textarea")
        generation = view["geracao"]
        self.assertTrue(any(item["tag"] == "textarea" for item in browser.inspect(kind="search_controls")["elementos"]))
        self.assertEqual(browser.inspect(kind="search", role="combobox")["geracao"], generation)
        browser.elements.get(browser.current, ref)
        self.web.scope = "temporary"
        self.selection.begin("Inspecione a página no navegador do assistente.", MODEL)
        seen = set()
        args = {"action": "inspect", "kind": "search"}
        ref = self.agent._execute("navegador", args, seen)["elementos"][0]["id"]
        browser.current.locator("textarea").evaluate("e => e.replaceWith(e.cloneNode(true))")
        stale = self.agent._execute("interagir_pagina", {"action": "fill", "element": ref, "value": "Django"}, seen)
        self.assertEqual(stale["recuperacao"], "reinspecionar")
        new = self.agent._execute("navegador", args, seen)["elementos"][0]["id"]
        self.assertNotEqual(new, ref)
        self.assertEqual(browser.elements.get(browser.current, new).data["tag"], "textarea")

    def test_failed_locate_keeps_search_intent_for_next_turn(self):
        self.fixture_delayed_search()
        self.web.browser.browse("navigate", url=self.origin + "/")
        self.web.scope = "temporary"
        self.permissions._confirm.return_value = False
        # A falha termina na recusa do botão, antes de alterar a página.
        self.assertIn("recusada", self.agent.respond("Ache a caixa de pesquisa.", MODEL))
        self.assertTrue(self.web.search_context())
        self.selection.begin("Digite construção civil.", MODEL)
        self.assertEqual(self.web.operational.pending[-1][1]["term"], "construção civil")

    def fixture_delayed_search(self):
        self.serve(lambda _: ("text/html", "<title>Fixture</title><button type=button>Open search</button>"))


@unittest.skipUnless(os.environ.get("BROWSER_INTEGRATION") == "1", "Chromium opcional")
class Browser034ScriptedSearchTest(OperationalFixture):
    def test_scripted_search_needs_confirmation_and_exact_query(self):
        altered = False

        def response(path):
            body = ("<main><h1>Resultados</h1><p>Django</p></main>" if "/search?" in path else
                    '<title>Fixture</title><input role=searchbox aria-label=Search><script>'
                    "document.querySelector('input').addEventListener('keydown',e=>{if(e.key==='Enter')"
                    "location.href='/search?q='+encodeURIComponent(" + ("'outro'" if altered else "e.target.value") + ")})</script>")
            return "text/html; charset=utf-8", body
        self.serve(response)
        request = "Pesquise Django usando os elementos da página."
        def open_page():
            self.agent.respond(f"Abra {self.origin}/ no navegador do assistente.", MODEL)
        open_page()
        self.assertIn("recusada", self.agent.respond(request, MODEL))
        self.assertFalse(any("/search?" in url for url in self.requests))
        self.permissions._confirm.return_value = True
        self.assertIn("Página de resultados verificada", self.agent.respond(request, MODEL))
        altered = True
        open_page()
        self.assertNotIn("Página de resultados verificada", self.agent.respond(request, MODEL))
        self.assertEqual([path for path in self.requests if "/search?" in path], ["/search?q=Django", "/search?q=outro"])
