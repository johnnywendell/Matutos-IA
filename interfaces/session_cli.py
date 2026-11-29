import json
from dataclasses import replace

from core.exceptions import AssistenteError
from core.privacy import SECRET

from .cli import CLI, HELP, confirm, safe_text

SESSION_HELP = (
    "/new  /sessions  /resume ID  /rename TÍTULO  /archive ID  /unarchive ID  /delete ID\n"
    "/history  /search TERMO  /session  /backup\n"
    "/memories  /memory search TERMO  /memory show ID  /memory archive ID  /memory delete ID  /memory stats\n"
    "/model defaults  /think on|off  /temperature VALOR  /context [stats]  /metrics  /stats"
)


def display(data):
    print(safe_text(json.dumps(data, ensure_ascii=False, indent=2)))


class SessionCLI(CLI):
    def __init__(self, agent, models, default, manager=None, memory=None):
        super().__init__(agent, models, default)
        self.default = default
        self.manager = manager
        self.memory = memory
        self.overrides = {}

    def model(self):
        return replace(self.models[self.alias], **self.overrides)

    def response(self, message):
        if self.manager and SECRET.search(message):
            raise AssistenteError("Remova o possível segredo antes de enviar para uma sessão persistente. Use --temporary se necessário.")
        return self.agent.respond(message, self.model())

    def start(self, alias=None, resume=None):
        if alias is not None and alias not in self.models:
            raise AssistenteError("Modelo desconhecido. Consulte /models.")
        if resume:
            self.resume(resume)
            if alias:
                self.change_model(alias)
        else:
            self.alias = alias or self.default
            if self.manager:
                self.manager.new(self.models[self.alias].name)

    def resume(self, identifier):
        target = self.manager.sessions.get(identifier)
        alias = next((key for key, model in self.models.items() if model.name == target["model"]), None)
        if alias is None:
            raise AssistenteError("O modelo da sessão não está configurado.")
        options = json.loads(target["settings"])
        replace(self.models[alias], **options)
        if self.manager.active and alias != self.alias:
            self.agent.client.unload(self.models[self.alias])
        session, unknown = self.manager.resume(identifier)
        self.alias, self.overrides = alias, options
        self.agent.context.clear()
        print("Sessão retomada", session["id"])
        interrupted = self.manager.messages.interruptions(identifier)
        if interrupted:
            print(f"{interrupted} turno(s) interrompido(s) no histórico. Consulte /history.")
        if unknown:
            print(f"{len(unknown)} chamada(s) com resultado desconhecido. Novas execuções exigirão confirmação adicional.")
            display(unknown[:10])

    def change_model(self, alias):
        previous = self.alias
        super().change_model(alias)
        if self.manager and alias != previous:
            try:
                self.manager.modify(self.manager.active, model=self.models[alias].name)
            except AssistenteError:
                self.alias = previous
                raise

    def set_override(self, key, value):
        changes = {**self.overrides, key: value}
        replace(self.models[self.alias], **changes)
        if self.manager:
            self.manager.modify(self.manager.active, settings=changes)
        self.overrides = changes
        display(changes)

    def command(self, line):
        command, _, value = line.partition(" ")
        value = value.strip()
        if command == "/help":
            print(HELP)
            print(SESSION_HELP)
        elif command == "/model" and value == "defaults":
            if self.manager:
                self.manager.modify(self.manager.active, settings={})
            self.overrides = {}
            print("Configuração global aplicada à sessão.")
        elif command == "/think":
            if value not in {"on", "off"}:
                raise AssistenteError("Use /think on ou /think off.")
            self.set_override("think", value == "on")
        elif command == "/temperature":
            try:
                temperature = float(value)
                if not 0 <= temperature <= 2:
                    raise ValueError
            except ValueError as exc:
                raise AssistenteError("Informe uma temperatura entre 0 e 2.") from exc
            self.set_override("temperature", temperature)
        elif command == "/context":
            display({"modelo": self.model().name, "janela": self.model().num_ctx, "reserva": self.model().num_predict, "teto_modelo_bytes": self.model().context_budget,
                     "sumarizacao": self.agent.context.summary_status, **self.agent.context.last, "tarefa": self.agent.context.task})
        elif command == "/clear":
            if self.manager:
                self.manager.clear()
            super().command(line)
        elif command == "/memories" or command == "/memory":
            self.memory_command(command, value)
        elif command in {"/new", "/sessions", "/resume", "/rename", "/archive", "/unarchive", "/delete",
                         "/history", "/search", "/session", "/backup", "/metrics", "/stats"}:
            self.session_command(command, value)
        else:
            super().command(line)

    def session_command(self, command, value):
        manager = self.manager
        if manager is None:
            if command == "/new":
                self.agent.context.clear()
                self.overrides = {}
                print("Nova sessão temporária.")
                return
            raise AssistenteError("Este comando exige uma sessão persistente.")
        active = manager.active
        if command == "/new":
            session = manager.new(self.models[self.alias].name)
            self.overrides = {}
            self.agent.context.clear()
            print("Nova sessão", session["id"])
        elif command == "/sessions":
            display(manager.sessions.list())
        elif command == "/resume":
            self.resume(value)
        elif command == "/rename":
            if not 0 < len(value) <= 100 or SECRET.search(value):
                raise AssistenteError("Informe um título válido de até 100 caracteres.")
            manager.modify(active, title=value)
        elif command in {"/archive", "/unarchive", "/delete"}:
            session = manager.sessions.get(value)
            if command == "/delete":
                if self.agent.permissions.check("excluir_sessao", {"id": value, "titulo": session["title"]},
                                                op="history.delete_session", confirm=confirm) != "confirmada":
                    return
                manager.modify(value, delete=True)
            else:
                manager.modify(value, state="archived" if command == "/archive" else "active")
            if value == active and command != "/unarchive":
                self.session_command("/new", "")
        elif command == "/history":
            for turn, messages in manager.messages.history(active):
                print("Turno", turn)
                for message in messages:
                    display(message)
        elif command == "/search":
            if not value:
                raise AssistenteError("Informe um termo de pesquisa.")
            display(manager.messages.search(value, 20))
        elif command == "/session":
            display(manager.sessions.get(active))
        elif command == "/backup":
            print("Backup", manager.database.backup())
        elif command == "/metrics":
            display({"requisicoes": manager.metrics.requests(active), "sessao": manager.metrics.stats(active)})
        elif command == "/stats":
            display(manager.metrics.stats())

    def memory_command(self, command, value):
        if self.memory is None:
            raise AssistenteError("Memórias indisponíveis nesta sessão.")
        sub, _, argument = value.partition(" ")
        argument = argument.strip()
        if command == "/memories":
            display(self.memory.search())
        elif sub == "search" and argument:
            display(self.memory.search(argument))
        elif sub == "show" and argument:
            display(self.memory.repo.find(argument))
        elif sub == "stats":
            display(self.memory.repo.stats())
        elif sub in {"archive", "delete"} and argument:
            if not self.memory.writable:
                raise AssistenteError("Alterações de memória indisponíveis em sessão temporária.")
            row = self.memory.repo.find(argument)
            if self.agent.permissions.check(f"memoria_{sub}", {"id": row["id"], "conteudo": row["content"]},
                                            op="memory.archive" if sub == "archive" else "memory.delete", confirm=confirm) == "confirmada":
                display(self.memory.remove(argument, archive=sub == "archive", expected=row["content"]))
        else:
            raise AssistenteError("Use /help para consultar os comandos de memória.")
