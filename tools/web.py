import re
from urllib.parse import urlsplit

from core.operational_context import mentions
from internet.sources import HTTP_URL
from internet.security import normalize_web_url, web_references
from core.exceptions import ToolError

from core.permissions import Policy, Risk
from core.tool_registry import Tool, object_schema

STR = {"type": "string", "minLength": 1, "maxLength": 2048}
SHORT = {"type": "string", "minLength": 1, "maxLength": 180}
NUM = {"type": "integer"}
BOOL = {"type": "boolean"}
QUERIES = {"type": "array", "items": SHORT, "maxItems": 4}
CLOSE_BROWSER = re.compile(r"\b(?:feche|encerre|fechar|encerrar)\s+(?:o\s+)?navegador (?:controlado|do assistente)\s*[.!?]*$", re.I)


PLAY_LABEL = re.compile(r"^(?:play(?: video)?|reproduzir(?: v[ií]deo)?|iniciar reprodu[çc][ãa]o)(?:\s*\([^)]+\))?\s*$", re.I)
ORDINALS = {"primeir": 1, "segund": 2, "terceir": 3, "quart": 4, "quint": 5, "sext": 6, "s[eé]tim": 7,
            "oitav": 8, "non": 9, "d[eé]cim": 10}
ORDINAL = r"(?:\d{1,4}[ªº°]?|(?:" + "|".join(ORDINALS) + r")[oa])"


def requested_position(text, item):
    match = re.search(r"\b(" + ORDINAL + r")\s+" + item + r"\b|\b" + item + r"\s+(" + ORDINAL + r")(?!\w)", text, re.I)
    if not match:
        return None
    position = (match[1] or match[2]).lower().rstrip("ªº°")
    if position.isdecimal():
        return int(position) or None
    return next(number for word, number in ORDINALS.items() if re.fullmatch(word + "[oa]", position))


def choices(*values):
    return {"type": "string", "enum": list(values)}


