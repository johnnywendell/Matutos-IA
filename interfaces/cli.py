import json
import shlex

from core.agent import Agent
from core.exceptions import AssistenteError, ProviderError
from core.inference import Model
from core.interaction import Decision, InteractionRequest
from core.permissions import OPERATIONS
from core.version import version

HELP = "/help  /models  /model MODELO  /providers  /agents  /config  /tools  /status  /permissions  /verbose on|off  /clear  /exit"


def safe_text(value: str) -> str:
    return "".join(c if c.isprintable() or c in "\n\t" else ascii(c)[1:-1] for c in value)


def confirm(name: str, args: dict) -> bool:
    if name == "executar_comando":
        print("Comando", json.dumps(shlex.join(args["argv"]), ensure_ascii=True))
        print("Diretório", json.dumps(args["cwd"], ensure_ascii=True))
    else:
        print("Autorização para", name, json.dumps(args, ensure_ascii=True))
    try:
        return input("Autorizar esta execução? [s/N] ").strip().casefold() == "s"
    except EOFError:
        return False


def notify(name: str, result: dict | None) -> None:
    if result is None:
        labels = {"pesquisar_web": "[Pesquisa] Consultando termos públicos…",
                  "pesquisar_aprofundado": "[Pesquisa] Buscando e lendo fontes…",
                  "navegador": "[Navegador] Solicitando operação…",
                  "pesquisar_no_site": "[Interação] Verificando o controle ou o destino de pesquisa…",
                  "ler_pagina": "[Leitura] Selecionando o trecho da fonte…",
                  "ler_pdf": "[Leitura] Processando o PDF…",
                  "analisar_pagina_visual": "[Visão] Processando a captura…"}
        print(labels.get(name, f"  → {safe_text(name[:80])}"), flush=True)
        return
    if result.get("ok") is False:
        print("  " + safe_text(str(result.get("erro") or "Operação sem sucesso.")[:180]))
        return
    for key, label in (("resultados", "resultados encontrados"), ("fontes_extraidas", "fontes extraídas")):
        if key in result:
            print(f"  {len(result[key])} {label}.")
            return
    if "erro" in result:
        print("  " + safe_text(str(result["erro"])[:180]))
    elif result.get("etapa"):
        print("  " + result["etapa"].replace("_", " ").capitalize() + ".")
    elif name in {"ler_pagina", "ler_pdf"}:
        print("  Leitura concluída.")
    elif name not in {"capacidades_web", "pesquisar_web", "pesquisar_aprofundado"}:
        result_text = json.dumps(result, ensure_ascii=True)
        print(f"  ← {result_text[:240]}{'…' if len(result_text) > 240 else ''}")


