import json

from core.exceptions import AssistenteError
from core.conversation import Conversation

from .cli import CLI, HELP, confirm, safe_text

SESSION_HELP = (
    "/new  /sessions  /resume ID  /rename TÍTULO  /archive ID  /unarchive ID  /delete ID\n"
    "/history [TURNO]  /search TERMO  /session  /backup\n"
    "/memories  /memory search TERMO  /memory show ID  /memory archive ID  /memory delete ID  /memory stats\n"
    "/model defaults  /think on|off  /temperature VALOR  /context [stats]  /metrics  /stats"
)


def display(data):
    print(safe_text(json.dumps(data, ensure_ascii=False, indent=2)))


class SessionCLI(Conversation, CLI):
    def __init__(self, agent, models, default, manager=None, memory=None):
        CLI.__init__(self, agent, models, default)
        Conversation.__init__(self, agent, models, default, manager)
        self.memory = memory

    def resume(self, identifier):
        session, unknown = super().resume(identifier)
        print("Sessão retomada", session["id"])
        interrupted = self.manager.messages.interruptions(identifier)
        if interrupted:
            print(f"{interrupted} turno(s) interrompido(s) no histórico. Consulte /history.")
        if unknown:
            print(f"{len(unknown)} chamada(s) com resultado desconhecido. Novas execuções exigirão confirmação adicional.")
            display(unknown[:10])

    def set_override(self, key, value):
        display(super().set_override(key, value))

    def command(self, line):
        command, _, value = line.partition(" ")
        value = value.strip()
        if command == "/help":
            print(HELP)
            print(SESSION_HELP)
        elif command == "/model" and value == "defaults":
            if self.manager and self.manager.active:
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
            model = self.model()
            display({"modelo": model.identity, "janela_configurada": model.context_size, "reserva_configurada": model.max_output_tokens,
                     "teto_modelo_bytes": model.context_budget,
                     "sumarizacao": self.agent.context.summary_status, **self.agent.context.last, "tarefa": self.agent.context.task})
        elif command == "/clear":
            if self.manager and self.manager.active:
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
                self.new()
                print("Nova sessão temporária.")
                return
            raise AssistenteError("Este comando exige uma sessão persistente.")
        active = manager.active
        if active is None and command in {"/history", "/session", "/metrics", "/rename"}:
            raise AssistenteError("Crie ou retome uma sessão primeiro.")
        if command == "/new":
            session = self.new()
            print("Nova sessão", session["id"])
        elif command == "/sessions":
            display(manager.sessions.list())
        elif command == "/resume":
            self.resume(value)
        elif command == "/rename":
            self.rename(value)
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
            if value and not (value.isascii() and value.isdecimal() and len(value) < 19):
                raise AssistenteError("Use /history ou /history ID_DO_TURNO.")
            history = manager.messages.history(active)
            for turn, messages in history:
                if value and turn != int(value):
                    continue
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