def tools_for(web, selector):
    def prepare_download(args):
        reference, element = args.get("reference"), args.get("element")
        if bool(reference) == bool(element):
            raise ToolError("Informe somente reference (URL ou ID de fonte) ou element (ID de link na aba).")
        target = web.browser.link(element, download=True) if element else web.resolve(reference)
        return {"reference": reference, "url": target, "diretorio": str(web.downloads.directory)}

    def download(reference, url, diretorio):
        return web.download(reference, url=url)

    def prepare_interaction(args):
        return web.browser.prepare(**args)

    def authorize_interaction(permissions, args):
        if args["navegacao_publica"]:
            return permissions.check("interagir_pagina", args, op="browser.click_navigation")
        return permissions.check("interagir_pagina", args, Policy.ASK, Risk.TRANSFER)

    def prepare_browser(args):
        if args["action"] == "navigate":
            return {**args, "reference": web.resolve(args.get("reference"), browser=True)}
        if args["action"] == "stop" and not CLOSE_BROWSER.search(web.text):
            raise ToolError("O encerramento do navegador exige pedido explícito do usuário.")
        return args

    return [
        Tool("capacidades_web", "Habilita ferramentas web do perfil durante o turno; use antes de navegar, ler, analisar ou exportar.",
             object_schema({"grupo": choices("pesquisa", "leitura", "navegador", "documentos", "visao", "relatorio")}, ("grupo",)),
             selector.enable, "web_discovery", Risk.READ, Policy.ALLOW, definition_schema=selector.discovery_schema),
        Tool("pesquisar_web", "Busca rápida; retorna fontes ainda não lidas. Para resposta com fontes oficiais, prefira pesquisar_aprofundado.",
             object_schema({"queries": QUERIES, "mode": choices("web", "news", "images", "videos"), "domain": SHORT,
                            "period": choices("d", "w", "m", "y"), "limit": NUM, "region": SHORT}, ("queries",)),
             lambda **args: web.search(**args, authorized=True), "web_search", Risk.WEB, Policy.ALLOW,
             authorize=web.authorize_search),
        Tool("pesquisar_aprofundado", "Pesquisa e lê fontes em uma chamada. Prefira para comparações, informação atual e referências; use termos públicos.",
             object_schema({"queries": QUERIES}, ("queries",)), lambda queries: web.research.run(queries, authorized=True),
             "web_search", Risk.WEB, Policy.ALLOW, authorize=lambda perms, args: web.authorize_search(perms, args, deep=True)),
        Tool("ler_pagina", "Lê ID de fonte ou URL dada pelo usuário. Use offset para paginar; em table, offset é o índice da tabela.",
             object_schema({"reference": STR, "action": choices("text", "links", "table"), "offset": NUM, "term": SHORT}, ("reference",)),
             web.read, "web_read", Risk.WEB, Policy.ALLOW),
        Tool("consultar_fontes", "Lista referências recentes desta sessão.",
             object_schema({}), lambda: {"fontes": list(web.sources.items.values())[-5:]}, "web_read", Risk.READ, Policy.ALLOW),
        Tool("navegador", "Navega em abas controladas. read lê parágrafos (paragraph começa em 1 e offset segue proximo). inspect: results ordena links, pagination acha páginas, media verifica reprodução. Reinspecione após navegar.",
             object_schema({"action": choices("start", "stop", "navigate", "inspect", "new", "switch", "close_tab", "tabs", "back", "forward", "reload", "scroll", "find", "read", "tables", "current", "diagnostics"),
                            "reference": STR, "tab": SHORT, "element": SHORT, "term": SHORT, "offset": NUM, "paragraph": NUM, "kind": choices("search", "search_controls", "results", "pagination", "media"),
                            "role": choices("button", "link", "searchbox", "textbox", "combobox", "checkbox", "menuitem", "tab")}, ("action",)),
             web.browse, "browser", Risk.WEB, Policy.ALLOW, prepare=prepare_browser),
        Tool("interagir_pagina", "Interage por ID válido da aba. Links documentais reconhecidos permitem leitura pública; outros cliques e formulários exigem autorização.",
             object_schema({"action": choices("click", "fill", "select", "check", "uncheck", "wait", "press"), "element": SHORT, "value": SHORT},
                           ("action", "element")),
             web.interact, "browser", Risk.TRANSFER, Policy.ASK, prepare=prepare_interaction, authorize=authorize_interaction),
        Tool("pesquisar_no_site", "Pesquisa no site da aba. term contém apenas a consulta. Para campo oculto, inspecione search_controls. Leia os resultados para relatá-los.",
             object_schema({"action": choices("locate", "fill", "search"), "term": SHORT, "element": SHORT}),
             web.site_search, "browser", Risk.WEB, Policy.ALLOW, prepare=web.prepare_site_search, authorize=web.authorize_site_search),
        Tool("baixar_arquivo", "Baixa documento público por reference ou por element. Para ler o PDF salvo, use o id em ler_pdf.",
             object_schema({"reference": STR, "element": SHORT}), download, "documents", Risk.WRITE, Policy.ASK, prepare=prepare_download,
             authorize=lambda perms, args: perms.check("baixar_arquivo", args, Policy.ASK, Risk.WRITE,
                 minimum=Policy.ALLOW if web.requested_download() and not web.temporary else Policy.ASK)),
        Tool("ler_pdf", "Lê até cinco páginas de PDF. Para o arquivo baixado, use seu id como reference. Sem first e last, lê a primeira página.",
             object_schema({"reference": STR, "first": NUM, "last": NUM, "term": SHORT}, ("reference",)),
             web.document, "documents", Risk.READ, Policy.ALLOW),
        Tool("analisar_pagina_visual", "Descreve a página ou localiza visualmente um controle com action=locate e target. Confirme a pista no DOM.",
             object_schema({"full": BOOL, "element": SHORT, "action": choices("capture", "analyze", "locate"), "target": SHORT, "reference": STR, "page": NUM}), web.analyze, "vision", Risk.READ, Policy.ALLOW,
             authorize=lambda perms, args: perms.check("analisar_pagina_visual", args, Policy.ALLOW, Risk.READ,
                 extra=("browser.capture_screenshot",) if args.get("action", "analyze") in {"analyze", "locate"} and not args.get("reference") else ())),
        Tool("exportar_relatorio_pesquisa", "Exporta texto e referências após confirmação do usuário.",
             object_schema({"objective": SHORT, "summary": STR, "format": choices("md", "json", "txt")},
                           ("objective", "summary", "format")),
             web.export, "web_report", Risk.WRITE, Policy.ASK),
    ]


GROUPS = {"pesquisa": "web_search", "leitura": "web_read", "navegador": "browser", "documentos": "documents",
          "visao": "vision", "relatorio": "web_report"}


