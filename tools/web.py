import json
import re
from urllib.parse import urlsplit

from core.operational_context import mentions
from internet.sources import HTTP_URL

from core.permissions import Policy, Risk
from core.tool_registry import Tool, object_schema

STR = {"type": "string", "minLength": 1, "maxLength": 2048}
SHORT = {"type": "string", "minLength": 1, "maxLength": 180}
NUM = {"type": "integer"}
BOOL = {"type": "boolean"}
QUERIES = {"type": "array", "items": SHORT, "maxItems": 4}


def choices(*values):
    return {"type": "string", "enum": list(values)}


def tools_for(web, selector):
    def prepare_download(args):
        reference = args.get("reference")
        target = web.browser.link(args["element"], download=True) if args.get("element") else web.resolve(reference)
        return {"reference": reference, "url": target, "diretorio": str(web.downloads.directory)}

    def download(reference, url, diretorio):
        return web.download(reference, url=url)

    def prepare_interaction(args):
        return web.browser.prepare(**args)

    def authorize_interaction(permissions, args):
        if args["navegacao_publica"]:
            return permissions.check("interagir_pagina", args, op="browser.click_navigation")
        return permissions.check("interagir_pagina", args, Policy.ASK, Risk.TRANSFER)

    return [
        Tool("capacidades_web", "Habilita ferramentas web do perfil durante o turno; use antes de navegar, ler, analisar ou exportar.",
             object_schema({"grupo": choices("pesquisa", "leitura", "navegador", "documentos", "visao", "relatorio")}, ("grupo",)),
             selector.enable, "web_discovery", Risk.READ, Policy.ALLOW),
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
        Tool("navegador", "Controla abas e navegação pública. Para navigate use ID de fonte ou URL do usuário ou nome de site solicitado. inspect aceita term, kind e offset.",
             object_schema({"action": choices("navigate", "inspect", "new", "switch", "close_tab", "tabs", "back", "forward", "reload", "scroll", "start", "show", "hide", "stop", "find", "tables", "follow"),
                            "reference": STR, "tab": SHORT, "element": SHORT, "term": SHORT, "offset": NUM, "kind": choices("search", "results")}, ("action",)),
             web.browse, "browser", Risk.WEB, Policy.ALLOW),
        Tool("interagir_pagina", "Interage por ID da última inspeção. Links documentais reconhecidos permitem leitura pública; outros cliques e formulários exigem autorização.",
             object_schema({"action": choices("click", "fill", "select", "check", "uncheck", "wait"), "element": SHORT, "value": SHORT},
                           ("action", "element")),
             web.interact, "browser", Risk.TRANSFER, Policy.ASK, prepare=prepare_interaction, authorize=authorize_interaction),
        Tool("pesquisar_no_site", "Localiza, preenche ou pesquisa na aba atual. fill não envia; search sem term envia o rascunho público.",
             object_schema({"action": choices("locate", "fill", "search"), "term": SHORT, "strategy": choices("interaction", "url")}),
             web.site_search, "browser", Risk.WEB, Policy.ALLOW, prepare=web.prepare_site_search, authorize=web.authorize_site_search),
        Tool("baixar_arquivo", "Baixa documento público para o diretório dedicado após confirmação.",
             object_schema({"reference": STR, "element": SHORT}), download, "documents", Risk.WRITE, Policy.ASK, prepare=prepare_download,
             authorize=lambda perms, args: perms.check("baixar_arquivo", args, Policy.ASK, Risk.WRITE,
                 minimum=Policy.ALLOW if web.requested_download() and not web.temporary else Policy.ASK)),
        Tool("ler_pdf", "Lê até cinco páginas de PDF de uma fonte pública ou ID de arquivo baixado nesta sessão.",
             object_schema({"reference": STR, "first": NUM, "last": NUM, "term": SHORT}, ("reference",)),
             web.document, "documents", Risk.READ, Policy.ALLOW),
        Tool("analisar_pagina_visual", "Captura e descreve a página atual sem salvar a imagem. full é opção de página inteira.",
             object_schema({"full": BOOL, "element": SHORT, "action": choices("capture", "analyze"), "reference": STR, "page": NUM}), web.analyze, "vision", Risk.READ, Policy.ALLOW,
             authorize=lambda perms, args: perms.check("analisar_pagina_visual", args, Policy.ALLOW, Risk.READ,
                 extra=("browser.capture_screenshot",) if args.get("action", "analyze") == "analyze" and not args.get("reference") else ())),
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

    def browser_plan(self, text):
        web = self.web
        status = web.browser.status()
        sites = [site for site in web.sites.values() if any(mentions(text, alias) for alias in site["aliases"])]
        explicit = HTTP_URL.findall(text)
        reference = explicit[0].rstrip(".,;") if len(explicit) == 1 else sites[0]["url"] if not explicit and len(sites) == 1 else None
        visual = bool(re.search(r"screenshot|captur[ea]|descreva visualmente", text, re.I) and
                      re.search(r"página|aba|navegador|imagem", text, re.I))
        continuation = status["aba"] and bool(re.match(r"\s*(?:agora\s+)?(?:pesquise|busque|escreva|digite|clique|abra o primeiro|volte|avance|role|mostre os resultados|troque de aba|feche a aba|recarregue)\b", text, re.I))
        controlled = bool(visual or re.search(r"navegador (?:controlado|do assistente|aberto)|elementos da página|campo de pesquisa|barra de pesquisa", text, re.I)
                          or reference and (re.search(r"\b(?:abra|acesse|acessar)\b.*\b(?:pesquis|busqu|cliqu|naveg|tutorial)", text, re.I)
                                            or any(re.search(r"\b(?:n[ao]|em)\s+" + re.escape(alias) + r"(?!\w)", text, re.I)
                                                   for site in sites for alias in site["aliases"])
                                            and re.search(r"pesquis|busque", text, re.I))
                          or continuation and not re.search(r"na (?:internet|web)|fontes oficiais|minhas memórias", text, re.I))
        if not controlled:
            return None
        def step(action, label, **args):
            return ("navegador", {"action": action, **args}, label)
        def site_step(action, label, **args):
            return ("pesquisar_no_site", {"action": action, **args}, label)
        plan = []
        if re.search(r"\b(?:não|nunca|sem)\b", text, re.I):
            return plan
        if visual:
            action = "analyze" if re.search(r"analise|descreva|visualment|layout|cores|modelo visual", text, re.I) else "capture"
            return [("analisar_pagina_visual", {"action": action, "full": bool(re.search(r"completa|inteira", text, re.I))},
                     "análise visual" if action == "analyze" else "captura")]
        if reference and re.search(r"abra|acesse|acessar|faça|fazer uma pesquisa|pesquise|busque|navegue|tutorial", text, re.I):
            plan.append(step("navigate", "página carregada", reference=reference))
        if reference and urlsplit(reference).hostname == "www.python.org" and re.search(r"tutorial oficial", text, re.I):
            return [*plan, step("inspect", "localizar documentação", term="Docs"),
                    step("follow", "abrir documentação", element="@docs"),
                    step("inspect", "localizar tutorial", term="Tutorial"),
                    step("follow", "tutorial oficial verificado", element="@tutorial")]
        fill = re.search(r"\b(?:escreva|digite|preencha)\s+(?:(?:na|no) (?:barra|campo) de pesquisa\s+)?(?:o nome\s+)?(.+?)(?:\s+(?:nela|nele|na barra.*|no campo.*))?[.!?]?$", text, re.I)
        if fill:
            return [*plan, site_step("fill", "campo preenchido", term=fill[1].strip(' "\''))]
        search = re.search(r"\b(?:pesquise|busque|(?:faça|fazer) uma pesquisa)\b\s*(?:nele\s+|nela\s+)?(.*)$", text, re.I)
        if search:
            term = re.sub(r"^(?:por|sobre)\s+", "", search[1].strip(), flags=re.I)
            for site in sites:
                aliases = "|".join(re.escape(alias) for alias in site["aliases"])
                term = re.sub(r"^(?:n[ao]|em)\s+(?:" + aliases + r")\s+(?:(?:sobre|por)\s+)?", "", term, flags=re.I)
                term = re.sub(r"\s+(?:n[ao]|em)\s+(?:" + aliases + r")[.!?]*$", "", term, flags=re.I)
            term = re.split(r"\s+(?:utilizando|usando)\s+(?:os|as)\s+elementos", term, flags=re.I)[0].strip(' ."\'!?')
            if len(term) <= 180:
                use_url = bool(sites and len(sites) == 1 and "search" in sites[0] and
                               not re.search(r"elementos|preench|interag|campo|barra", text, re.I))
                return [*plan, site_step("search", "página de resultados verificada",
                                         strategy="url" if use_url else "interaction", **({"term": term} if term else {}))]
        if re.search(r"encontre|localize|procure", text, re.I) and re.search(r"campo|barra", text, re.I):
            return [*plan, site_step("locate", "campo localizado")]
        if re.search(r"abra o primeiro|primeiro resultado", text, re.I):
            return [*plan, step("inspect", "localizar resultados", kind="results"),
                    ("interagir_pagina", {"action": "click", "element": "@first"}, "abrir primeiro resultado")]
        tab = re.search(r"\b(?:aba|guia)\s+(\d+)\b", text, re.I)
        if tab and re.search(r"troque|alterne|selecione", text, re.I):
            return [*plan, step("switch", "aba selecionada", tab=tab[1])]
        if status["aba"] and re.search(r"feche (?:a|esta) aba", text, re.I):
            return [step("close_tab", "aba fechada", tab=tab[1] if tab else status["aba"])]
        if re.search(r"troque de aba|alterne de aba", text, re.I):
            alternatives = [item["id"] for item in web.browser.list_tabs() if not item["atual"]]
            if len(alternatives) == 1:
                return [step("switch", "aba selecionada", tab=alternatives[0])]
        for pattern, action in ((r"volte", "back"), (r"avance", "forward"), (r"role", "scroll"),
                                (r"mostre os resultados|página atual", "inspect"), (r"recarregue", "reload")):
            if re.search(pattern, text, re.I):
                showing = action == "inspect" and bool(re.search(r"mostre os resultados", text, re.I))
                return [*plan, step(action, "resultados exibidos" if showing else "página inspecionada",
                                    **({"kind": "results"} if showing else {}))]
        secondary = re.search(r"\b(?:clique|selecione|inspecione|localize|navegue|role|extraia|encontre|mostre|leia|feche|e)\b", text, re.I)
        return plan if plan and re.match(r"(?:abra|acesse)\b", text, re.I) and not secondary else []

    def begin(self, text, model):
        self.groups.clear()
        self.finished_research = False
        self.web.begin(text, model)
        self.is_public_task = self.web.public_scope
        plan = self.browser_plan(text) if self.web.enabled else None
        self.plan_elements = {}
        self.plan_retry = {}
        self.browser_evidence = set()
        self.browser_task = plan is not None
        self.web.operational.begin("navegador" if self.browser_task else "", plan[-1][2] if plan else "", plan or [])
        self.browser_requirement = ""
        if self.browser_task and not plan:
            for pattern, evidence in ((r"\b(?:pesquise|busque|fazer uma pesquisa)\b", "pesquisa_verificada"),
                                      (r"\b(?:escreva|preencha|digite)\b", "campo_preenchido"),
                                      (r"\b(?:clique|selecione)\b", "interacao_executada"),
                                      (r"\b(?:abra|acesse|acessar|navegue)\b", "pagina_carregada")):
                if re.search(pattern, text, re.I):
                    self.browser_requirement = evidence
                    break
        if self.browser_task:
            self.web.public_scope = True
        if (not self.browser_task and re.search(r"\b(?:ram|memória)\b", text, re.I)
                and re.search(r"disponível|livre", text, re.I)
                and re.search(r"computador|máquina|sistema", text, re.I)
                and not re.search(r"compare|pesquis|terminal|comando|baixe|e também", text, re.I)):
            self.web.operational.begin("sistema", "RAM disponível", [("obter_informacoes_sistema", {}, "RAM consultada")])
        self.document_task = bool(re.search(r"pdf|último arquivo|acabou de baixar|\bbaixe\b", text, re.I))
        if self.document_task:
            self.groups.add("documents")
            if re.search(r"este documento|desta página|link atual", text, re.I) and self.web.browser.status()["aba"]:
                self.groups.add("browser")
            direct = HTTP_URL.findall(text)
            if len(direct) == 1 and self.web.requested_download() and re.match(r"\s*(?:baixe|faça o download)\b", text, re.I):
                self.web.operational.pending.append(("baixar_arquivo", {"reference": direct[0].rstrip(".,;")}, "arquivo baixado e verificado"))
            if self.web.last_download and re.search(r"\b(?:leia|ler)\b", text, re.I) and re.search(r"último|acabou de baixar", text, re.I):
                self.web.operational.pending.append(("ler_pdf", {"reference": self.web.last_download}, "PDF lido"))
        if self.browser_task:
            self.groups.add("browser")
            if not plan and re.search(r"acesse|acessar|abra|entre n[oa]", text, re.I):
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
        target = args.get("element")
        if target in {"@docs", "@tutorial", "@first"}:
            selected = self.plan_elements.get(target)
            if not selected:
                return None
            args = {**args, "element": selected}
        return name, args

    def retry_stale(self, result, seen):
        operational = self.web.operational
        if result.get("ok") is not False or not operational.pending or not re.search(
                r"Elemento (?:obsoleto|mudou)", result.get("erro", "")):
            return False
        target = operational.pending[0][1].get("element")
        retry = self.plan_retry.pop(target, None)
        page = self.web.browser.current
        if retry is None or page is None or page.url != retry[0]:
            return False
        _, step = retry
        seen.discard((step[0], json.dumps(step[1], sort_keys=True, ensure_ascii=False)))
        operational.pending.insert(0, step)
        operational.errors.clear()
        return True

    def advance(self, result):
        operational = self.web.operational
        if not operational.pending or result.get("ok") is False:
            return
        name, args, label = operational.pending[0]
        if args.get("kind") == "results" and label == "localizar resultados":
            matches = result.get("elementos", [])
            if not matches:
                operational.errors[:] = ["A inspeção não encontrou resultados em uma região reconhecida."]
                return
            if "@first" not in self.plan_elements:
                self.plan_retry["@first"] = (result["url"], (name, args, label))
            self.plan_elements["@first"] = matches[0]["id"]
            self.first_result_origin = urlsplit(result.get("url", "")).path
        if label == "resultados exibidos" and not result.get("texto"):
            operational.errors[:] = ["A aba atual não exibe resultados reconhecidos."]
            return
        if args.get("term") in {"Docs", "Tutorial"} and args.get("action") == "inspect":
            tutorial = args["term"] == "Tutorial"
            matches = [item for item in result.get("elementos", []) if
                       urlsplit(item.get("href", "")).hostname == "docs.python.org" and
                       ("/tutorial" in urlsplit(item["href"]).path if tutorial else item.get("texto", "").casefold() == "docs")]
            if not matches:
                operational.errors[:] = ["O link esperado não foi localizado."]
                return
            target = "@tutorial" if tutorial else "@docs"
            if target not in self.plan_elements:
                self.plan_retry[target] = (result["url"], (name, args, label))
            self.plan_elements[target] = matches[0]["id"]
        if args.get("element") == "@first" and not result.get("etapa") == "pagina_carregada":
            if urlsplit(result.get("url", "")).path == self.first_result_origin:
                operational.errors[:] = ["O clique não confirmou a abertura do primeiro resultado."]
                return
        if args.get("element") == "@tutorial" and not (urlsplit(result.get("url", "")).hostname == "docs.python.org"
                and "/tutorial/" in urlsplit(result["url"]).path and "tutorial" in result.get("titulo", "").casefold()):
            operational.errors[:] = ["A URL e o título do tutorial oficial não foram confirmados."]
            return
        requirement = {"navigate": "pagina_carregada", "follow": "pagina_carregada", "locate": "campo_localizado",
                       "fill": "campo_preenchido", "search": "pesquisa_verificada"}.get(args.get("action"))
        if (requirement and result.get("etapa") != requirement or name == "baixar_arquivo"
                and not (result.get("arquivo") and result.get("sha256") and result.get("bytes"))
                or name == "ler_pdf" and not result.get("paginas") or name == "analisar_pagina_visual"
                and not result.get("analise" if args["action"] == "analyze" else "captura")):
            operational.errors[:] = ["A ferramenta não retornou a evidência esperada."]
            return
        operational.completed.append(label)
        operational.pending.pop(0)

    def planned_answer(self, result):
        operational = self.web.operational
        if operational.pending:
            if not operational.errors:
                operational.errors[:] = ["O limite de etapas foi atingido."]
            completed = ", ".join(operational.completed)
            prefix = f"Etapas verificadas: {completed}. " if completed else ""
            return prefix + "Etapa pendente: " + operational.pending[0][2] + ". " + operational.errors[-1]
        if operational.capability == "sistema":
            available = result.get("ram_bytes", {}).get("MemAvailable")
            return (f"Seu computador tem {available / (1024 ** 3):.2f} GiB de RAM disponível.".replace(".", ",", 1)
                    if available is not None else "A quantidade de RAM disponível não foi retornada pelo sistema.")
        if result.get("arquivo") and result.get("sha256"):
            return f"Arquivo baixado e verificado. {result['arquivo']} ({result['bytes']} bytes). SHA-256 {result['sha256']}."
        if result.get("analise"):
            return f"Análise da captura pelo modelo {result['modelo']}:\n\n{result['analise']}"
        if result.get("paginas"):
            pages = "\n\n".join(item["texto"][:1000] for item in result["paginas"] if item.get("texto"))
            return self.web.sources.verify(pages or "O PDF foi aberto, mas as páginas consultadas não renderam texto.")
        label = operational.completed[-1].capitalize()
        detail = result.get("titulo") or result.get("controle") or result.get("captura")
        answer = f"{label}. " + (detail + ". " if detail else "") + result.get("url", "")
        if result.get("texto") and operational.pending == [] and label in {"Página de resultados verificada", "Página inspecionada", "Resultados exibidos"}:
            answer += "\n\n" + result["texto"]
        return answer.strip()

    def verify_browser_answer(self, content):
        if self.browser_requirement and self.browser_requirement not in self.browser_evidence:
            detail = self.web.operational.errors[-1] if self.web.operational.errors else "A etapa solicitada ficou pendente."
            return "O navegador não confirmou a conclusão da operação. " + detail
        return content

    def enabled_tools(self):
        if not self.web.enabled:
            return self.local
        local = self.local
        if self.browser_task:
            local = frozenset()
        if not self.browser_task and self.is_public_task and not re.search(r"\b(ram|sistema|dolphin|aplicativo|terminal|comando|abra)\b", self.web.text, re.I):
            local = self.local & {"obter_informacoes_sistema"}
        return local | {tool.name for tool in self.registry.list(self.extra)
                             if (tool.category == "web_discovery" or tool.category in self.groups)
                             and not (self.browser_task and tool.category == "web_search" and self.web.operational.pending)
                             and not (self.is_public_task and tool.name == "pesquisar_web" and "web_read" not in self.groups
                                      and len(self.web.text.split()) > 7 and not re.search(r"notícias|imagens|vídeos|resultados", self.web.text, re.I))}

    def after(self, name, result):
        if self.browser_task and result.get("etapa"):
            self.browser_evidence.add(result["etapa"])
            if name == "interagir_pagina" and result["etapa"] == "pagina_carregada":
                self.browser_evidence.add("interacao_executada")
        if self.browser_task or self.document_task or self.web.operational.pending:
            self.web.operational.record(name, result)
        if name == "pesquisar_aprofundado" and result.get("suficiente") and self.web.public_scope and not self.browser_task:
            self.finished_research = not re.search(r"\b(abra|baixe|baixar|download|salve|exporte|navegue|ram|sistema|terminal|comando|aplicativo|dolphin)\b", self.web.text, re.I)
        if name in {"pesquisar_web", "pesquisar_aprofundado"} and (result.get("resultados") or result.get("fontes_extraidas")):
            self.groups.add("web_read")

    def enable(self, grupo):
        category = GROUPS[grupo]
        if not any(tool.category == category for tool in self.registry.list(self.extra)):
            return {"ok": False, "erro": "Capacidade indisponível no perfil."}
        # Mantém a seleção compacta. Grupos continuam disponíveis por nova descoberta.
        self.groups = {category} | ({"browser"} if self.browser_task else set())
        return {"ok": True, "grupo": grupo}