class CLI:
    def __init__(self, agent: Agent, models: dict[str, Model], default: str):
        self.agent = agent
        self.models = models
        self.alias = default
        self.verbose = False
        self.presenter = notify
        self.confirmer = confirm

    def change_model(self, alias: str) -> None:
        if hasattr(self.models, "select"):
            self.models.select(alias)
        elif alias not in self.models:
            raise AssistenteError("Modelo desconhecido. Consulte /models.")
        self.alias = alias

    def run(self) -> None:
        print(f"Harness IA {version()} ·", self.models[self.alias].identity if self.alias else "sem modelo · /models refresh", "· /help")
        while True:
            try:
                message = input("\nVocê › ").strip()
                if message == "/exit":
                    return
                if message.startswith("/"):
                    self.command(message)
                elif message:
                    print("Assistente ›", safe_text(self.response(message)))
            except EOFError:
                return
            except KeyboardInterrupt:
                print("\nInterrompido. Digite /exit para sair.")
            except AssistenteError as exc:
                print("Erro ›", safe_text(str(exc)))
            except OSError:
                print("Erro › Falha de acesso a um recurso local.")

    def model(self):
        return self.models[self.alias]

    def response(self, message: str, *, request=None, observe=None) -> str:
        def detail(data, limit=4000):
            display = safe_text(json.dumps(data, ensure_ascii=False))
            print(display if len(display) <= limit else
                  f"{data.get('tool_id', 'projeção')}: detalhe omitido por tamanho ({len(display)} caracteres).")

        def progress(event):
            if observe:
                observe(event)
            name = event.data.get("tool_id")
            if event.kind == "tool_requested":
                self.presenter(name, None)
            if self.verbose and event.kind in {"tool_requested", "tool_started", "tool_finished", "permission_resolved"}:
                detail({"evento": event.kind, **event.data})
            elif event.kind == "tool_finished":
                self.presenter(name, event.data["result"])
            if self.verbose and event.kind == "inference_started":
                for item in event.data["projections"]:
                    detail({"projecao_modelo": item})

        def approve(prompt):
            return Decision.APPROVE if self.confirmer(prompt.tool_id, prompt.arguments) else Decision.REFUSE

        request = request or InteractionRequest(message, session_id=self.agent.sessions.active if self.agent.sessions else None,
                                     source="cli", agent_id=self.agent.identity)
        response = self.agent.interact(request, self.model(), events=progress, confirm=approve)
        if response.state == "cancelled":
            if response.cancellation == "external_effect_unknown":
                print("A operação interrompida pode ter produzido efeitos.")
            raise KeyboardInterrupt()
        if response.error:
            error = ProviderError if response.error["code"].startswith("Provider") else AssistenteError
            raise error(response.error["message"])
        return response.text

    def command(self, line: str) -> None:
        command, _, argument = line.partition(" ")
        if command == "/help":
            print(HELP)
        elif command == "/permissions":
            self.permissions_command(argument.strip())
        elif command == "/verbose":
            if argument.strip() not in {"on", "off"}:
                raise AssistenteError("Use /verbose on ou /verbose off.")
            self.verbose = argument.strip() == "on"
        elif command == "/models":
            for alias, model in self.models.items():
                print(alias, model.name, "(ativo)" if alias == self.alias else "")
            if not hasattr(self.models, "refresh"):
                print("Instalados", safe_text(", ".join(self.agent.client.list_models())))
        elif command == "/model":
            self.change_model(argument.strip())
            print("Modelo ativo", self.models[self.alias].identity)
        elif command == "/tools":
            for tool in self.agent.registry.list(self.agent.allowed):
                print(tool.name, "·", tool.risk, "·", tool.description)
        elif command == "/status":
            if self.alias is None:
                print("Sem modelo selecionado · /models refresh")
                return
            print("Modelo", self.models[self.alias].name, "· Turnos", len(self.agent.context.turns))
            if hasattr(self.models, "providers"):
                print("Provedor", self.models[self.alias].provider)
            else:
                print(safe_text(self.agent.client.version()))
        elif command == "/clear":
            self.agent.context.clear()
            print("Contexto limpo.")
        else:
            print("Comando desconhecido. Consulte /help.")

    def permissions_command(self, query):
        permissions = self.agent.permissions
        if query == "path":
            print(permissions.path or "Políticas internas.")
        elif query == "reload":
            if not permissions.path:
                raise AssistenteError("Arquivo de permissões indisponível.")
            permissions.reload()
            print("Permissões recarregadas.")
        elif query.startswith("set ") and hasattr(self, "configuration"):
            from core.config_management import publish, read_documents, set_policies
            from .setup import yes

            _, _, assignment = query.partition(" ")
            op, _, value = assignment.partition(" ")
            if not value:
                raise AssistenteError("Use /permissions set OPERAÇÃO allow|ask|deny|inherit.")
            original, docs = read_documents(self.configuration.paths, ("permissions",))
            set_policies(docs["permissions"], {op: None if value == "inherit" else value})
            if yes("Gravar regra persistente de autorização?"):
                _, backup = publish(self.configuration.paths, original, docs)
                permissions.reload()
                print("Backup", backup)
                print(json.dumps(permissions.describe(op), ensure_ascii=False, indent=2))
        elif query.startswith("show "):
            op = query.removeprefix("show ").strip()
            if op not in OPERATIONS:
                raise AssistenteError("Operação desconhecida.")
            print(json.dumps(permissions.describe(op), ensure_ascii=False, indent=2))
        else:
            entries = [permissions.describe(op) for op in sorted(OPERATIONS) if not query or op.startswith(query + ".")]
            if not entries:
                raise AssistenteError("Categoria desconhecida.")
            for entry in entries:
                print(entry["operacao"], entry["efetiva"], f"(mínimo {entry['restricao']})")