class WebSelection:
    def __init__(self, web, registry, local, extra):
        self.web, self.registry, self.local, self.extra = web, registry, frozenset(local), frozenset(extra)
        self.groups = set()
        self.is_public_task = False
        self.finished_research = False
        self.desktop_open = False

    def browser_plan(self, text):
        web = self.web
        status = web.browser.status()
        sites = [site for site in web.sites.values() if any(mentions(text, alias) for alias in site["aliases"])]
        explicit = web_references(text)
        reference = next(iter(explicit)) if len(explicit) == 1 else sites[0]["url"] if not explicit and len(sites) == 1 else None
        if reference and len(sites) == 1:
            parsed = urlsplit(reference)
            if (parsed.scheme, parsed.path, parsed.query, parsed.fragment) == ("https", "/", "", "") and parsed.netloc in sites[0]["aliases"]:
                reference = sites[0]["url"]
        locate = r"(?:encontr[ae]|localiz[ae]|procur[ae]|ach[ae])"
        search_intent = r"(?:pesquis[ae]|busqu[ea]|procur[ae]|(?:faça|fazer) uma pesquisa)"
        operation = bool(re.match(r"\s*(?:agora\s+)?(?:pesquis[ae]|busqu[ea]|procur[ae]|mand[ae] pesquisar|escreva|digita|digite|clique|abra o primeiro|volt[ae]|avance|role|mostre os resultados|troque de aba|recarregue|atualiza|(?:troca|troque|alter[ae]) a pesquisa)\b", text, re.I))
        visual = bool(re.search(r"screenshot|captur[ea]|descreva visualmente", text, re.I) and
                      re.search(r"página|aba|navegador|imagem", text, re.I))
        on_page = bool(re.search(r"\b(?:nessa|nesta) (?:página|aba)|página atual|(?:neste|nesse|no mesmo) site\b", text, re.I))
        closing = re.fullmatch(r"\s*feche (?:a|esta) aba(?:\s+(\d+))?[.!]?\s*", text, re.I)
        show_results = bool(re.search(r"\b(?:mostr[ae]|list[ae]|exib[ae])\b.*\b(?:resultados|títulos)\b", text, re.I))
        self.page_read = bool(re.search(r"\b(?:par[áa]grafo|resum[aoei]\w*|s[ií]ntese|analise|avalie|texto|conte[úu]do|(?:o que|quais dados)\s+(?:diz|est[áa]|consta|mostra))\b", text, re.I)
                              and re.search(r"\b(?:p[áa]gina|artigo|aba|wikipedia|wikip[ée]dia|site)\b", text, re.I))
        self.video_position = requested_position(text, r"v[ií]deo")
        self.playback = bool(re.search(r"\b(?:play|reprodu[çz]\w*|toque)\b", text, re.I)
                             and re.search(r"\b(?:v[íi]deos?|[áa]udio|player)\b", text, re.I))
        result_target = r"(?:p[áa]gina|resultado|v[ií]deo|link)"
        self.result_navigation = bool(requested_position(text, result_target) or re.search(
            r"\b(?:pr[óo]xim[oa]|[úu]ltim[oa])\s+" + result_target +
            r"\b|\b" + result_target + r"s?\s+(?:anterior(?:es)?|pr[óo]xim[oa])\b", text, re.I))
        self.paragraph = requested_position(text, r"par[áa]grafo") if self.page_read else None
        self.result_page = (requested_position(text, r"p[áa]gina") if self.result_navigation and
                            not (self.page_read or self.playback) and re.search(r"pesquisa|resultados", text, re.I) else None)
        self.web_continuation = bool((self.page_read or self.playback or self.result_navigation) and (
            status["aba"] or web.desktop_url or web.browser_searches or web.previous_search_results
            or self.page_read and (reference or web.sources.items)))
        continuation = bool(status["aba"] or web.desktop_url) and (operation or on_page or closing or show_results
                        or web.search_context() and re.match(r"\s*(?:informe|insira|coloque)\b", text, re.I))
        search_field = bool(re.search(r"(?:campo|barra|caixa|interface) (?:de )?(?:pesquisa|busca)", text, re.I))
        open_site = reference and re.match(r"\s*(?:abr[ae]|acess[ae]|entr[ae])\b", text, re.I)
        if re.search(r"navegador padrão|navegador pessoal", text, re.I):
            self.desktop_open = True
            return None
        controlled = bool(self.web_continuation or visual or re.search(r"navegador (?:controlado|do assistente|aberto)|elementos da página|campo de pesquisa|barra de pesquisa", text, re.I)
                          or search_field or reference and (re.search(r"\b(?:abr[ae]|acess[ae]|acessar|entr[ae])\b.*\b(?:pesquis|busqu|procur|cliqu|naveg)", text, re.I)
                                            or any(re.search(r"\b(?:n[ao]|em)\s+" + re.escape(alias) + r"(?!\w)", text, re.I)
                                                   for site in sites for alias in site["aliases"])
                                            and re.search(r"pesquis|busque", text, re.I))
                          or continuation and (not re.match(r"\s*(?:agora\s+)?" + search_intent + r"\b", text, re.I) or on_page
                                              or web.desktop_url and (not self.is_public_task or web.search_context())
                                              or re.match(r"\s*agora\b", text, re.I))
                          and not re.search(r"na (?:internet|web)|fontes oficiais|minhas memórias", text, re.I))
        if not controlled:
            self.desktop_open = bool(open_site)
            return None
        def step(action, label, **args):
            return ("navegador", {"action": action, **args}, label)
        def site_step(action, label, **args):
            return ("pesquisar_no_site", {"action": action, **args}, label)
        plan = []
        if not reference and web.desktop_url and (continuation or search_field) and not closing:
            plan.append(step("navigate", "página aberta no navegador controlado", reference=web.desktop_url))
        if re.search(r"\b(?:não|nunca|sem)\b", text, re.I):
            return plan
        if CLOSE_BROWSER.search(text):
            return [step("stop", "navegador interno encerrado")]
        if not reference and re.search(r"\b(?:abra|inicie|abrir|iniciar)\s+(?:o\s+)?navegador (?:controlado|do assistente)\s*[.!?]*$", text, re.I):
            return [step("start", "navegador interno iniciado")]
        if visual:
            action = "analyze" if re.search(r"analise|descreva|visualment|layout|cores|modelo visual", text, re.I) else "capture"
            return [("analisar_pagina_visual", {"action": action, "full": bool(re.search(r"completa|inteira", text, re.I))},
                     "análise visual" if action == "analyze" else "captura")]
        if self.web_continuation:
            current_url = web.browser.current.url if web.browser.current else None
            if not (self.playback and self.video_position) or self.page_read or web.browser.profile:
                return []
            if re.search(r"\b(?:e|depois|em seguida)\s+(?:volte|avance|abra|acesse|clique|leia|mostre|liste|selecione)\b", text, re.I):
                return []
            if reference:
                domain = (urlsplit(reference).hostname or "").removeprefix("www.")
                searches = {url: item for url, item in web.browser_searches.items()
                            if (urlsplit(url).hostname or "").removeprefix("www.") == domain}
            else:
                searches = web.browser_searches
            search = searches.get(current_url)
            if not search and len(searches) == 1:
                search = next(iter(searches.values()))
            if search:
                if current_url != search["url"]:
                    plan = [step("navigate", "pesquisa anterior aberta", reference=search["url"])]
                return [*plan,
                        step("inspect", "resultado localizado", kind="results", offset=self.video_position - 1),
                        ("interagir_pagina", {"action": "click", "element": "@result"}, "resultado aberto"),
                        step("inspect", "player inspecionado", kind="media")]
            return []
        if reference and re.search(r"abr[ae]|acess[ae]|acessar|entr[ae]|faça|fazer uma pesquisa|pesquise|busque|procura|procure|navegue", text, re.I):
            plan.append(step("navigate", "página carregada", reference=reference))
        fill = re.search(r"\b(?:escreva|digit[ae]|preencha|insira|coloque)\s+(.+)$", text, re.I)
        if fill and (search_field or web.search_context()):
            if re.match(r"^(?:n[ao]|em)\s+(?:terminal|editor|documento|aplicativo)\b", fill[1], re.I):
                return None
            if search_field and reference and not plan and (status.get("dominio") or "").removeprefix("www.") != (
                    urlsplit(reference).hostname or "").removeprefix("www."):
                plan.append(step("navigate", "página carregada", reference=reference))
            term = fill[1].strip(' ."!?\'')
            if re.match(r"^(?:n[ao]|em|a|o)\s+(?:barra|campo|caixa)\b", term, re.I):
                marked = re.search(r"\b(?:o termo|o texto|com)\s+(.+)$", term, re.I)
                simple = re.match(r"n[ao] (?:barra|campo|caixa) de (?:pesquisa|busca)\s+(.+)$", term, re.I)
                term = marked[1] if marked else simple[1] if simple and not re.match(r"d[oea]\b", simple[1], re.I) else ""
            term = re.sub(r"^(?:o nome|o termo|o texto)\s+|\s+(?:nela|nele|na barra.*|no campo.*|na caixa.*)$", "", term, flags=re.I)
            if term:
                return [*plan, site_step("fill", "campo preenchido", term=term.strip(' ."!?\''))]
            return []
        search = (re.search(r"\b(?:troca|troque|alter[ae]) a pesquisa para (.+)$", text, re.I)
                  or re.search(r"\b" + search_intent + r"\b\s*(?:nele\s+|nela\s+)?(.*)$", text, re.I))
        if re.search(locate, text, re.I) and search_field:
            return [*plan, site_step("locate", "campo localizado")]
        if search and reference and not open_site:
            self.model_search = True
            current = (status.get("dominio") or "").removeprefix("www.")
            target = (urlsplit(reference).hostname or "").removeprefix("www.")
            return [] if current == target else plan
        if search:
            term = re.sub(r"^(?:(?:repositórios|projetos|vídeos)\s+)?(?:por|sobre|de)\s+", "", search[1].strip(), flags=re.I)
            for site in sites:
                aliases = "|".join(re.escape(alias) for alias in site["aliases"])
                term = re.sub(r"^(?:n[ao]|em)\s+(?:" + aliases + r")\s+(?:(?:sobre|por)\s+)?", "", term, flags=re.I)
                term = re.sub(r"\s+(?:n[ao]|em)\s+(?:" + aliases + r")[.!?]*$", "", term, flags=re.I)
            term = re.split(r"\s+(?:utilizando|usando)\s+(?:os|as)\s+elementos", term, flags=re.I)[0].strip(' ."\'!?')
            if len(term) <= 180:
                return [*plan, site_step("search", "página de resultados verificada", **({"term": term} if term else {}))]
        if re.search(r"\b(?:mande|manda) pesquisar\b", text, re.I) and status["aba"]:
            return [*plan, site_step("search", "página de resultados verificada")]
        tab = re.search(r"\b(?:aba|guia)\s+(\d+)\b", text, re.I)
        if tab and re.search(r"troque|alterne|selecione", text, re.I):
            return [*plan, step("switch", "aba selecionada", tab=tab[1])]
        if closing and status["aba"]:
            return [step("close_tab", "aba fechada", tab=closing[1] or status["aba"])]
        if re.search(r"troque de aba|alterne de aba", text, re.I):
            alternatives = [item["id"] for item in web.browser.list_tabs() if not item["atual"]]
            if len(alternatives) == 1:
                return [step("switch", "aba selecionada", tab=alternatives[0])]
        if show_results and not re.search(r"\b(?:clique|abra|acesse|leia|resuma|selecione)\b", text, re.I):
            return [*plan, step("inspect", "resultados exibidos", kind="results")]
        for pattern, action in ((r"\bvolt[ae]\b", "back"), (r"avance", "forward"), (r"\brole\b", "scroll"),
                                (r"página atual", "current"), (r"recarregue|atualiza", "reload")):
            if re.fullmatch(r"\s*(?:agora\s+)?(?:mostre a |consulte a )?(?:" + pattern +
                            r")(?: a página| para a página anterior| uma página)?[.!?]?\s*", text, re.I):
                return [*plan, step(action, "página consultada")]
        secondary = re.search(r"\b(?:clique|selecione|inspecione|localize|navegue|role|extraia|encontre|mostre|leia|feche|tutorial|e)\b", text, re.I)
        return plan if plan and re.search(r"\b(?:abr[ae]|acess[ae]|entr[ae])\b", text, re.I) and not secondary else []

    def begin(self, text, model):
        self.groups.clear()
        self.finished_research = False
        self.need_source_discovery = False
        self.web.begin(text, model)
        self.is_public_task = self.web.public_scope
        self.model_search = False
        self.desktop_open = False
        plan = self.browser_plan(text)
        self.search_opener = None
        self.selected_result = None
        self.play_control = None
        self.recovering = False
        self.desktop_transition = False
        self.browser_evidence = set()
        self.candidate_video_ids = set()
        self.opened_requested_video = False
        self.browser_task = plan is not None
        if self.browser_task and (any(step[0] == "pesquisar_no_site" for step in plan)
                                  or re.search(r"(?:campo|barra|caixa) de (?:pesquisa|busca)", text, re.I)):
            self.web.remember_search_context()
        self.web.operational.begin("navegador" if self.browser_task else "", plan[-1][2] if plan else "", plan or [])
        self.browser_requirement = ""
        if self.browser_task and (not plan or self.model_search):
            self.browser_requirement = "operacao_verificada"
            for pattern, evidence in ((r"\b(?:pesquise|busque|fazer uma pesquisa)\b", "pesquisa_verificada"),
                                      (r"\b(?:controles|inspecione)\b", "pagina_inspecionada"),
                                      (r"\b(?:escreva|preencha|digite)\b", "campo_preenchido"),
                                      (r"\b(?:clique|selecione)\b", "interacao_executada"),
                                      (r"\b(?:abra|acesse|acessar|navegue)\b", "pagina_carregada")):
                if re.search(pattern, text, re.I):
                    self.browser_requirement = evidence
                    break
        if self.browser_task:
            if self.web_continuation:
                self.browser_requirement = ("reproducao_verificada" if self.playback else
                                            "conteudo_lido" if self.page_read else
                                            "pagina_de_resultados_verificada" if self.result_page else "pagina_carregada")
                if self.page_read:
                    self.groups.add("web_read")
            self.web.public_scope = True
            if not plan or self.model_search:
                references = web_references(text)
                if not references:
                    references = {site["url"] for site in self.web.sites.values()
                                  if any(mentions(text, alias) for alias in site["aliases"])}
                if len(references) == 1:
                    self.web.operational.evidence["destino_solicitado"] = next(iter(references))
        self.document_task = bool(re.search(r"pdf|último arquivo|acabou de baixar|\bbaixe\b", text, re.I))
        if self.document_task:
            self.groups.add("documents")
            if re.search(r"este documento|desta página|link atual", text, re.I) and self.web.browser.status()["aba"]:
                self.groups.add("browser")
            direct = HTTP_URL.findall(text)
            if len(direct) == 1 and self.web.requested_download() and re.match(r"\s*(?:baixe|faça o download)\b", text, re.I):
                self.web.operational.begin("documentos", "arquivo verificado",
                                           [("baixar_arquivo", {"reference": direct[0].rstrip(".,;")}, "arquivo baixado e verificado")])
            if self.web.last_download and re.search(r"\b(?:leia|ler)\b", text, re.I) and re.search(r"último|acabou de baixar", text, re.I):
                self.web.operational.pending.append(("ler_pdf", {"reference": self.web.last_download}, "PDF lido"))
        if self.browser_task:
            self.groups.add("browser")
            if not plan and not self.web_continuation and re.search(r"acesse|acessar|abra|entre n[oa]", text, re.I):
                self.groups.add("web_search")
            if re.search(r"captur|visual|screenshot", text, re.I):
                self.groups.add("vision")
            return
        if "http://" in text or "https://" in text:
            self.groups.add("web_read")
        elif re.search(r"\b(pesquis\w*|compar\w*|internet|web|notícias|documentação|fontes)\b", text, re.I):
            self.groups.add("web_search")

    def next_step(self):
        name, args, _ = self.web.operational.pending[0]
        element = {"@search_open": self.search_opener, "@result": self.selected_result,
                   "@play": self.play_control}.get(args.get("element"), args.get("element"))
        if "element" in args:
            return (name, {**args, "element": element}) if element else None
        return name, args

    def recover_browser(self, result):
        operational = self.web.operational
        if not self.browser_task or not operational.pending:
            return False
        missing = result.get("recuperacao") == "localizar_campo"
        if result.get("recuperacao") == "reinspecionar" and self.recovering != "modelo":
            return self.replan_browser(operational.pending[0][1])
        if not missing or self.recovering == "modelo":
            return False
        _, args, _ = operational.pending[0]
        if not self.recovering:
            operational.recovery = {"erro": result["erro"], "acao": args.get("action")}
            operational.errors.clear()
            operational.pending[:0] = [
                ("navegador", {"action": "inspect", "kind": "search_controls"}, "localizar abertura da pesquisa"),
                ("interagir_pagina", {"action": "click", "element": "@search_open"}, "abrir interface de pesquisa")]
            self.recovering = "inspecao"
            return True
        return self.replan_browser(args)

    def replan_browser(self, args):
        operational = self.web.operational
        self.browser_requirement = {"locate": "campo_localizado", "fill": "campo_preenchido",
                                    "search": "pesquisa_verificada"}.get(args.get("action"), "operacao_verificada")
        operational.recovery = {"etapas": operational.snapshot()["pendentes"], "concluidas": list(operational.completed),
                                "erro": operational.errors[-1] if operational.errors else operational.recovery.get("erro", ""),
                                "acao": args.get("action"),
                                "orientacao": ("Use kind=results para localizar o resultado e kind=media para confirmar o player."
                                               if self.playback else "Inspecione kind=search ou search_controls. Revalide o DOM antes de agir.")}
        if self.playback:
            self.browser_requirement = "reproducao_verificada"
        operational.pending.clear()
        operational.completed.clear()
        self.groups.add("vision")
        operational.errors.clear()
        self.recovering = "modelo"
        return True

    def advance(self, result):
        operational = self.web.operational
        if not operational.pending or result.get("ok") is False:
            return
        name, args, label = operational.pending[0]
        if label == "localizar abertura da pesquisa":
            matches = [item for item in result.get("elementos", [])
                       if (item["tag"] in {"button", "summary"} or item.get("role") == "button")
                       and not (item.get("disabled") or item.get("form_method") or item.get("href"))
                       and not re.search(r"voz|voice|imag|visual", item.get("label", ""), re.I)]
            if len(matches) != 1 or result.get("proximo_elemento") is not None:
                self.replan_browser(operational.pending[-1][1])
                return
            self.search_opener = matches[0]["id"]
        if label == "resultado localizado":
            self.selected_result = next((item["id"] for item in result.get("elementos", [])
                                         if item.get("ordem") == self.video_position), None)
            if not self.selected_result:
                self.replan_browser(args)
                return
        if label == "resultado aberto" and result.get("etapa") != "pagina_carregada":
            self.replan_browser(args)
            return
        if label in {"player inspecionado", "reprodução verificada"} and result.get("etapa") != "reproducao_verificada":
            controls = [item["id"] for item in result.get("elementos", [])
                        if not item.get("disabled") and PLAY_LABEL.search(item.get("label") or item.get("texto", ""))]
            if label == "player inspecionado" and len(controls) == 1 and result.get("proximo_elemento") is None:
                self.play_control = controls[0]
                operational.pending.extend([
                    ("interagir_pagina", {"action": "click", "element": "@play"}, "controle de reprodução acionado"),
                    ("navegador", {"action": "inspect", "kind": "media"}, "reprodução verificada")])
            else:
                self.replan_browser(args)
                return
        if label == "resultados exibidos" and not result.get("texto"):
            operational.errors[:] = ["A aba atual não exibe resultados reconhecidos."]
            return
        requirement = {"navigate": "pagina_carregada", "locate": "campo_localizado",
                       "fill": "campo_preenchido", "search": "pesquisa_verificada"}.get(args.get("action"))
        if (args.get("action") == "start" and result.get("ativo") is not True
                or args.get("action") == "stop" and result.get("ativo") is not False
                or requirement and result.get("etapa") != requirement or name == "baixar_arquivo"
                and not (result.get("arquivo") and result.get("sha256") and result.get("bytes"))
                or name == "ler_pdf" and not result.get("paginas") or name == "analisar_pagina_visual"
                and not result.get("analise" if args["action"] == "analyze" else "captura")):
            operational.errors[:] = ["A ferramenta não retornou a evidência esperada."]
            return
        if label == "página aberta no navegador controlado":
            self.desktop_transition = True
        operational.completed.append(label)
        operational.pending.pop(0)

    def planned_answer(self, result):
        operational = self.web.operational
        if operational.pending:
            if not operational.errors:
                operational.errors[:] = ["O limite de etapas foi atingido."]
            completed = ", ".join(operational.completed)
            prefix = f"Etapas verificadas: {completed}. " if completed else ""
            name, args, _ = operational.pending[0]
            action = {"navigate": "carregar a página", "start": "iniciar o navegador",
                      "stop": "encerrar o navegador", "locate": "localizar o campo", "fill": "preencher o campo", "search": "executar a pesquisa"}.get(args.get("action"), name)
            label = "Etapa pendente"
            if result.get("estado") in {"recusada", "proibida"}:
                label = "Etapa encerrada"
                operational.pending.clear()
            return self.with_transition(f"{prefix}{label} ({action}). {operational.errors[-1]}")
        if result.get("arquivo") and result.get("sha256"):
            return f"Arquivo baixado e verificado. {result['arquivo']} ({result['bytes']} bytes). SHA-256 {result['sha256']}."
        if result.get("analise"):
            return f"Análise da captura pelo modelo {result['modelo']}:\n\n{result['analise']}"
        if result.get("paginas"):
            pages = "\n\n".join(item["texto"][:1000] for item in result["paginas"] if item.get("texto"))
            return self.web.sources.verify(pages or "O PDF foi aberto, mas as páginas consultadas não renderam texto.")
        if result.get("etapa") == "reproducao_verificada" and self.playback:
            title = result.get("titulo")
            return self.web.sources.verify(f"Reprodução verificada{f' em {title}' if title else ''}.")
        label = operational.completed[-1].capitalize()
        detail = result.get("titulo") or result.get("controle") or result.get("captura")
        answer = f"{label}. " + (detail + ". " if detail else "") + (result.get("url") or "")
        if result.get("texto") and operational.pending == [] and label in {"Página de resultados verificada", "Página inspecionada", "Resultados exibidos"}:
            details = result["texto"]
            if label == "Resultados exibidos":
                count = re.search(r"\b(\d{1,2}|dois|duas|três|quatro|cinco)\s+primeir", self.web.text, re.I)
                if count:
                    word = count[1].casefold()
                    total = int(word) if word.isdecimal() else {"dois": 2, "duas": 2, "três": 3, "quatro": 4, "cinco": 5}[word]
                    details = "\n".join(details.splitlines()[:total])
            answer += "\n\n" + details
        return self.with_transition(answer.strip())

    def with_transition(self, content):
        if self.desktop_transition:
            return "Abri o site em uma aba do navegador controlado para continuar a interação. " + content
        return content

    def verify_browser_answer(self, content):
        if self.browser_requirement and self.browser_requirement not in self.browser_evidence:
            detail = self.web.operational.errors[-1] if self.web.operational.errors else "A etapa solicitada ficou pendente."
            return self.with_transition("O navegador não confirmou a conclusão da operação. " + detail)
        if self.result_page and self.browser_requirement == "pagina_de_resultados_verificada" and not re.search(
                r"\b(?:e|depois|em seguida)\s+(?:abra|acesse|clique|leia|mostre|liste|selecione|extraia|compare)\b",
                self.web.text, re.I):
            content = f"Página {self.result_page} dos resultados de pesquisa verificada."
        return self.with_transition(content)

    def enabled_tools(self):
        if not self.web.enabled:
            return self.local
        local = self.local
        if self.browser_task:
            local = frozenset()
        if not self.browser_task and self.is_public_task and not self.document_task and not re.search(r"\b(ram|sistema|aplicativo|terminal|comando|abra)\b", self.web.text, re.I):
            local = self.local & {"obter_informacoes_sistema"}
        if self.need_source_discovery:
            return {tool.name for tool in self.registry.list(self.extra) if tool.category == "web_search"}
        return local | {tool.name for tool in self.registry.list(self.extra)
                             if (tool.category == "web_discovery" or tool.category in self.groups)
                             and not (self.browser_task and tool.category == "web_search" and self.web.operational.pending)
                             and not (self.is_public_task and tool.name == "pesquisar_web" and "web_read" not in self.groups
                                      and len(self.web.text.split()) > 7 and not re.search(r"notícias|imagens|vídeos|resultados", self.web.text, re.I))}

    def after(self, name, result, arguments=None):
        if name == "ler_pagina" and result.get("recuperacao") == "descobrir_fonte" and self.is_public_task and not self.browser_task:
            self.need_source_discovery = any(tool.category == "web_search" for tool in self.registry.list(self.extra))
        if name == "abrir_site" and result.get("ok") is not False and arguments:
            try:
                self.web.desktop_url = normalize_web_url(arguments["url"])
            except (KeyError, ToolError):
                self.web.desktop_url = None
        if self.browser_task and result.get("ok") is not False and self.playback and self.video_position:
            args = arguments or {}
            if name == "navegador" and args.get("kind") == "results":
                self.candidate_video_ids.update(item["id"] for item in result.get("elementos", [])
                                                if item.get("ordem") == self.video_position)
            if result.get("etapa") == "pagina_carregada":
                provider_ids = {row["id"] for row in self.web.previous_search_results
                                if row["modo"] == "videos" and row["ordem"] == self.video_position}
                self.opened_requested_video = (name == "interagir_pagina" and args.get("element") in self.candidate_video_ids
                                               or name == "navegador" and args.get("reference") in provider_ids)
                self.browser_evidence.discard("reproducao_verificada")
        if self.browser_task and result.get("ok") is not False and self.result_page:
            if name == "navegador" and result.get("pagina_atual") == self.result_page:
                self.browser_evidence.add("pagina_de_resultados_verificada")
            if name == "interagir_pagina" and result.get("etapa") == "pagina_carregada":
                control = result.get("controle_acionado", "")
                if requested_position(control, r"(?:p[áa]gina|page)") == self.result_page or control.strip() == str(self.result_page):
                    self.browser_evidence.add("pagina_de_resultados_verificada")
        if (self.browser_task and not self.paragraph and name == "ler_pagina" and result.get("ok") is not False
                and (result.get("texto") or result.get("trecho"))):
            self.browser_evidence.add("conteudo_lido")
        if result.get("ok") is not False and self.browser_task and result.get("etapa") and result["etapa"] != "pagina_parcial":
            stage = result["etapa"]
            wrong_paragraph = stage == "conteudo_lido" and self.paragraph and not any(
                block.get("paragrafo") == self.paragraph for block in result.get("blocos", []))
            wrong_video = stage == "reproducao_verificada" and self.video_position and not self.opened_requested_video
            if not (wrong_paragraph or wrong_video):
                self.browser_evidence.update({stage, "operacao_verificada"})
            if name == "interagir_pagina" and result["etapa"] == "pagina_carregada":
                self.browser_evidence.add("interacao_executada")
        if self.browser_task or self.document_task or self.web.operational.pending:
            self.web.operational.record(name, result)
        if name == "pesquisar_aprofundado" and result.get("suficiente") and self.web.public_scope and not self.browser_task:
            self.finished_research = not re.search(r"\b(abra|baixe|baixar|download|salve|exporte|navegue|ram|sistema|terminal|comando|aplicativo)\b", self.web.text, re.I)
        if name in {"pesquisar_web", "pesquisar_aprofundado"} and (result.get("resultados") or result.get("fontes_extraidas")):
            self.need_source_discovery = False
            self.groups.add("web_read")

    def discovery_schema(self):
        tools = self.registry.list(self.extra)
        groups = [group for group, category in GROUPS.items() if any(tool.category == category for tool in tools)]
        return object_schema({"grupo": choices(*groups)}, ("grupo",))

    def enable(self, grupo):
        category = GROUPS[grupo]
        if self.desktop_open and category in {"browser", "vision"}:
            return {"ok": False, "erro": "A abertura simples de URL pertence à ferramenta abrir_site do desktop."}
        candidates = [tool for tool in self.registry.list(self.extra) if tool.category == category]
        if not candidates:
            tools = [tool for detail in self.registry.skills(details=True).values() for name in detail["ferramentas"]
                     if (tool := self.registry.get(name)).category == category]
            states = [self.registry.status(tool, self.extra) for tool in tools]
            states.sort(key=lambda item: (item[0] != "proibida", "perfil" in (item[1] or "")))
            state, reason = states[0]
            return {"ok": False, "estado": state, "erro": reason, "perfil": self.registry.agent_id}
        pending = all(self.registry.status(tool, self.extra)[0] == "autorizacao_pendente" for tool in candidates)
        # Mantém a seleção compacta. Grupos continuam disponíveis por nova descoberta.
        if self.browser_task and self.web.browser.status()["aba"] and category == "web_search":
            return {"ok": False, "erro": "Use os controles da aba para esta operação."}
        self.groups = {category} | ({"browser"} if self.browser_task else set())
        if pending:
            return {"ok": False, "estado": "autorizacao_pendente", "grupo": grupo,
                    "erro": "Aceite da rede nativa pendente. Use navegador com start ou navigate para apresentar a autorização."}
        return {"ok": True, "grupo": grupo}
