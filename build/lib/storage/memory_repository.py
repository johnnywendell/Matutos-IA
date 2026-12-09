from uuid import uuid4

from core.exceptions import ToolError
from .database import Database, now


class MemoryRepository:
    def __init__(self, database: Database, agent: str):
        self.database, self.agent = database, agent

    def save(self, category, key, content, importance, source) -> dict:
        stamp = now()
        with self.database.connect(write=True) as db:
            rows = db.execute("""SELECT id,content,key FROM memories WHERE agent=? AND category=?
                                 AND state='active'""", (self.agent, category))
            normalized = lambda text: " ".join((text or "").casefold().split())
            existing = next((row["id"] for row in rows if normalized(row["key"]) == normalized(key)
                             and normalized(row["content"]) == normalized(content)), None)
            if existing:
                identifier = existing
            else:
                identifier = uuid4().hex
                db.execute("""INSERT INTO memories(id,agent,category,key,content,importance,created,updated)
                              VALUES (?,?,?,?,?,?,?,?)""", (identifier, self.agent, category, key, content, importance, stamp, stamp))
            self.record_source(db, identifier, source, stamp)
        return {"ok": True, "id": identifier, "duplicada": existing is not None}

    def record_source(self, db, identifier, source, stamp):
        session, message = source
        if session is not None:
            scoped = db.execute("""SELECT 1 FROM sessions s JOIN turns t ON t.session_id=s.id
                                  JOIN messages m ON m.turn_id=t.id WHERE s.id=? AND s.agent=? AND m.id=?""",
                               (session, self.agent, message)).fetchone()
            if scoped is None:
                raise ToolError("Origem de memória fora do escopo.")
        db.execute("""INSERT INTO memory_sources(memory_id,session_id,message_id,origin,created)
                       VALUES (?,?,?,?,?)""", (identifier, session, message, "conversa" if session else "manual", stamp))

    def find(self, identifier: str) -> dict:
        with self.database.connect() as db:
            row = db.execute("SELECT * FROM memories WHERE id=? AND agent=?", (identifier, self.agent)).fetchone()
            if row is None:
                raise ToolError("Memória não encontrada neste agente.")
            sources = db.execute("""SELECT session_id,message_id,origin,created FROM memory_sources
                                    WHERE memory_id=? ORDER BY created""", (identifier,))
            return {**dict(row), "sources": [dict(source) for source in sources]}

    def search(self, terms: list[str], category=None, limit=10) -> list[dict]:
        match = " + ".join("CASE WHEN instr(fold(coalesce(key,'') || ' ' || content),?)>0 THEN 1 ELSE 0 END" for _ in terms) or "0"
        # Cada ocorrência contribui uma vez. A SQL dinâmica contém somente cláusulas fixas.
        sql = f"""SELECT * FROM (SELECT *, ({match}) AS relevance FROM memories
                  WHERE agent=? AND state='active' AND (? IS NULL OR category=?))
                  WHERE (?=0 OR relevance>0) ORDER BY relevance DESC, importance DESC, updated DESC LIMIT ?"""
        with self.database.connect() as db:
            return [dict(row) for row in db.execute(sql, (*terms, self.agent, category, category, len(terms), limit))]

    def update(self, identifier, content, importance, source) -> dict:
        with self.database.connect(write=True) as db:
            stamp = now()
            cursor = db.execute("""UPDATE memories SET content=?,importance=coalesce(?,importance),updated=?
                                   WHERE id=? AND agent=? AND state='active'""",
                                (content, importance, stamp, identifier, self.agent))
            if cursor.rowcount != 1:
                raise ToolError("Memória ativa não encontrada neste agente.")
            self.record_source(db, identifier, source, stamp)
        return {"ok": True, "id": identifier}

    def remove(self, identifier, *, archive=False, expected=None) -> dict:
        with self.database.connect(write=True) as db:
            if archive:
                cursor = db.execute("UPDATE memories SET state='archived',updated=? WHERE id=? AND agent=? AND (? IS NULL OR content=?)",
                                    (now(), identifier, self.agent, expected, expected))
            else:
                cursor = db.execute("DELETE FROM memories WHERE id=? AND agent=? AND (? IS NULL OR content=?)",
                                    (identifier, self.agent, expected, expected))
            if cursor.rowcount != 1:
                raise ToolError("Memória ausente ou alterada desde a confirmação.")
        return {"ok": True, "id": identifier}

    def accessed(self, identifiers: list[str]) -> None:
        if identifiers:
            with self.database.connect(write=True) as db:
                db.executemany("UPDATE memories SET accessed=? WHERE id=? AND agent=?",
                               [(now(), identifier, self.agent) for identifier in identifiers])

    def stats(self) -> list[dict]:
        with self.database.connect() as db:
            return [dict(row) for row in db.execute("""SELECT category,state,count(*) AS total FROM memories
                                                       WHERE agent=? GROUP BY category,state""", (self.agent,))]
