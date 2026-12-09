import json
from uuid import uuid4

from core.exceptions import AssistenteError
from .database import Database, now


class SessionRepository:
    def __init__(self, database: Database, agent: str):
        self.database, self.agent = database, agent

    def create(self, model: str, title: str = "Nova sessão") -> dict:
        identifier, stamp = uuid4().hex, now()
        with self.database.connect(write=True) as db:
            db.execute("INSERT INTO sessions(id,agent,title,model,created,updated) VALUES (?,?,?,?,?,?)",
                       (identifier, self.agent, title, model, stamp, stamp))
        return self.get(identifier)

    def get(self, identifier: str) -> dict:
        with self.database.connect() as db:
            row = db.execute("SELECT * FROM sessions WHERE id=? AND agent=?", (identifier, self.agent)).fetchone()
        if row is None:
            raise AssistenteError("Sessão não encontrada neste agente.")
        return dict(row)

    def list(self) -> list[dict]:
        with self.database.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM sessions WHERE agent=? ORDER BY updated DESC", (self.agent,))]

    def update(self, identifier: str, *, title=None, model=None, settings=None, state=None) -> None:
        self.get(identifier)
        with self.database.connect(write=True) as db:
            db.execute("""UPDATE sessions SET title=coalesce(?,title), model=coalesce(?,model),
                          settings=coalesce(?,settings), state=coalesce(?,state), updated=? WHERE id=? AND agent=?""",
                       (title, model, json.dumps(settings) if settings is not None else None, state, now(), identifier, self.agent))

    def delete(self, identifier: str) -> None:
        self.get(identifier)
        with self.database.connect(write=True) as db:
            db.execute("DELETE FROM sessions WHERE id=? AND agent=?", (identifier, self.agent))

    def clear_context(self, identifier: str) -> None:
        self.get(identifier)
        with self.database.connect(write=True) as db:
            db.execute("""UPDATE sessions SET context_after=max(context_after,
                          coalesce((SELECT max(id) FROM turns WHERE session_id=?),0)),updated=?
                          WHERE id=? AND agent=?""", (identifier, now(), identifier, self.agent))
