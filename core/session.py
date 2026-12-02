from contextlib import contextmanager
from time import monotonic

from storage.message_repository import MessageRepository
from storage.metrics_repository import MetricsRepository
from storage.session_repository import SessionRepository
from storage.summary_repository import SummaryRepository

from .exceptions import AssistenteError
from .privacy import SECRET


class SessionManager:
    def __init__(self, database, agent, memory=None):
        self.database = database
        self.sessions = SessionRepository(database, agent)
        self.messages = MessageRepository(self.sessions)
        self.metrics = MetricsRepository(self.sessions)
        self.summaries = SummaryRepository(self.sessions)
        self.memory = memory
        self.active: str | None = None
        self.untitled = None

    def new(self, model):
        session = self.sessions.create(model)
        self.active = self.untitled = session["id"]
        return session

    def resume(self, identifier):
        with self.database.session_lock():
            session = self.sessions.get(identifier)
            if session["state"] != "active":
                raise AssistenteError("A sessão está arquivada. Use /unarchive ID para reativá-la.")
            unknown = self.messages.recover(identifier)
            self.active = identifier
        return session, unknown

    def modify(self, identifier, *, delete=False, **changes):
        with self.database.session_lock():
            if delete:
                self.sessions.delete(identifier)
            else:
                self.sessions.update(identifier, **changes)
                if changes.get("title") is not None and self.untitled == identifier:
                    self.untitled = None

    def clear(self):
        with self.database.session_lock():
            self.sessions.clear_context(self.active)

    @contextmanager
    def turn(self, model, user):
        identifier = self.active
        if identifier is None:
            raise AssistenteError("Crie ou retome uma sessão.")
        with self.database.session_lock():
            unknown = self.messages.recover(identifier)
            if self.untitled == identifier:
                current = self.sessions.get(identifier)
                title = " ".join(user["content"].split())
                if current["title"] == "Nova sessão" and title and not SECRET.search(title):
                    self.sessions.update(identifier, title=title[:59].rstrip() + "…" if len(title) > 60 else title)
                self.untitled = None
            turn, source = self.messages.begin(identifier, model, user)
            journal = TurnJournal(self, identifier, turn, model, unknown)
            if self.memory:
                self.memory.source = (identifier, source)
            try:
                yield journal
                if not journal.closed:
                    journal.close("interrupted", {"role": "assistant", "content": "Turno encerrado sem resposta final."})
            except BaseException as exc:
                journal.close("interrupted" if isinstance(exc, KeyboardInterrupt) else "failed",
                              {"role": "assistant", "content": "Turno encerrado antes da resposta final."})
                raise
            finally:
                if self.memory:
                    self.memory.source = (None, None)


class TurnJournal:
    def __init__(self, service, session, identifier, model, unknown):
        self.service, self.session, self.id, self.model = service, session, identifier, model
        self.unknown = unknown
        self.started = monotonic()
        self.closed = False

    def batch(self, position, message, placeholders):
        self.service.messages.batch(self.id, self.model, position, message, placeholders)

    def decision(self, position, decision):
        self.service.messages.running(self.id, position, decision)

    def result(self, position, result, duration):
        self.service.messages.result(self.id, position, result, duration)

    def close(self, state, message):
        if not self.closed:
            self.service.messages.finish(self.id, self.model, state, monotonic() - self.started, message)
            self.closed = True

    def request(self, client, model, messages, tools, kind="chat"):
        identifier = self.service.metrics.begin(self.id, model.identity, kind)
        start = monotonic()
        try:
            response = client.chat(model, messages, tools)
        except BaseException as exc:
            self.service.metrics.finish(identifier, "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed",
                                        monotonic() - start, {}, None)
            raise
        self.service.metrics.finish(identifier, "completed", monotonic() - start, response.metrics,
                                    len(response.message.get("tool_calls", ())))
        return response
