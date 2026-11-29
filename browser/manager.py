import os
import re
from importlib.util import find_spec
from time import monotonic
from urllib.parse import parse_qs, unquote, urlsplit

from core.exceptions import ToolError
from internet.security import canonical
from internet.documents import private_dir
from .elements import ElementRegistry, is_search


class BrowserManager:
    def __init__(self, http, *, engine, headless, timeout, binaries, max_tabs=5):
        self.http, self.engine, self.headless = http, engine, headless
        self.binaries = binaries
        self.timeout, self.max_tabs = timeout, max_tabs
        self.driver = self.browser = self.context = self.current = None
        self.elements = ElementRegistry()
        self.tabs = {}
        self.serial = 0
        self.deadline = None
        self.resources = 0
        self.profile = None
        self.action_origin = None
        self.search_target = None
        self.navigation_origin = None
        self.navigation_epoch = 0
        self.last_title = None
        self.network_seconds = 0.0

    def status(self):
        connected = self.context is not None and (self.browser is None or self.browser.is_connected())
        if not connected:
            self.current = None
        elif self.current not in self.tabs.values() or (self.current and self.current.is_closed()):
            self.current = next((page for page in self.tabs.values() if not page.is_closed()), None)
            self.elements.invalidate()
        current = self.current
        url = urlsplit(current.url) if current else None
        public = self.profile is None and url and url.scheme in {"http", "https"}
        return {"playwright": find_spec("playwright") is not None, "motor": self.engine, "headless": self.headless,
                "ativo": connected, "abas": len(self.tabs) if connected else 0,
                "aba": next((key for key, page in self.tabs.items() if page is current), None),
                "url": url._replace(query="", fragment="").geturl() if public else None,
                "dominio": url.hostname if public else None,
                "titulo": self.last_title if public else None,
                "geracao": self.elements.generation}

    def synchronize(self):
        page = self.current
        if page is not None and not page.is_closed():
            try:
                # Dá ao Playwright síncrono a oportunidade de receber eventos pendentes de fechamento.
                page.wait_for_timeout(1)
            except Exception:
                if page.is_closed() or self.browser and not self.browser.is_connected():
                    self._invalidate_page()
        return self.status()

    def start(self):
        if self.status()["ativo"]:
            return self.status()
        if self.driver is not None:
            self.close()
        try:
            from playwright.sync_api import sync_playwright
            previous = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(self.binaries)
            try:
                self.driver = sync_playwright().start()
            finally:
                if previous is None:
                    os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None)
                else:
                    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = previous
            compiler = getattr(self.driver, self.engine)
            settings = {"chromium_sandbox": True, "args": ["--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                                                           "--disable-background-networking"]} if self.engine == "chromium" else {
                                                               "firefox_user_prefs": {"media.peerconnection.enabled": False}}
            context_options = {"accept_downloads": False, "service_workers": "block",
                               "viewport": {"width": 1440, "height": 900}}
            if self.profile:
                self.context = compiler.launch_persistent_context(str(private_dir(self.profile)), headless=self.headless,
                                                                  timeout=self.timeout * 1000, **settings, **context_options)
            else:
                self.browser = compiler.launch(headless=self.headless, timeout=self.timeout * 1000, **settings)
                self.context = self.browser.new_context(**context_options)
            self.context.set_default_timeout(self.timeout * 1000)
            self.context.route("**/*", self._route)
            self.context.route_web_socket("**/*", lambda ws: ws.close())
            self.context.on("page", self._register)
            self.context.on("close", lambda _: self._context_closed())
            for page in self.context.pages:
                self._register(page)
            self.current = next(iter(self.tabs.values()), None) or self.context.new_page()
        except Exception as exc:
            self.close()
            raise ToolError("Falha ao iniciar Playwright. Confira a instalação do navegador e as dependências do host.") from exc
        return self.status()

    def close(self):
        try:
            if self.browser:
                self.browser.close()
            elif self.context:
                self.context.close()
        finally:
            try:
                if self.driver:
                    self.driver.stop()
            finally:
                self.driver = self.context = self.browser = self.current = None
                self.tabs.clear()
                self.elements.invalidate()

    def _invalidate_page(self):
        self.navigation_epoch += 1
        self.last_title = None
        self.elements.invalidate()

    def _context_closed(self):
        self.context = self.current = None
        self.tabs.clear()
        self.elements.invalidate()

    def _register(self, page):
        if len(self.tabs) >= self.max_tabs:
            page.close()
            return
        self.serial += 1
        key = str(self.serial)
        self.tabs[key] = page
        page.on("dialog", lambda dialog: dialog.dismiss())
        page.on("download", lambda download: download.cancel())
        page.on("framenavigated", lambda _frame: self._invalidate_page())
        def closed():
            self.tabs.pop(key, None)
            if self.current is page:
                self._invalidate_page()
        page.on("close", closed)

    def _route(self, route):
        request = route.request
        # A camada HTTP própria não repassa cookies, credenciais ou cabeçalhos da página.
        if (request.method != "GET" or request.resource_type in {"media", "websocket", "eventsource", "ping"}
                or self.deadline is None or self.resources >= 36 or self.deadline <= monotonic()):
            route.abort()
            return
        navigation_origin = self.navigation_origin if request.is_navigation_request() else None
        if navigation_origin and self._origin(request.url) != navigation_origin:
            route.abort()
            return
        if self.search_target and not (request.is_navigation_request() and
                                       (self._matches_search(request.url) or self._article_match(request.url))):
            route.abort()
            return
        if self.action_origin and self._origin(request.url) != self.action_origin:
            route.abort()
            return
        self.resources += 1
        started = monotonic()
        try:
            final, headers, body = None, None, b""
            with self.http.open(request.url, timeout=min(4, self.deadline - monotonic()), limit=2_000_000,
                                redirect_guard=lambda url: ((not self.action_origin or self._origin(url) == self.action_origin)
                                    and (not self.search_target or self._matches_search(url) or self._article_match(url))
                                    and (not navigation_origin or self._origin(url) == navigation_origin))) as (final, headers, chunks):
                if headers.get_content_disposition() == "attachment":
                    raise ToolError("Use a operação dedicada de download.")
                body = b"".join(chunks)
            if self.action_origin and self._origin(final) != self.action_origin:
                route.abort()
                return
            if canonical(request.url) != final:
                route.fulfill(status=302, headers={"location": final})
                return
            permitted = {"content-type", "content-security-policy", "x-frame-options", "access-control-allow-origin",
                         "cross-origin-resource-policy", "cross-origin-opener-policy", "cross-origin-embedder-policy",
                         "x-content-type-options", "permissions-policy"}
            route.fulfill(status=200, headers={k: v for k, v in headers.items() if k.lower() in permitted}, body=body)
        except ToolError:
            route.abort()
        finally:
            self.network_seconds += monotonic() - started

    @staticmethod
    def _origin(url):
        parts = urlsplit(url)
        return parts.scheme, parts.netloc.lower()

    def _page(self):
        self.start()
        if self.current not in self.tabs.values():
            self.current = next(iter(self.tabs.values()), None) or self.context.new_page()
        return self.current

    def list_tabs(self):
        status = self.status()
        if not status["ativo"]:
            return []
        return [{"id": key, "url": None if self.profile else urlsplit(page.url)._replace(query="", fragment="").geturl(),
                 "atual": page == self.current} for key, page in self.tabs.items() if not page.is_closed()]

    def browse(self, action, *, url=None, tab=None, element=None, term=None, offset=0, kind=None, deadline=None):
        if type(offset) is not int or not 0 <= offset <= 100:
            raise ToolError("Deslocamento de inspeção inválido.")
        if action not in {"navigate", "new", "tabs"} and not self.status()["aba"]:
            raise ToolError("Nenhuma aba ativa no navegador controlado.")
        if action == "tabs":
            return {"abas": self.list_tabs()}
        page = self._page()
        self.action_origin = None
        self.navigation_origin = None
        self.deadline = min(deadline or float("inf"), monotonic() + self.timeout)
        self.resources = 0
        timeout = max(1, int((self.deadline - monotonic()) * 1000))
        if action in {"navigate", "follow"}:
            if action == "follow":
                url = self.link(element)
                if not self.public_link(url):
                    raise ToolError("O link exige interação confirmada.")
            target = canonical(url, fragments=True)
            self.http.policy.target(target)
            self.navigation_origin = self._origin(target) if action == "follow" else None
            try:
                response = page.goto(target, wait_until="domcontentloaded", timeout=timeout)
                if response is None and self._origin(page.url) != self._origin(target):
                    raise ToolError("O navegador não confirmou o carregamento do destino.")
            finally:
                self.navigation_origin = None
                self.deadline = None
        elif action in {"back", "forward", "reload"}:
            method = {"back": page.go_back, "forward": page.go_forward, "reload": page.reload}[action]
            try:
                method(wait_until="domcontentloaded", timeout=timeout)
            finally:
                self.deadline = None
            if page.url == "about:blank":
                raise ToolError("A aba retornou a uma página em branco.")
        elif action == "new":
            if len(self.tabs) >= self.max_tabs:
                raise ToolError("Limite de abas atingido.")
            self.current = self.context.new_page()
            self._invalidate_page()
        elif action in {"switch", "close_tab"}:
            selection = self.tabs.get(tab)
            if selection is None:
                raise ToolError("Aba inexistente.")
            if action == "switch":
                self.current = selection
            else:
                selection.close()
            self._invalidate_page()
            return {"abas": self.list_tabs(), "etapa": "aba_alterada"}
        elif action == "find":
            if not isinstance(term, str) or not term.strip():
                raise ToolError("Informe o texto procurado.")
            text = page.locator("body").inner_text(timeout=timeout)
            index = text.casefold().find(term.casefold())
            return {"encontrado": index >= 0, "trecho": text[max(0, index-80):index+400] if index >= 0 else ""}
        elif action == "tables":
            rows = page.locator("table tr").evaluate_all("""rows => rows.slice(0, 6).map(
                row => Array.from(row.cells).slice(0, 6).map(cell => cell.innerText.slice(0, 85)))""")
            return {"linhas": rows}
        elif action == "scroll":
            page.evaluate("window.scrollBy(0, Math.min(620, window.innerHeight))")
        if action != "inspect":
            self.elements.invalidate()
        view = self.inspect(offset=offset, term=term, kind=kind)
        if kind == "results":
            view["texto"] = self.results_text()
        if action in {"navigate", "follow", "back", "forward", "reload"}:
            view["etapa"] = "pagina_carregada"
        else:
            view["etapa"] = "pagina_rolada" if action == "scroll" else "pagina_inspecionada"
        return view

    def link(self, identifier, *, download=False):
        if not self.status()["aba"]:
            raise ToolError("Nenhuma aba ativa.")
        data = self.elements.get(self.current, identifier).data
        if not data["href"] or (data["download"] and not download):
            raise ToolError("O controle não é um link de navegação.")
        return canonical(data["href"], fragments=True)

    def public_link(self, url):
        if self.profile or not self.current or not url:
            return False
        source, target = urlsplit(self.current.url), urlsplit(url)
        if target.query or target.username or target.password:
            return False
        if target.scheme == "https" and target.netloc == "docs.python.org" and source.netloc in {"www.python.org", "docs.python.org"}:
            return bool(re.fullmatch(r"/[a-zA-Z0-9_./-]*", target.path))
        return (self._origin(url) == self._origin(self.current.url)
                and bool(re.fullmatch(r"/(?:docs?|guide|reference|api|tutorial)(?:/[a-zA-Z0-9_.-]+)*/?", target.path))
                and not re.search(r"logout|delete|remove|unsubscribe|admin|account|login|edit|install|download", target.path, re.I))

    def search_control(self):
        view = self.inspect(kind="search")
        candidates = view["elementos"]
        if len(candidates) != 1 or view["proximo_elemento"] is not None:
            if not candidates:
                raise ToolError("Campo público de pesquisa não localizado.")
            labels = ", ".join(item.get("label") or item.get("placeholder") or item.get("name", "sem rótulo")
                               for item in candidates[:4])
            raise ToolError(f"Há vários campos de pesquisa possíveis ({labels}). Indique qual deles deseja usar.")
        identifier = candidates[0]["id"]
        item = self.elements.get(self.current, identifier)
        if item.frame != self.current.main_frame or not is_search(item.data):
            raise ToolError("Campo de pesquisa fora da página principal.")
        return identifier, item

    def inspect(self, *, offset=0, term=None, kind=None):
        page = self._page()
        text = page.locator("body").inner_text(timeout=1500) if page.locator("body").count() else ""
        elements = self.elements.inspect(page, offset=offset, term=term, kind=kind)
        self.last_title = page.title()[:100]
        return {"titulo": self.last_title, "url": page.url, "texto": text[:360], "elementos": elements,
                "geracao": self.elements.generation, "proximo_elemento": offset + len(elements) if self.elements.more else None}

    def _matches_search(self, url):
        destination, key, term, extra, optional = self.search_target
        target, actual = urlsplit(destination), urlsplit(url)
        if (target.scheme, target.netloc, target.path) != (actual.scheme, actual.netloc, actual.path):
            return False
        query = parse_qs(actual.query, keep_blank_values=True)
        required = {key: [term]}
        supplied = {name: [value] for name, value in extra.items()}
        return query == required | supplied or query == required | supplied | {name: [value] for name, value in optional.items()}

    def _article_match(self, url):
        destination, _, term, extra, _ = self.search_target
        target, actual = urlsplit(destination), urlsplit(url)
        if (target.scheme, target.netloc, target.path) != ("https", "pt.wikipedia.org", "/w/index.php") or extra.get("title") != "Especial:Pesquisar":
            return False
        prefix, _, title = actual.path.removeprefix("/").partition("/")
        return (actual.scheme == target.scheme and actual.netloc == target.netloc and not actual.query and prefix == "wiki"
                and unquote(title).replace("_", " ").casefold() == term.casefold())

    def navigate_search(self, destination, term, key, extra, deadline):
        self.search_target = (destination, key, term, extra or {}, {})
        try:
            self.browse("navigate", url=destination, deadline=deadline)
            return self.search_result(term, key)
        finally:
            self.deadline = None
            self.search_target = None

    def search_result(self, term, key):
        page = self.current
        query = parse_qs(urlsplit(page.url).query)
        direct_article = bool(self.search_target and self._article_match(page.url))
        verified = (self.search_target and (self._matches_search(page.url) and term in query.get(key, ()) or direct_article)
                    and page.locator("body").count())
        blocked = page.locator("iframe[src*='captcha'], form[action*='/sorry/'], form[action*='consent']").count()
        if blocked:
            raise ToolError("O site apresentou uma etapa de consentimento ou verificação.")
        if not verified:
            raise ToolError("A página de resultados da pesquisa não foi verificada.")
        view = self.inspect(kind="results")
        heading = page.locator("h1").first
        if direct_article and (not heading.count() or heading.inner_text(timeout=1500).strip().casefold() != term.casefold()):
            raise ToolError("A Wikipédia redirecionou para um artigo cujo título não foi confirmado.")
        evidence = "Correspondência direta na Wikipédia. " + page.title() if direct_article else self.results_text()
        if not evidence:
            raise ToolError("A consulta chegou à URL de pesquisa, mas a página não exibiu resultados verificáveis.")
        return {**view, "texto": evidence, "etapa": "pesquisa_verificada"}

    def results_text(self):
        page = self.current
        main = page.locator("main, #content, [role=main]").first
        content = main.inner_text(timeout=1500) if main.count() else ""
        if re.search(r"(?:^|\n)\s*(?:results|search results|resultados|nenhum resultado|no results|no matches)", content, re.I):
            return content[:700]
        if urlsplit(page.url).hostname == "www.youtube.com":
            result = page.evaluate("""() => {
                const sections = window.ytInitialData?.contents?.twoColumnSearchResultsRenderer?.primaryContents?.sectionListRenderer?.contents;
                return (sections || []).flatMap(s => s.itemSectionRenderer?.contents || [])
                    .filter(entry => entry.videoRenderer?.title?.runs)
                    .slice(0, 5).map(entry => entry.videoRenderer.title.runs.map(run => run.text).join('')).join('\\n');
            }""")
            return result[:700]
        if self.elements.items and urlsplit(page.url).hostname == "pt.wikipedia.org":
            return "\n".join(item.data["texto"] for item in self.elements.items.values() if item.data["texto"])[:700]
        return ""

    def submit_search(self, item, term, destination, key, extra, optional, deadline):
        page = self.current
        self.deadline = None
        item.handle.fill(term, timeout=max(1, int(min(deadline - monotonic(), self.timeout) * 1000)))
        self.deadline = min(deadline, monotonic() + self.timeout)
        self.resources = 0
        self.action_origin = self._origin(destination)
        timeout = max(1, int((self.deadline - monotonic()) * 1000))
        self.search_target = (destination, key, term, extra or {}, optional or {})
        try:
            with page.expect_navigation(wait_until="domcontentloaded", timeout=timeout):
                item.handle.press("Enter", timeout=timeout)
            return self.search_result(term, key)
        except Exception as exc:
            if isinstance(exc, ToolError):
                raise
            raise ToolError("O envio não confirmou uma navegação de pesquisa. O resultado pode ser desconhecido.") from exc
        finally:
            self.deadline = None
            self.search_target = None
            self.elements.invalidate()

    def prepare(self, action, element, value=None):
        if not self.status()["aba"]:
            raise ToolError("Nenhuma aba ativa para interação.")
        page = self.current
        item = self.elements.get(page, element)
        data = item.data
        if action == "fill" and (data["tag"] not in {"input", "textarea"} or data["tipo"] not in {"", "text", "search", "url", "email", "tel", "number"}):
            raise ToolError("Campo incompatível com preenchimento.")
        if action == "select" and data["tag"] != "select":
            raise ToolError("Elemento não é uma seleção.")
        if action in {"check", "uncheck"} and data["tipo"] not in {"checkbox", "radio"}:
            raise ToolError("Elemento não é um checkbox ou radio.")
        if action in {"fill", "select"} and value is None:
            raise ToolError("A operação exige um valor.")
        if action == "click" and data["download"]:
            raise ToolError("Use a operação dedicada de download com o ID do elemento.")
        if action == "click" and data["form_sensitive"]:
            raise ToolError("O formulário envolve credenciais, dados de pagamento ou arquivos.")
        if action == "click" and data["form_method"] not in {"", "get"}:
            raise ToolError("Envio HTTP de formulários de escrita não está habilitado.")
        destination = (data["href"] or data["form_action"]) if action == "click" else ""
        if destination:
            self.http.policy.target(destination)
        form_data = {}
        if action == "click" and data["form_action"]:
            form_data = item.handle.evaluate("""e => Array.from(e.form.elements)
                .filter(x => x.name && !x.disabled && (x.name.length < 100) &&
                    (x.type !== 'radio' && x.type !== 'checkbox' || x.checked))
                .map(x => [x.name, String(x.value).slice(0, 201)]).slice(0, 30)""")
            if len(form_data) >= 30 or any(len(value) > 200 for _, value in form_data):
                raise ToolError("Formulário excede o limite de revisão.")
            from core.privacy import SECRET
            if any(SECRET.search(f"{name}=") or SECRET.search(value) for name, value in form_data):
                raise ToolError("Formulário com possível dado confidencial.")
        return {"action": action, "element": element, "value": value,
                "pagina": canonical(item.url), "dominio": urlsplit(item.url).hostname,
                "destino": destination, "controle": data["label"] or data["texto"],
                "metodo_formulario": data["form_method"], "campos": form_data,
                "navegacao_publica": bool(action == "click" and data["href"] and self.public_link(destination))}

    def interact(self, action, element, value=None, *, deadline=None, **approved):
        if not self.status()["aba"]:
            raise ToolError("Nenhuma aba ativa para interação.")
        page = self.current
        if self.prepare(action, element, value) != {"action": action, "element": element, "value": value, **approved}:
            raise ToolError("A operação mudou após a confirmação.")
        if approved["navegacao_publica"]:
            return self.browse("follow", element=element, deadline=deadline)
        item = self.elements.get(page, element)
        self.action_origin = self._origin(approved["destino"] or approved["pagina"])
        self.deadline = min(deadline or float("inf"), monotonic() + self.timeout)
        self.resources = 0
        self.elements.invalidate()
        method = {"click": item.handle.click, "fill": item.handle.fill, "select": item.handle.select_option,
                  "check": item.handle.check, "uncheck": item.handle.uncheck, "wait": item.handle.wait_for_element_state}[action]
        options = {"timeout": max(1, int((self.deadline - monotonic()) * 1000))}
        try:
            if action in {"fill", "select", "wait"}:
                method(value if action != "wait" else "visible", **options)
            else:
                method(**options)
            view = self.inspect()
            view["etapa"] = "campo_preenchido" if action == "fill" else "interacao_executada"
            return view
        finally:
            self.deadline = None

    def capture(self, *, full=False, element=None):
        if not self.status()["aba"]:
            raise ToolError("Nenhuma aba ativa para captura.")
        page = self.current
        if element:
            handle = self.elements.get(page, element).handle
            bounds = handle.bounding_box()
            if not bounds or bounds["width"] * bounds["height"] > 2_500_000:
                raise ToolError("Região fora do limite de captura.")
            return handle.screenshot(type="jpeg", quality=65)
        if full and page.evaluate("document.documentElement.scrollWidth * document.documentElement.scrollHeight") > 2_500_000:
            raise ToolError("Página acima do limite de captura completa.")
        return page.screenshot(type="jpeg", quality=65, full_page=full)
