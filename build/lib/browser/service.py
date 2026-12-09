import os
import re
from collections import Counter
from dataclasses import dataclass, field
from importlib.util import find_spec
from time import monotonic
from urllib.parse import parse_qs, urlsplit

from core.exceptions import ToolError
from core.privacy import SECRET
from internet.documents import private_dir
from internet.security import SENSITIVE, canonical
from .elements import RESULT_LINKS, ElementRegistry, SearchControlMissing, is_search


@dataclass
class PageState:
    title: str | None = None
    public_url: str | None = None
    status: int | None = None
    elapsed: float | None = None
    errors: Counter = field(default_factory=Counter)


class BrowserService:
    def __init__(self, policy, *, engine, headless, timeout, binaries, channel=None, viewport=None, locale="pt-BR",
                 accept_native_network_risk=False):
        self.policy = policy
        self.engine, self.channel, self.headless = engine, channel, headless
        self.binaries, self.timeout = binaries, timeout
        self.viewport, self.locale = viewport or {"width": 1440, "height": 900}, locale
        self.native_configured = accept_native_network_risk
        self.native_session = False
        self.driver = self.browser = self.context = self.current = self.profile = None
        self.tabs, self.pages = {}, {}
        self.serial = self.navigation_epoch = 0
        self.elements = ElementRegistry()

    @property
    def enabled(self):
        return self.native_configured or self.native_session

    def start(self):
        if not self.enabled:
            raise ToolError("A automação nativa exige accept_native_network_risk=true em config/internet.json.")
        if self.context is not None:
            if self.current is None or self.current.is_closed():
                self.current = self.context.new_page()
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
            engine = getattr(self.driver, self.engine)
            launch = {"headless": self.headless, "timeout": self.timeout * 1000}
            if self.engine == "chromium":
                launch["chromium_sandbox"] = True
                if self.channel:
                    launch["channel"] = self.channel
            options = {"viewport": self.viewport, "locale": self.locale, "accept_downloads": False}
            if self.profile:
                self.context = engine.launch_persistent_context(str(private_dir(self.profile)), **launch, **options)
            else:
                self.browser = engine.launch(**launch)
                self.context = self.browser.new_context(**options)
            self.context.set_default_timeout(self.timeout * 1000)
            self.context.on("page", self._register)
            self.context.on("close", lambda _: self._closed())
            for page in self.context.pages:
                self._register(page)
            self.current = next(iter(self.tabs.values()), None) or self.context.new_page()
            return self.status()
        except Exception as exc:
            self.close()
            raise ToolError(f"Falha ao iniciar {self.channel or self.engine}. Confira a instalação e o modo gráfico.") from exc

    def _closed(self):
        self.context = self.current = None
        self.native_session = False
        self.tabs.clear()
        self.pages.clear()
        self.elements.invalidate()

    def close(self):
        try:
            if self.context is not None:
                self.context.close()
        finally:
            try:
                if self.browser is not None:
                    self.browser.close()
            finally:
                try:
                    if self.driver is not None:
                        self.driver.stop()
                finally:
                    self.driver = self.browser = None
                    self._closed()

    def _register(self, page):
        self.serial += 1
        key = str(self.serial)
        self.tabs[key] = page
        info = self.pages[page] = PageState()

        def navigated(frame):
            self.elements.invalidate(page, frame)
            if frame == page.main_frame:
                info.title = info.public_url = None
                if page is self.current:
                    self.navigation_epoch += 1

        def closed():
            self.tabs.pop(key, None)
            self.pages.pop(page, None)
            self.elements.invalidate(page)
            if page is self.current:
                self.current = next(iter(self.tabs.values()), None)
                self.navigation_epoch += 1

        page.on("framenavigated", navigated)
        page.on("close", closed)
        page.on("pageerror", lambda _: info.errors.update(["erro_javascript"]))
        page.on("requestfailed", lambda _: info.errors.update(["falha_rede"]))
        page.on("dialog", lambda dialog: dialog.dismiss())
        page.on("download", lambda download: download.cancel())
        page.on("filechooser", lambda chooser: chooser.set_files([]))

    @staticmethod
    def _display_url(url):
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None:
            return None
        return parts._replace(query="", fragment="").geturl()

    def status(self):
        page = self.current
        info = self.pages.get(page)
        url = info.public_url if info and not self.profile else None
        return {"playwright": find_spec("playwright") is not None, "motor": self.engine, "canal": self.channel,
                "headless": self.headless, "perfil": "dedicado" if self.profile else "descartável", "transporte": "native",
                "aceite_rede_nativa": self.enabled, "ativo": self.context is not None, "abas": len(self.tabs),
                "aba": next((key for key, tab in self.tabs.items() if tab is page), None),
                "url": url, "dominio": urlsplit(url).hostname if url else None, "titulo": info.title if info and url else None,
                "geracao": self.elements.generation}

    def synchronize(self):
        page = self.current
        if page and not page.is_closed():
            from playwright.sync_api import Error

            try:
                self.validate(page.url)
                self.pages[page].public_url = self._display_url(page.url)
                self.pages[page].title = page.title()[:160]
            except (Error, ToolError):
                pass
        return self.status()

    def list_tabs(self):
        return [{"id": key, "url": self.pages[page].public_url if not self.profile else None, "atual": page is self.current}
                for key, page in self.tabs.items()]

    def diagnostic(self):
        state = self.synchronize()
        info = self.pages.get(self.current)
        return {**state, "carregamento_s": info.elapsed if info else None, "documento_http": info.status if info else None,
                "contagens": dict(info.errors) if info else {}}

    def validate(self, url):
        target = canonical(url, fragments=True)
        self.policy.target(target)
        return target

    def page(self, *, allow_blank=False):
        if self.current is None or self.current.is_closed():
            raise ToolError("Nenhuma aba ativa.")
        if not allow_blank or self.current.url != "about:blank":
            self.validate(self.current.url)
        return self.current

    def remaining(self, deadline=None):
        seconds = self.timeout if deadline is None else min(self.timeout, deadline - monotonic())
        if seconds <= 0:
            raise ToolError("Orçamento de navegação esgotado.")
        return max(1, int(seconds * 1000))

    def browse(self, action, *, url=None, tab=None, element=None, term=None, offset=0, kind=None, role=None, deadline=None):
        if action == "current":
            return {"etapa": "pagina_consultada", **self.synchronize()}
        if action == "diagnostics":
            return self.diagnostic()
        if action == "tabs":
            return {"abas": self.list_tabs()}
        from playwright.sync_api import Error

        if action in {"switch", "close_tab"}:
            if tab not in self.tabs:
                raise ToolError("Aba inexistente.")
            target = self.tabs[tab]
            if action == "switch":
                if target.url != "about:blank":
                    self.validate(target.url)
                self.current = target
                target.bring_to_front()
            else:
                target.close()
            self.elements.invalidate()
            return {"abas": self.list_tabs(), "etapa": "aba_alterada"}
        if action == "new":
            active = self.current is not None
            self.start()
            if active:
                self.current = self.context.new_page()
                self.elements.invalidate()
            return {"abas": self.list_tabs(), "etapa": "aba_alterada"}
        if action not in {"navigate", "back", "forward", "reload", "scroll", "inspect", "find", "tables"}:
            raise ToolError("Operação de navegador inválida.")
        if action == "navigate":
            url = self.validate(url)
            self.start()
        page = self.current if action == "navigate" else self.page(allow_blank=action == "inspect")
        timeout = self.remaining(deadline)
        began = monotonic()
        try:
            if action == "navigate":
                response = page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            elif action in {"back", "forward", "reload"}:
                if action != "reload":
                    direction = -1 if action == "back" else 1
                    target = page.evaluate("(d) => globalThis.navigation?.entries()[navigation.currentEntry.index + d]?.url", direction)
                    if not target:
                        raise ToolError("O navegador não expôs um destino de histórico verificável.")
                    self.validate(target)
                method = {"back": page.go_back, "forward": page.go_forward, "reload": page.reload}[action]
                response = method(wait_until="domcontentloaded", timeout=timeout)
            elif action == "scroll":
                page.mouse.wheel(0, 620)
            elif action == "find":
                match = page.get_by_text(term or "", exact=False).first
                if not term or not match.count():
                    return {"encontrado": False}
                return {"encontrado": True, "trecho": match.inner_text(timeout=timeout)[:400]}
            elif action == "tables":
                return {"linhas": page.locator("table tr").evaluate_all(
                    "rows => rows.slice(0, 6).map(row => Array.from(row.cells).slice(0, 6).map(c => c.innerText.slice(0, 85)))")}
        except Error as exc:
            raise ToolError("O navegador não confirmou a operação.") from exc
        view = self.inspect(offset=offset, term=term, kind=kind, role=role)
        if action in {"navigate", "back", "forward", "reload"}:
            info = self.pages[page]
            info.status = response.status if response is not None else None
            info.elapsed = round(monotonic() - began, 3)
            ready = (info.status is None or info.status < 400) and bool(view["texto"] or view["elementos"])
            view["etapa"] = "pagina_carregada" if ready else "pagina_parcial"
        else:
            view["etapa"] = "pagina_rolada" if action == "scroll" else "pagina_inspecionada"
        return view

    def inspect(self, *, offset=0, term=None, kind=None, role=None):
        if type(offset) is not int or not 0 <= offset <= 2000:
            raise ToolError("Deslocamento de inspeção inválido.")
        page = self.page(allow_blank=True)
        body = page.locator("body")
        text = self.results_text(page) if kind == "results" else body.inner_text(timeout=1500)[:360] if body.count() else ""
        elements = self.elements.inspect(page, offset, term, kind, role, validate_frame=self.validate)
        self.pages[page].public_url = self._display_url(page.url)
        self.pages[page].title = page.title()[:160]
        return {"titulo": self.pages[page].title, "url": page.url, "texto": text, "elementos": elements,
                "geracao": self.elements.generation, "proximo_elemento": offset + len(elements) if self.elements.more else None}

    def search_control(self, identifier=None):
        page = self.page()
        if identifier:
            item = self.elements.get(page, identifier)
            if is_search(item.data):
                return identifier, item
            raise ToolError("O elemento indicado não é um campo de pesquisa.")
        view = self.inspect(kind="search")
        items = view["elementos"]
        if not items:
            from playwright.sync_api import TimeoutError

            inputs = page.get_by_role("searchbox").or_(page.get_by_role("combobox")).or_(page.locator("textarea[name]"))
            try:
                inputs.filter(visible=True).first.wait_for(timeout=1400)
            except TimeoutError:
                pass
            view = self.inspect(kind="search")
            items = view["elementos"]
        if not items:
            raise SearchControlMissing("Campo público de pesquisa não localizado.")
        if len(items) != 1 or view["proximo_elemento"] is not None:
            raise ToolError("Há vários campos de pesquisa. Inspecione e indique um elemento.")
        identifier = items[0]["id"]
        return identifier, self.elements.get(page, identifier)

    @staticmethod
    def results_text(page):
        main = page.locator("main, #content, [role=main]").first
        content = main.inner_text(timeout=1500) if main.count() else ""
        if re.search(r"(?:^|\n)\s*(?:results|search results|resultados|nenhum resultado|no results|no matches)", content, re.I):
            return content[:700]
        return "\n".join(text.strip() for text in page.locator(RESULT_LINKS).filter(visible=True).all_inner_texts()[:8] if text.strip())[:700]

    def link(self, identifier, *, download=False):
        data = self.elements.get(self.page(), identifier).data
        if not data["href"] or data["download"] and not download:
            raise ToolError("O controle não é um link de navegação.")
        return self.validate(data["href"])

    @staticmethod
    def _origin(url):
        parts = urlsplit(url)
        return parts.scheme, parts.netloc.lower()

    @staticmethod
    def form_values(item, *, exclude_control=False):
        hidden = item.handle.evaluate("""e => Array.from(e.form?.elements || [])
            .filter(x => x.type === 'hidden' && x.name && !x.disabled && x.value).map(x => x.name)""")
        if any(SENSITIVE.search(name) or re.search(r"private|privad", name, re.I) for name in hidden):
            raise ToolError("Formulário com campo oculto potencialmente confidencial.")
        fields = item.handle.evaluate("""(e, exclude) => Array.from(e.form?.elements || [])
            .filter(x => x.name && !x.disabled && x.type !== 'hidden' && (!exclude || x !== e) &&
                !['submit','reset','button'].includes(x.type) &&
                (!['checkbox','radio'].includes(x.type) || x.checked) && x.value)
            .slice(0, 30).map(x => [x.name, String(x.value).slice(0, 201)])""", exclude_control)
        if len(fields) >= 30 or any(len(value) > 200 or SECRET.search(f"{name}=") or SECRET.search(value)
                                    or re.search(r"[^\s]+@[^\s]+|/(?:home|etc)/", value) for name, value in fields):
            raise ToolError("Formulário com valores confidenciais ou acima do limite de revisão.")
        return fields

    def prepare(self, action, element, value=None):
        if action not in {"click", "fill", "select", "press", "wait", "check", "uncheck"}:
            raise ToolError("Interação não permitida.")
        page = self.page()
        item = self.elements.get(page, element)
        self.validate(item.url)
        data = item.data
        if data["disabled"] or data["protegido"] or data["form_sensitive"]:
            raise ToolError("Controle indisponível ou protegido.")
        if action == "press" and value not in {"Escape", "Tab", "ArrowDown", "ArrowUp"}:
            raise ToolError("Tecla não permitida. Use a ferramenta de pesquisa para envio.")
        if action == "fill" and (value is None or not (data["editavel"] or data["tag"] in {"input", "textarea"}
                                 and data["tipo"] in {"", "text", "search", "url", "number"})):
            raise ToolError("Campo incompatível com preenchimento.")
        if action in {"fill", "select"} and (value is None or SECRET.search(value) or re.search(r"[^\s]+@[^\s]+|/(?:home|etc)/", value)):
            raise ToolError("Valor ausente ou potencialmente privado.")
        if action == "select" and data["tag"] != "select" or action in {"check", "uncheck"} and data["tipo"] not in {"checkbox", "radio"}:
            raise ToolError("Controle incompatível com a ação.")
        if action == "click" and data["download"]:
            raise ToolError("Use a operação dedicada de download.")
        if action == "click" and data["form_method"] not in {"", "get"}:
            raise ToolError("Envio de formulário de escrita não habilitado.")
        destination = (data["href"] or data["form_action"]) if action == "click" else ""
        if destination:
            self.validate(destination)
        return {"action": action, "element": element, "value": value, "pagina": canonical(item.url),
                "dominio": urlsplit(item.url).hostname, "destino": destination, "controle": data["label"] or data["texto"],
                "metodo_formulario": data["form_method"],
                "campos": self.form_values(item) if action == "click" and data["form_action"] else [],
                "navegacao_publica": bool(action == "click" and data["href"] and not self.profile
                    and self._origin(page.url) == self._origin(destination) and not urlsplit(destination).query
                    and re.fullmatch(r"/(?:docs?|guide|reference|api|tutorial)(?:/[a-zA-Z0-9_.-]+)*/?", urlsplit(destination).path)
                    and not re.search(r"logout|delete|remove|unsubscribe|admin|account|login|edit|install|download", destination, re.I))}

    @staticmethod
    def fill(item, term, timeout):
        item.handle.fill(term, timeout=timeout)
        if item.handle.evaluate("e => e.isContentEditable ? e.innerText : e.value") != term:
            raise ToolError("O valor do campo não foi confirmado.")

    def interact(self, action, element, value=None, *, deadline=None, **approved):
        from playwright.sync_api import Error, TimeoutError

        page = self.page()
        if self.prepare(action, element, value) != {"action": action, "element": element, "value": value, **approved}:
            raise ToolError("A operação mudou após a confirmação.")
        if approved["navegacao_publica"]:
            return self.browse("navigate", url=approved["destino"], deadline=deadline)
        item = self.elements.get(page, element)
        handle = item.handle
        earlier, tabs = page.url, set(self.tabs)
        document = page.evaluate("() => [performance.timeOrigin, document.title]") if item.data["href"] else None
        timeout = self.remaining(deadline)
        try:
            if action == "fill":
                self.fill(item, value, timeout)
            elif action in {"select", "press", "wait"}:
                method = {"select": handle.select_option, "press": handle.press, "wait": handle.wait_for_element_state}[action]
                method("visible" if action == "wait" else value, timeout=timeout)
            else:
                getattr(handle, action)(timeout=timeout)
            popup = next((other for key, other in self.tabs.items() if key not in tabs), None)
            if popup and action == "click":
                popup.wait_for_url(re.compile(r"^https?://"), timeout=timeout)
                self.validate(popup.url)
                self.current = popup
            if action == "click" and item.data["href"] and canonical(item.data["href"]) != canonical(earlier):
                target = self.current
                try:
                    target.wait_for_url(lambda actual: urlsplit(actual)[:3] == urlsplit(item.data["href"])[:3],
                                        wait_until="domcontentloaded", timeout=min(2500, timeout))
                    target.wait_for_function("old => performance.timeOrigin !== old[0] || document.title !== old[1]",
                                             arg=document, timeout=min(2500, timeout))
                except TimeoutError:
                    return {**self.inspect(), "etapa": "pagina_parcial"}
                view = self.inspect()
                return {**view, "etapa": "pagina_carregada" if view["titulo"] and view["texto"] else "pagina_parcial"}
            return {**self.inspect(), "etapa": "campo_preenchido" if action == "fill" else "interacao_executada"}
        except Error as exc:
            raise ToolError("A interação falhou. O resultado pode ser desconhecido.", state="efeito_desconhecido") from exc

    def submit_search(self, item, term, destination, key, deadline):
        from playwright.sync_api import Error

        page = self.page()
        before = page.url
        previous = page.evaluate("selector => [performance.timeOrigin, Array.from(document.querySelectorAll(selector)).slice(0, 8).map(a => a.href).join('|')]", RESULT_LINKS)
        timeout = self.remaining(deadline)
        def matches(url):
            query = parse_qs(urlsplit(url).query)
            return url != before and self._origin(url) == self._origin(destination) and (
                term in query.get(key, []) if key else any(term in values for values in query.values()))

        try:
            self.fill(item, term, timeout)
            item.handle.press("Enter", timeout=self.remaining(deadline))
            page.wait_for_url(matches, wait_until="domcontentloaded", timeout=min(8000, self.remaining(deadline)))
            self.validate(page.url)
            page.wait_for_function("""([old, selector]) => performance.timeOrigin !== old[0] ||
                Array.from(document.querySelectorAll(selector)).slice(0, 8).map(a => a.href).join('|') !== old[1]""",
                                   arg=[previous, RESULT_LINKS], timeout=min(4000, self.remaining(deadline)))
            page.locator(RESULT_LINKS + ", main h1, [role=main] h1").filter(visible=True).first.wait_for(
                timeout=min(2500, self.remaining(deadline)))
            view = self.inspect(kind="results")
        except Error as exc:
            raise ToolError("A pesquisa não apresentou resultados verificáveis. Resultado desconhecido.", state="efeito_desconhecido") from exc
        if not view["texto"]:
            raise ToolError("A consulta chegou ao destino, mas o resultado permanece desconhecido.", state="efeito_desconhecido")
        return {**view, "etapa": "pesquisa_verificada"}

    def capture(self, *, full=False, element=None):
        page = self.page()
        if element:
            return self.elements.get(page, element).handle.screenshot(type="jpeg", quality=65)
        if full and page.evaluate("document.documentElement.scrollWidth * document.documentElement.scrollHeight") > 2_500_000:
            raise ToolError("Página acima do limite de captura completa.")
        return page.screenshot(type="jpeg", quality=65, full_page=full)
