import json
import re
from collections import Counter
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
from time import monotonic
from uuid import uuid4
from urllib.parse import urlsplit

from browser.service import BrowserService
from browser.vision import VisionService
from core.paths import RuntimePaths
from core.config_io import read_object
from core.exceptions import ToolError
from core.operational_context import OperationalContext, mentions
from core.privacy import SECRET
from core.permissions import Permissions, Policy, SEARCH, require_allowed
from storage.database import now
from .content_extractor import extract
from .documents import Downloads, pdf, render_pdf, save_chunks
from .http_client import HTTPClient
from .public_docs import related_terms
from .research import ResearchService
from .search import DDGSProvider, GitHubProvider, SearchManager, SearchQuery, WikimediaProvider
from .security import NetworkPolicy, canonical, normalize_web_url, public_record, web_references
from .sources import SourceDiscoveryRequired, HTTP_URL, SourceRegistry, WebRepository


class WebService:
    def __init__(self, config, root, client, models, session_service, confirm, *, temporary=False):
        validate_config(config, models)
        paths = root if isinstance(root, RuntimePaths) else RuntimePaths.select("development", root=root)
        catalog = paths.config / "sites.json"
        self.sites = validate_sites(read_object(catalog)) if catalog.is_file() else {}
        self.operational = OperationalContext()
        self.draft = None
        self.search_page = None
        self.browser_searches = {}
        self.previous_search_results = []
        self.desktop_url = None
        self.last_download = None
        self.config, self.session_service = config, session_service
        self.permissions = confirm if isinstance(confirm, Permissions) else Permissions({}, confirm)
        self.mode = "normal"
        self.public_scope = False
        self.release = None
        self.query_cache = {}
        self.temporary, self.enabled = temporary, config["enabled"]
        self.repository = WebRepository(session_service.sessions) if session_service else None
        policy = NetworkPolicy(config["local_test_origins"])
        if any(port in (client.local_ports if hasattr(type(client), "local_ports") else {11434}) for _, _, port in policy.local):
            raise ValueError("Uma porta de inferência não é permitida na lista de testes web.")
        self.http = HTTPClient(policy, config["timeout"], config["max_response_bytes"])
        providers = {"ddgs": DDGSProvider(), "wikimedia": WikimediaProvider(self.http), "github": GitHubProvider(self.http)}
        self.searcher = SearchManager([providers[key] for key in config["providers"]], timeout=config["timeout"])
        native_consent = config.get("accept_native_network_risk")
        self.legacy_native_consent = False
        if native_consent is None and paths.mode == "development":
            consent_file = paths.data / "browser-native-network-consent"
            native_consent = consent_file.is_file() and consent_file.read_text(encoding="utf-8").strip() == "accepted"
            self.legacy_native_consent = native_consent
        self.browser = BrowserService(policy, engine=config["browser_engine"], headless=config["headless"],
                                      timeout=config["browser_timeout"], binaries=paths.storage(config["browser_binaries"], "cache"),
                                      channel=config.get("browser_channel"), viewport=config.get("browser_viewport"),
                                      locale=config.get("browser_locale", "pt-BR"),
                                      accept_native_network_risk=native_consent)
        self.vision = VisionService(client, config.get("visual_model"), models)
        self.downloads = Downloads(self.http, paths.storage(config["downloads"]), config["max_download_bytes"])
        self.reports = paths.storage(config["reports"])
        self.profiles = paths.storage(config["profiles"])
        self.research = ResearchService(self)
        self.sources = SourceRegistry()
        self.files = {}
        self.totals = Counter()
        self.cache = {}
        self.captures = {}
        self.report_queries = []
        self.report_sources = []
        self.scope = None
        self.session_enabled = {}
        self.used = False

    def sync(self):
        session = self.session_service.active if self.session_service else "temporary"
        if self.scope != session:
            self.browser.close()
            self.browser.profile = None
            self.operational = OperationalContext()
            self.draft = self.last_download = self.desktop_url = self.search_page = None
            self.browser_searches.clear()
            self.previous_search_results.clear()
            self.enabled = self.session_enabled.get(session, self.config["enabled"])
            self.sources.reset(self.repository.list(session, "source") if self.repository and session else ())
            self.files = {row["id"]: row for row in self.repository.list(session, "download")} if self.repository and session else {}
            self.last_download = next(iter(self.files), None)
            self.totals.clear()
            self.cache.clear()
            self.query_cache.clear()
            self.captures.clear()
            self.report_queries.clear()
            self.report_sources.clear()
            self.scope = session

    def remember_search_context(self):
        if self.browser.current is not None:
            self.search_page = (self.browser.current, self.browser.navigation_epoch)

    def search_context(self):
        return self.search_page is not None and self.search_page == (self.browser.current, self.browser.navigation_epoch)

    def remember_browser_search(self, result):
        tab = self.browser.status()["aba"]
        if not tab or self.browser.profile or not result.get("url"):
            return
        url = normalize_web_url(result["url"])
        self.browser_searches.pop(url, None)
        self.browser_searches[url] = {"aba": tab, "url": url, "titulo": result.get("titulo", "")}
        if len(self.browser_searches) > 6:
            self.browser_searches.pop(next(iter(self.browser_searches)))

    def operational_snapshot(self):
        snapshot = {**self.browser.status(), **self.operational.snapshot()}
        if self.operational.search_field in self.browser.elements.items:
            snapshot["campo"] = self.operational.search_field
        if self.search_context():
            snapshot["objetivo_na_aba"] = "pesquisa no site"
        if self.desktop_url:
            snapshot["abertura_navegador_padrao"] = public_record(self.desktop_url)
        if self.browser_searches and not self.browser.profile:
            snapshot["pesquisas_no_navegador"] = list(reversed(self.browser_searches.values()))[:3]
        if self.previous_search_results:
            snapshot["resultados_da_ultima_busca_web"] = self.previous_search_results[:8]
        read = [{"id": item["id"], "titulo": item.get("titulo", "")[:100], "url": public_record(item["url"])}
                for item in reversed(self.sources.items.values()) if item["estado"] == "extraido"]
        if read:
            snapshot["paginas_consultadas"] = read[:3]
        return snapshot

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.session_enabled[self.scope] = enabled

    def select_profile(self, name):
        if self.temporary or not self.config["persistent_profiles"]:
            raise ToolError("Perfis persistentes indisponíveis. Habilite-os na configuração local em sessão persistente.")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", name):
            raise ToolError("Nome de perfil inválido.")
        self.browser.close()
        self.browser.profile = self.profiles / self.session_service.sessions.agent / name

    def begin(self, text, model):
        self.sync()
        self.browser.synchronize()
        self.text, self.model = text, model
        self.release = None
        self.public_scope = bool(re.search(r"\b(pesquis\w*|compar\w*|consulte|documentação)\b", text, re.I)
                                 and not self.http.policy.local
                                 and not re.search(r"\b(?:não|nunca)\s+(?:pesquis\w*|consulte|use a internet)", text, re.I)
                                 and not re.search(r"\b(memóri\w*|histórico|privad\w*|arquiv\w*|preferênci\w*|minh[ao]s?|meus?)\b", text, re.I))
        self.task_limits = {"fast": (2, 3, 45), "normal": (6, 8, 120), "deep": (10, 12, 180)}[self.mode]
        self.deadline = monotonic() + min(self.config["task_seconds"], self.task_limits[2])
        self.counts = Counter()
        if self.temporary or not self.config["cache_seconds"]:
            self.query_cache.clear()
            self.cache.clear()
        self.sources.used.clear()
        self.used = False

    def charge(self, category):
        if not self.enabled:
            raise ToolError("Internet desabilitada nesta sessão.")
        remaining = self.deadline - monotonic()
        limit = self.config.get("max_" + category, 4)
        if category in {"queries", "pages"}:
            limit = min(limit, self.task_limits[0 if category == "queries" else 1])
        if remaining <= 0 or self.counts[category] >= limit:
            raise ToolError("Orçamento web da solicitação esgotado.")
        self.used = True
        self.counts[category] += 1
        self.totals[category] += 1
        if self.repository:
            self.persist("metric", {"id": uuid4().hex, "operacao": category})
        return remaining

    def persist(self, kind, item):
        if self.repository and self.scope:
            self.repository.add(self.scope, kind, item)

    @contextmanager
    def measured(self, category):
        started = monotonic()
        try:
            yield
        finally:
            duration = monotonic() - started
            self.totals[category] += duration
            if self.repository:
                self.persist("timing", {"id": uuid4().hex, "operacao": category, "segundos": duration})

    def source(self, url, **attrs):
        item = self.sources.register(url, **attrs)
        if item["estado"] == "extraido" and item["id"] not in self.report_sources:
            self.report_sources = [*self.report_sources[-11:], item["id"]]
        if not self.http.policy.local:
            self.persist("source", self.sources.persistent(item))
        return item

    def authorize_search(self, permissions, args, *, deep=False):
        if not self.enabled or monotonic() >= self.deadline:
            raise ToolError("A tarefa web expirou ou está desabilitada.")
        terms = self.search_terms(args["queries"], args.get("domain"))
        user_words = set(re.findall(r"\w+", self.text.casefold()))
        noise = set("pesquise pesquiso internet qual quais para mais principais versão documentação oficial suas sobre usando utilizando fontes compare".split())
        topic = {word for word in user_words - noise if len(word) >= 4} | related_terms(self.text)
        needs_review = False
        for term in terms:
            words = set(re.findall(r"\w+", term.casefold()))
            if SECRET.search(term) or re.search(r"[^\s]+@[^\s]+\.[^\s]+|\d{10,}|/(?:home|etc)/|\b(?:senha|token|cpf|cookie|credencia(?:l|is))\b", term, re.I):
                raise ToolError("Consulta com possível dado protegido bloqueada.")
            if not words <= user_words:
                needs_review |= not (self.public_scope and words & topic and
                                     not re.search(r"\b(memóri\w*|histórico|privad\w*|arquiv\w*|minh[ao]s?|meus?)\b", term, re.I))
        operation = "internet.deep_research" if deep else SEARCH[args.get("mode", "web")]
        extra = ["internet.search_public", "internet.read_public_page"] if deep else []
        if needs_review:
            extra.append("internet.review_query")
        return permissions.check("pesquisar_aprofundado" if deep else "pesquisar_web",
                                 {"provedores": self.config["providers"], "consultas": terms,
                                  "motivo": "termos fora do escopo público reconhecido" if needs_review else "pesquisa pública",
                                  "leitura_de_fontes_publicas": deep},
                                 op=operation, extra=extra)

    @staticmethod
    def search_terms(queries, domain=None):
        if not queries or len(queries) > 4 or any(not isinstance(query, str) or not query.strip() or len(query) > 180 for query in queries):
            raise ToolError("Informe até quatro consultas públicas válidas.")
        if domain and (not re.fullmatch(r"[a-zA-Z0-9.-]{1,100}", domain) or "." not in domain):
            raise ToolError("Informe somente um domínio para restringir a pesquisa.")
        return [query.strip() + (f" site:{domain}" if domain else "") for query in queries]

    def search(self, queries, mode="web", domain=None, period=None, limit=None, region=None, *, exclude=(), authorized=False):
        limit = self.config["default_results"] if limit is None else limit
        region = self.config["region"] if region is None else region
        if mode not in SEARCH or not re.fullmatch(r"[a-z]{2,3}-[a-z]{2,3}", region) or type(limit) is not int or not 1 <= limit <= 12:
            raise ToolError("Modo, região ou limite de pesquisa inválido.")
        if not authorized:
            require_allowed(self.authorize_search(self.permissions, {"queries": queries, "domain": domain, "mode": mode}))
        terms = self.search_terms(queries, domain)
        results = {}
        for query in terms:
            if not self.enabled or self.deadline <= monotonic():
                raise ToolError("Orçamento web esgotado ou internet desabilitada.")
            key = (" ".join(query.casefold().split()), mode, region, period, tuple(sorted(exclude)))
            cached = self.query_cache.get(key)
            if cached and cached[2] >= limit and monotonic() - cached[0] < (self.config["cache_seconds"] or 1):
                rows = cached[1][:limit]
                self.totals["consultas_reutilizadas"] += 1
                self.used = True
            else:
                self.charge("queries")
                with self.measured("busca_s"):
                    rows = self.searcher.query(SearchQuery(query, mode, region, period, limit), self.deadline, exclude=exclude)
                if len(self.query_cache) >= 48:
                    self.query_cache.pop(next(iter(self.query_cache)))
                self.query_cache[key] = (monotonic(), rows, limit)
            if query not in self.report_queries:
                self.report_queries = [*self.report_queries[-11:], query]
            for row in rows:
                if domain and row["dominio"] != domain.lower() and not row["dominio"].endswith("." + domain.lower()):
                    continue
                source = self.source(row["url"], state="encontrado", title=row.get("titulo"), date=row.get("publicado"))
                results.setdefault(row["url"], {"id": source["id"], **row})
        result = {"resultados": list(results.values())[:limit]}
        if result["resultados"]:
            self.previous_search_results = [{"ordem": index, "id": row["id"], "titulo": row.get("titulo", "")[:100], "modo": mode}
                                            for index, row in enumerate(result["resultados"], 1)]
        if not results:
            result["observacao"] = "Sem resultados verificáveis. Tente outra consulta ou informe uma URL pública."
        return result

    def resolve(self, reference, *, browser=False):
        if not isinstance(reference, str):
            raise ToolError("Informe uma URL autorizada ou um ID de fonte.")
        if reference in self.sources.items:
            return self.sources.get(reference)["url"]
        for name, site in self.sites.items():
            if reference.casefold() in {name, *site["aliases"], site["url"].casefold()} and any(
                    mentions(self.text, alias) for alias in site["aliases"]):
                return canonical(site["url"], fragments=True)
        if browser:
            url = normalize_web_url(reference)
            if url == self.desktop_url or (not self.browser.profile and url in self.browser_searches):
                return url
            if url not in web_references(self.text) and url not in {item["url"] for item in self.sources.items.values()}:
                raise ToolError("Use um endereço da solicitação ou uma referência de fonte.")
            return url
        url = canonical(reference, fragments=True)
        explicit = set()
        for match in HTTP_URL.findall(self.text):
            try:
                explicit.add(canonical(match.rstrip(".,;"), fragments=True))
            except ToolError:
                pass
        if url not in explicit and url not in {item["url"] for item in self.sources.items.values()}:
            raise SourceDiscoveryRequired("A URL ainda não foi autorizada pela solicitação nem descoberta por uma ferramenta. "
                            "Para localizar fontes públicas, use pesquisar_aprofundado ou pesquisar_web e reutilize um ID retornado.")
        return url

    def read(self, reference, action="text", offset=0, term=None):
        url = self.resolve(reference)
        if type(offset) is not int or not 0 <= offset <= 100_000:
            raise ToolError("Deslocamento fora do limite.")
        if not self.enabled or self.deadline <= monotonic():
            raise ToolError("Orçamento web esgotado ou internet desabilitada.")
        self.counts["leituras"] += 1
        if self.counts["leituras"] > self.task_limits[1] * 3:
            raise ToolError("Limite de leituras da tarefa atingido.")
        known = next((item for item in self.sources.items.values() if url in {item["url"], item["original"]}), None)
        cached = self.cache.get(url)
        persisted = (self.repository.content(self.scope, known["id"], self.config["source_retention_seconds"])
                     if self.repository and known and action != "links" and self.config["source_retention_seconds"] else None)
        if cached and monotonic() - cached[0] < max(1, self.config["cache_seconds"]):
            _, source, page = cached
            self.totals["paginas_reutilizadas"] += 1
        elif persisted and known:
            page, source = persisted, known
            self.totals["paginas_reutilizadas"] += 1
        else:
            remaining = self.charge("pages")
            with self.measured("rede_s"):
                response = self.http.get(url, timeout=remaining)
            self.source(response.url, state="acessado", original=url, mime=response.mime)
            with self.measured("extracao_s"):
                page = extract(response)
            if page.get("principal") and len(page["texto"]) < 220:
                page["texto"] = page["principal"]
            state = "extraido" if page["texto"].strip() or page.get("links") or page.get("tabelas") else "acessado"
            source = self.source(response.url, state=state, original=url,
                                 title=page.get("titulo"), mime=response.mime, date=page.get("publicado"))
            if self.config["cache_seconds"] and (not self.temporary or self.public_scope):
                if len(self.cache) >= 12:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[url] = (monotonic(), source, page)
            if (self.repository and self.config["source_retention_seconds"] and state == "extraido"
                    and not self.http.policy.local and "?" not in response.url and "?" not in url):
                data = {"texto": page["texto"][:self.config["source_content_chars"]],
                        "tabelas": [[[cell[:100] for cell in row[:6]] for row in table[:12]] for table in page.get("tabelas", [])[:2]]}
                self.repository.save_content(self.scope, source["id"], data, self.config["source_retention_count"],
                                             self.config["source_retention_seconds"])
        self.used = True
        if source["estado"] == "extraido":
            self.sources.used.add(source["id"])
        text = page["texto"]
        info = {"fonte": source}
        if action == "links":
            info["links"] = [self.source(link["url"], state="encontrado", title=link["texto"])
                             for link in page.get("links", [])[offset:offset+5]]
        elif action == "table":
            tables = page.get("tabelas", [])
            info["linhas"] = [[cell[:85] for cell in row[:6]] for row in tables[offset][:5]] if offset < len(tables) else []
        else:
            if term:
                match = text.casefold().find(term.casefold(), offset)
                if match < 0:
                    return {**info, "texto": "", "encontrado": False}
                offset = max(offset, match - 30)
            info.update(texto=text[offset:offset+900], proximo=offset+900 if len(text) > offset+900 else None)
            if not text.strip():
                info["limite"] = "Sem texto extraído. A página pode depender de JavaScript."
        return info

    def requested_download(self):
        return bool(re.search(r"\b(baixe|baixar|faça o download|fazer o download)\b", self.text, re.I)
                    and not re.search(r"\b(?:não|nunca|sem)\s+(?:baixe|baixar|download|faça o download)", self.text, re.I))

    def download(self, reference, *, url=None):
        remaining = self.charge("downloads")
        url = url or self.resolve(reference)
        with self.measured("download_s"):
            item = self.downloads.download(url, remaining)
        if not (self.downloads.directory / item["arquivo"]).is_file():
            raise ToolError("O arquivo baixado não foi encontrado no diretório dedicado.")
        self.files[item["id"]] = item
        self.last_download = item["id"]
        self.persist("download", {**item, "url": public_record(item["url"])})
        return item

    def document(self, reference, first=1, last=None, term=None):
        remaining = self.charge("pages")
        if reference in self.files:
            item = self.files[reference]
            data = self.downloads.pdf_bytes(item["arquivo"], expected=item)
            source_url = item["url"]
        else:
            with self.measured("rede_s"):
                response = self.http.get(self.resolve(reference), timeout=remaining, limit=self.downloads.limit)
            data, source_url = response.body, response.url
        with self.measured("extracao_s"):
            result = pdf(data, first=first, last=last, term=term)
        has_text = any(page["texto"].strip() for page in result["paginas"])
        source = self.source(source_url, state="extraido" if has_text else "acessado",
                             title=result["metadados"].get("title"), mime="application/pdf")
        return {"fonte": source, "estado": "texto_extraido" if has_text else "sem_texto",
                **({"arquivo_id": reference} if reference in self.files else {}), **result}

    def browse(self, action, reference=None, tab=None, element=None, term=None, offset=0, kind=None, role=None, paragraph=None):
        if self.enabled or action not in {"current", "tabs"}:
            self.charge("actions")
        if action in {"show", "hide", "start", "stop"}:
            if action == "stop":
                self.browser.close()
                return self.browser.status()
            if action in {"show", "hide"} and self.browser.headless != (action == "hide"):
                if self.browser.context:
                    raise ToolError("Feche as abas com /browser close antes de trocar o modo.")
                self.browser.headless = action == "hide"
            return {"estado_execucao": "iniciada", **self.browser.start()}
        if action == "close_tab":
            requested = re.fullmatch(r"\s*feche (?:a|esta) aba(?:\s+(\d+))?[.!]?\s*", self.text, re.I)
            if not requested or (requested[1] or self.browser.status()["aba"]) != tab:
                raise ToolError("O fechamento de abas exige pedido explícito do usuário.")
        url = self.resolve(reference, browser=True) if action == "navigate" else None
        with self.measured("navegacao_s"):
            result = self.browser.browse(action, url=url, tab=tab, element=element, term=term, offset=offset, kind=kind, role=role, deadline=self.deadline,
                                         **({"paragraph": paragraph} if paragraph is not None else {}))
        if action == "diagnostics":
            result["ultima_acao"] = self.operational.last_action or None
            result["ultimo_erro"] = self.operational.errors[-1] if self.operational.errors else None
        if action == "navigate" and result.get("etapa") == "pagina_carregada":
            self.desktop_url = None
        return self.record_browser_page(result)

    def record_browser_page(self, result):
        if not self.browser.profile and (result.get("texto") or result.get("blocos")) and result.get("url", "").startswith(("https://", "http://")):
            result["fonte"] = self.source(result["url"], state="extraido", title=result.get("titulo"), mime="text/html")
        return result

    def prepare_site_search(self, args):
        status = self.browser.status()
        if not status["aba"]:
            raise ToolError("Nenhuma aba ativa para pesquisar.")
        action = args.get("action", "search")
        if action == "locate":
            return {"action": action, "element": args.get("element")}
        if action == "search" and re.search(r"\b(?:não|nunca|sem)\s+(?:envie|enviar|submeta|pesquisar|pesquise|busque)\b", self.text, re.I):
            raise ToolError("O pedido não autoriza enviar uma pesquisa.")
        if monotonic() >= self.deadline:
            raise ToolError("Orçamento de navegação esgotado.")
        term = args.get("term")
        page = self.browser.current
        if term is None and self.draft and self.draft[:3] == (page, page.url, self.browser.navigation_epoch):
            term = self.draft[3]
        if not term or len(term) > 180 or SECRET.search(term) or re.search(r"[^\s]+@[^\s]+|\d{10,}|/(?:home|etc)/", term):
            raise ToolError("Informe um termo público, sem credenciais ou dados privados.")
        explicit = mentions(self.text, term) or term in self.text
        prior = self.draft == (page, page.url, self.browser.navigation_epoch, term) and bool(re.search(r"\b(?:pesquis(?:e|ar)|busque|envie|enter)\b", self.text, re.I))
        public_term = explicit or prior
        url = urlsplit(page.url)
        site = next((site for site in self.sites.values() if "search" in site and url.netloc == urlsplit(site["url"]).netloc
                     and url.scheme == "https"), None)
        identifier, item = self.browser.search_control(args.get("element"))
        data = item.data
        if data["form_sensitive"]:
            raise ToolError("O campo pertence a um formulário com credenciais, pagamentos ou arquivos.")
        destination, key = data["form_action"], data["name"]
        public = bool(site and public_term and not self.browser.profile)
        fields = []
        if action == "search":
            if item.frame != page.main_frame:
                raise ToolError("Envio de pesquisa em frame exige revisão no documento principal.")
            if destination:
                if not key or data["form_method"] != "get" or self.browser._origin(destination) != self.browser._origin(page.url):
                    raise ToolError("A pesquisa exige formulário GET no domínio da página.")
                self.browser.validate(destination)
                fields = self.browser.form_values(item, exclude_control=True)
                target = urlsplit(destination)
                public = bool(public and not fields and not target.query and site["search"] == [target.path, key])
            else:
                if not public_term or data["role"] not in {"combobox", "searchbox"}:
                    raise ToolError("Envio sem formulário exige um controle semântico e termo público fornecido pelo usuário.")
                destination, public = self.browser.validate(page.url), False
        return {"action": action, "term": term, "destination": destination, "key": key,
                "public": public, "element": identifier, "fields": fields}

    def authorize_site_search(self, permissions, args):
        op = {"locate": "browser.inspect_page", "fill": "browser.fill_search", "search": "browser.submit_search"}[args["action"]]
        if args["action"] != "locate" and not args["public"]:
            op = "browser.fill_form" if args["action"] == "fill" else "browser.submit_form"
        return permissions.check("pesquisar_no_site", args, op=op)

    def site_search(self, action, term=None, destination=None, key=None, public=False, element=None, fields=None):
        self.charge("actions")
        browser = self.browser
        with self.measured("navegacao_s"):
            if action == "locate":
                self.remember_search_context()
                identifier, item = browser.search_control(element)
                return {"campo": identifier, "controle": item.data["label"], "etapa": "campo_localizado"}
            approved = {"action": action, "term": term, "destination": destination, "key": key,
                        "public": public, "element": element, "fields": fields}
            if self.prepare_site_search({"action": action, "term": term, "element": element}) != approved:
                raise ToolError("O campo ou formulário mudou após a confirmação.")
            page = browser.page()
            item = browser.elements.get(page, element)
            if action == "fill":
                browser.fill(item, term, browser.remaining(self.deadline))
                self.draft = (page, page.url, browser.navigation_epoch, term) if not browser.profile else None
                return {"campo": element, "etapa": "campo_preenchido"}
            self.draft = None
            result = browser.submit_search(item, term, destination, key, self.deadline)
            if result.get("etapa") == "pesquisa_verificada":
                self.remember_browser_search(result)
            return result

    def interact(self, **args):
        self.charge("actions")
        with self.measured("navegacao_s"):
            result = self.browser.interact(deadline=self.deadline, **args)
        return self.record_browser_page(result) if result.get("etapa") == "pagina_carregada" else result

    def capture(self, full, element):
        try:
            image = self.browser.capture(full=full, element=element)
        except ToolError as exc:
            if not full or element or "limite" not in str(exc):
                raise
            image = b""
        return self.browser.capture() if full and not element and not 0 < len(image) <= 1_500_000 else image

    def analyze(self, full=False, element=None, action="analyze", reference=None, page=1, target=None):
        self.charge("vision")
        if action == "capture":
            image = self.capture(full, element)
            if not 0 < len(image) <= 1_500_000:
                raise ToolError("Captura acima do limite.")
            identifier = "img-" + uuid4().hex[:10]
            if len(self.captures) >= 2:
                self.captures.pop(next(iter(self.captures)))
            self.captures[identifier] = image
            return {"captura": identifier, "bytes": len(image), "armazenamento": "memória"}
        if reference in self.captures:
            image = self.captures[reference]
        elif reference:
            if reference in self.files:
                image = render_pdf(self.downloads.pdf_bytes(self.files[reference]["arquivo"], expected=self.files[reference]), page)
            else:
                with self.measured("rede_s"):
                    reply = self.http.get(self.resolve(reference), timeout=self.deadline - monotonic(), limit=2_000_000)
                if reply.mime == "application/pdf":
                    image = render_pdf(reply.body, page)
                elif reply.mime in {"image/png", "image/jpeg", "image/webp"}:
                    image = reply.body
                else:
                    raise ToolError("Informe uma captura, imagem pública ou PDF.")
        else:
            image = self.capture(full, element)
        prompt = "Descreva em português a organização visual, componentes e gráficos legíveis. Indique incertezas."
        if action == "locate":
            if not target:
                raise ToolError("Informe qual controle deve ser localizado.")
            prompt = ("Localize apenas o controle representado por este alvo: " + json.dumps(target, ensure_ascii=False)
                      + '. Responda só com JSON {"encontrado":bool,"tipo":"...","referencia_visual":"..."}. Sem coordenadas.')
        with self.measured("visao_s"):
            result = self.vision.analyze(image, prompt, self.model, self.deadline - monotonic())
        if action != "locate":
            return result
        raw = result.pop("analise").strip()
        try:
            hint = json.loads(raw.removeprefix("```json").removesuffix("```").strip())
            if not isinstance(hint, dict) or type(hint.get("encontrado")) is not bool:
                raise ValueError
        except (ValueError, TypeError):
            raise ToolError("A visão não retornou uma pista estruturada.")
        return {**result, "pista_visual": {"encontrado": hint["encontrado"],
                "tipo": str(hint.get("tipo", ""))[:60], "referencia_visual": str(hint.get("referencia_visual", ""))[:160],
                "acao_sugerida": "validar_elemento_dom"}}

    def export(self, objective, summary, format):
        self.charge("exports")
        keys = [key for key in self.report_sources if key in self.sources.items]
        sources = [self.sources.persistent(self.sources.get(key)) for key in keys]
        payload = {"objetivo": objective, "data": now(), "consultas": self.report_queries,
                   "resumo": self.sources.verify(summary, sources=keys), "fontes": sources}
        body = json.dumps(payload, ensure_ascii=False, indent=2) if format == "json" else (
            ("\n".join([("# " if format == "md" else "") + objective, "", payload["data"], *payload["consultas"],
                         "", payload["resumo"], ""])))
        filename = f"pesquisa-{uuid4().hex[:12]}.{format}"
        save_chunks(self.reports, filename, (body.encode(),))
        return {"arquivo": str(self.reports / filename)}

    def finish(self, diagnostics):
        self.deadline = monotonic()
        if self.used and self.repository:
            self.persist("task", {"id": uuid4().hex, "modo": self.mode, **diagnostics, "web": dict(self.counts)})

    def stats(self):
        self.sync()
        totals = dict(self.totals)
        if self.repository and self.scope:
            totals["operacoes_recentes"] = dict(Counter(row["operacao"] for row in self.repository.list(self.scope, "metric", 500)))
            timed = Counter()
            for row in self.repository.list(self.scope, "timing", 500):
                timed[row["operacao"]] += row["segundos"]
            totals["tempos_recentes_s"] = dict(timed)
            totals["tarefas_recentes"] = self.repository.list(self.scope, "task", 5)
        return {**totals, "fontes": len(self.sources.items), "arquivos": len(self.files)}

    def status(self):
        browser = self.browser.status()
        return {"ativo": self.enabled, "provedores_configurados": self.config["providers"],
                "ddgs_instalado": find_spec("ddgs") is not None, "navegador": browser}


