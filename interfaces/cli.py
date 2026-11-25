import json
import shlex

from core.agent import Agent
from core.exceptions import AssistenteError
from core.ollama_client import Model

HELP = "/help  /models  /model 9b  /model 14b  /tools  /status  /clear  /exit"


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
        print(f"  → {safe_text(name[:80])}")
        return
    result_text = json.dumps(result, ensure_ascii=True)
    print(f"  ← {result_text[:280]}{'…' if len(result_text) > 280 else ''}")


class CLI:
    def __init__(self, agent: Agent, models: dict[str, Model], default: str):
        self.agent = agent
        self.models = models
        self.alias = default

    def change_model(self, alias: str) -> None:
        if alias not in self.models:
            raise AssistenteError("Modelo desconhecido. Consulte /models.")
        if alias != self.alias:
            self.agent.client.unload(self.models[self.alias])
            self.alias = alias

    def run(self) -> None:
        print("Assistente IA 0.1 ·", self.models[self.alias].name, "· /help")
        while True:
            try:
                message = input("\nVocê › ").strip()
                if message == "/exit":
                    return
                if message.startswith("/"):
                    self.command(message)
                elif message:
                    print("Assistente ›", safe_text(self.agent.respond(message, self.models[self.alias])))
            except EOFError:
                return
            except KeyboardInterrupt:
                print("\nInterrompido. Digite /exit para sair.")
            except AssistenteError as exc:
                print("Erro ›", safe_text(str(exc)))

    def command(self, line: str) -> None:
        command, _, argument = line.partition(" ")
        if command == "/help":
            print(HELP)
        elif command == "/models":
            for alias, model in self.models.items():
                print(alias, model.name, "(ativo)" if alias == self.alias else "")
            print("Instalados", safe_text(", ".join(self.agent.client.list_models())))
        elif command == "/model":
            self.change_model(argument.strip())
            print("Modelo ativo", self.models[self.alias].name)
        elif command == "/tools":
            for tool in self.agent.registry.list(self.agent.allowed):
                print(tool.name, "·", tool.risk, "·", tool.description)
        elif command == "/status":
            print("Modelo", self.models[self.alias].name, "· Turnos", len(self.agent.context.turns))
            print("Ollama", safe_text(self.agent.client.version()))
        elif command == "/clear":
            self.agent.context.clear()
            print("Contexto limpo.")
        else:
            print("Comando desconhecido. Consulte /help.")
