import json
from collections import Counter
from collections.abc import Callable
from enum import StrEnum

from .exceptions import AssistenteError, ToolError


class Policy(StrEnum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


class Risk(StrEnum):
    SYSTEM = "informações públicas do sistema"
    APP = "abertura de aplicativos"
    WEB = "abertura de páginas web"
    READ = "leitura de arquivos"
    WRITE = "alteração de arquivos"
    COMMAND = "execução de comandos"
    TRANSFER = "transferência de dados"
    DESTRUCTIVE = "operações destrutivas"


TOOLS = {
    "obter_informacoes_sistema": "system.read_information", "abrir_aplicativo": "desktop.open_application",
    "abrir_pasta": "desktop.open_folder", "abrir_site": "desktop.open_website", "executar_comando": "terminal.execute",
    "consultar_memorias": "memory.read", "salvar_memoria": "memory.create", "atualizar_memoria": "memory.update",
    "excluir_memoria": "memory.delete", "pesquisar_historico": "history.search", "capacidades_web": "internet.discover",
    "pesquisar_web": "internet.search_public", "pesquisar_aprofundado": "internet.deep_research",
    "ler_pagina": "internet.read_public_page", "consultar_fontes": "internet.read_sources",
    "navegador": "browser.navigate_public", "interagir_pagina": "browser.interact",
    "baixar_arquivo": "documents.download_requested", "ler_pdf": "documents.read_public_pdf",
    "analisar_pagina_visual": "browser.analyze_image", "exportar_relatorio_pesquisa": "reports.export",
}
SEARCH = {"web": "internet.search_public", "news": "internet.search_news",
          "images": "internet.search_images", "videos": "internet.search_videos"}
EXTRA = {"internet.review_query", "browser.inspect_page", "browser.click_navigation", "browser.capture_screenshot",
         "browser.fill_form", "browser.submit_form", "browser.fill_search", "browser.submit_search", "browser.delete_profile", "history.delete_session",
         "memory.archive", "system.retry_unknown", *SEARCH.values()}
ASK = {"desktop.open_website", "history.search", "documents.download_requested", "reports.export",
       "browser.fill_form", "browser.submit_form", "browser.interact", "browser.delete_profile", "history.delete_session",
       "memory.create", "memory.update", "memory.delete", "memory.archive", "terminal.execute", "system.retry_unknown",
       "internet.review_query"}
LOCKED = ASK - {"desktop.open_website", "history.search", "documents.download_requested"}
ORDER = {Policy.ALLOW: 0, Policy.ASK: 1, Policy.DENY: 2}
OPERATIONS = set(TOOLS.values()) | EXTRA


def operation(name, args):
    if name == "pesquisar_web":
        return SEARCH.get(args.get("mode", "web"), SEARCH["web"])
    if name == "navegador":
        action = args.get("action")
        if action in {"inspect", "find", "tables", "tabs"}:
            return "browser.inspect_page"
        if action == "follow":
            return "browser.click_navigation"
    if name == "interagir_pagina":
        if args.get("action") == "fill":
            return "browser.fill_form"
        if args.get("action") == "click" and args.get("metodo_formulario"):
            return "browser.submit_form"
    if name == "analisar_pagina_visual" and args.get("action") == "capture":
        return "browser.capture_screenshot"
    return TOOLS.get(name, name)


def load_policies(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
        categories = {key.split(".")[0] for key in OPERATIONS}
        if not isinstance(data, dict):
            raise ValueError("esperado um objeto de categorias")
        result = {}
        for category, settings in data.items():
            if category not in categories or not isinstance(settings, dict):
                raise ValueError(f"categoria inválida: {category}")
            for key, value in settings.items():
                full = f"{category}.{key}"
                if key != "*" and full not in OPERATIONS:
                    raise ValueError(f"operação desconhecida: {full}")
                result[full] = Policy(value)
        return result
    except (OSError, ValueError, TypeError) as exc:
        raise AssistenteError(f"Configuração de permissões inválida em {path.name}: {exc}.") from exc


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"chave duplicada: {key}")
        result[key] = value
    return result


class Permissions:
    def __init__(self, overrides: dict[str, str], confirm: Callable[[str, dict], bool], path=None):
        self._overrides = {name: Policy(value) for name, value in overrides.items()}
        self._confirm = confirm
        self.path = path
        self.configured = load_policies(path) if path else {}
        self.counts = Counter()

    def reload(self):
        self.configured = load_policies(self.path)

    def describe(self, op, *, name=None, default=None, risk=None, minimum=Policy.ALLOW):
        baseline = default if default is not None else Policy.ASK if op in ASK else Policy.ALLOW
        configured = self.configured.get(op, self.configured.get(op.partition(".")[0] + ".*"))
        source = next((key for key in TOOLS if TOOLS[key] == op), op)
        if op in SEARCH.values():
            source = "pesquisar_web"
        elif op in {"browser.inspect_page", "browser.click_navigation"}:
            source = "navegador"
        elif op in {"browser.fill_form", "browser.submit_form"}:
            source = "interagir_pagina"
        elif op == "browser.capture_screenshot":
            source = "analisar_pagina_visual"
        profile = max(self._overrides.get(name or source, Policy.ALLOW), self._overrides.get(source, Policy.ALLOW), key=ORDER.get)
        if baseline == Policy.DENY or risk == Risk.DESTRUCTIVE:
            minimum = Policy.DENY
        elif risk in {Risk.COMMAND, Risk.TRANSFER} or op in LOCKED or (op not in OPERATIONS and baseline == Policy.ASK):
            minimum = max(minimum, Policy.ASK, key=ORDER.get)
        effective = max(configured or baseline, profile, minimum, key=ORDER.get)
        return {"operacao": op, "padrao": baseline, "configurada": configured, "perfil": profile,
                "restricao": minimum, "efetiva": effective}

    def check(self, name, args, default=None, risk=None, *, op=None, extra=(), minimum=Policy.ALLOW, confirm=None):
        op = op or operation(name, args)
        rules = [self.describe(op, name=name, default=default, risk=risk, minimum=minimum)["efetiva"]]
        rules.extend(self.describe(other, name="pesquisar_web" if other in SEARCH.values() else None)["efetiva"] for other in extra)
        effective = max(rules, key=ORDER.get)
        if effective == Policy.DENY:
            decision = "proibida"
        elif effective == Policy.ASK:
            self.counts["solicitacoes"] += 1
            decision = "confirmada" if (confirm or self._confirm)(name, args) is True else "recusada"
        else:
            decision = "automática"
        self.counts[decision] += 1
        return decision


def require_allowed(decision: str) -> None:
    if decision in {"proibida", "recusada"}:
        raise ToolError(f"Execução {decision} pela autorização.")