def validate_sites(sites):
    for name, site in sites.items():
        if (not name or not isinstance(site, dict) or not isinstance(site.get("aliases"), list)
                or any(not isinstance(alias, str) or not alias.strip() for alias in site["aliases"])
                or not isinstance(site.get("url"), str)):
            raise ValueError(f"Entrada inválida em sites.json: {name}.")
        try:
            canonical(site["url"], fragments=True)
        except ToolError as exc:
            raise ValueError(f"URL inválida em sites.json: {name}.") from exc
        search = site.get("search")
        if "search" in site and (not isinstance(search, list) or len(search) != 2
                                 or not all(isinstance(value, str) and value for value in search)
                                 or not search[0].startswith("/")):
            raise ValueError(f"Formulário de pesquisa inválido em sites.json: {name}.")
    return sites


def validate_config(config, models):
    if type(config.get("accept_native_network_risk", False)) is not bool:
        raise ValueError("accept_native_network_risk deve ser booleano.")
    if config.get("browser_channel") not in {None, "chrome", "chromium"} or (
            config.get("browser_channel") and config["browser_engine"] != "chromium"):
        raise ValueError("Canal do navegador inválido.")
    viewport = config.get("browser_viewport", {"width": 1440, "height": 900})
    if not isinstance(viewport, dict) or set(viewport) != {"width", "height"} or any(
            type(value) is not int or not 320 <= value <= 3840 for value in viewport.values()):
        raise ValueError("Viewport do navegador inválido.")
    if not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", config.get("browser_locale", "pt-BR")):
        raise ValueError("Locale do navegador inválido.")
    for name in ("enabled", "headless", "persistent_profiles"):
        if type(config[name]) is not bool:
            raise ValueError("Opções booleanas da internet inválidas.")
    for key, maximum in {"timeout": 60, "browser_timeout": 60, "task_seconds": 300, "max_queries": 30,
                         "max_pages": 40, "max_actions": 60, "default_results": 12, "max_vision": 4, "max_download_bytes": 64_000_000,
                         "max_response_bytes": 8_000_000}.items():
        if type(config[key]) is not int or not 0 < config[key] <= maximum:
            raise ValueError(f"Limite de internet inválido em {key}.")
    for name, maximum in {"source_retention_seconds": 86400, "source_retention_count": 100, "source_content_chars": 50000}.items():
        if type(config[name]) is not int or not (0 if name.endswith("seconds") else 1) <= config[name] <= maximum:
            raise ValueError(f"Limite de fontes inválido em {name}.")
    if type(config["cache_seconds"]) is not int or not 0 <= config["cache_seconds"] <= 300:
        raise ValueError("Duração de cache inválida.")
    if config["browser_engine"] not in {"chromium", "firefox"} or ("visual_model" in config and config["visual_model"] not in models):
        raise ValueError("Navegador ou modelo visual inválido.")
    providers = config["providers"]
    if (not isinstance(providers, list) or any(name not in ("ddgs", "wikimedia", "github") for name in providers)
            or len(set(providers)) != len(providers) or not re.fullmatch(r"[a-z]{2,3}-[a-z]{2,3}", config["region"])):
        raise ValueError("Provedores ou região inválidos.")
    for name in ("downloads", "reports", "browser_binaries", "profiles"):
        if not isinstance(config[name], str) or not config[name] or ".." in Path(config[name]).parts:
            raise ValueError("Caminho de internet inválido.")
