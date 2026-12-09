import json

from core.exceptions import AssistenteError
from core.privacy import scrub
from .database import now
from .session_repository import SessionRepository


def encode(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def decode(row) -> dict:
    return {"role": row["role"], "content": row["content"], **json.loads(row["extra"])}


def insert(db, turn: int, pos: int, message: dict, model: str, state="completed") -> int:
    # Campos do protocolo necessários para reconstrução, com raciocínio excluído.
    extra = {key: message[key] for key in ("tool_calls", "tool_name", "tool_call_id") if key in message}
    return db.execute("""INSERT INTO messages(turn_id,position,role,content,extra,model,created,state)
                         VALUES (?,?,?,?,?,?,?,?)""",
                      (turn, pos, message["role"], scrub(message.get("content", "")), encode(scrub(extra)), model, now(), state)).lastrowid


class MessageRepository:
    def __init__(self, sessions: SessionRepository):
        self.sessions, self.database = sessions, sessions.database

    def history(self, session: str, *, after=0, max_turns=None, oldest=False) -> list[tuple[int, list[dict]]]:
        self.sessions.get(session)
        direction = 'ASC' if oldest else 'DESC'
        sql = f"""SELECT m.* FROM messages m JOIN
                 (SELECT id FROM turns WHERE session_id=? AND id>? AND state!='running' ORDER BY id {direction} LIMIT ?) t
                 ON m.turn_id=t.id ORDER BY t.id,m.position"""
        groups = {}
        with self.database.connect() as db:
            for row in db.execute(sql, (session, after, max_turns if max_turns is not None else -1)):
                groups.setdefault(row["turn_id"], []).append(decode(row))
        return list(groups.items())

    def search(self, term: str, limit=10, exclude: str | None = None) -> list[dict]:
        with self.database.connect() as db:
            rows = db.execute("""SELECT s.id AS session_id,s.title,m.id AS message_id,m.role,
                                 substr(m.content,max(1,instr(fold(m.content),?)-80),350) AS content,m.created
                                 FROM messages m JOIN turns t ON t.id=m.turn_id JOIN sessions s ON s.id=t.session_id
                                 WHERE s.agent=? AND (? IS NULL OR s.id!=?) AND m.role IN ('user','assistant')
                                   AND instr(fold(m.content),?)>0 ORDER BY m.created DESC LIMIT ?""",
                              (term.casefold(), self.sessions.agent, exclude, exclude, term.casefold(), limit))
            return [dict(row) for row in rows]

    def search_session(self, session: str, term: str, limit=5) -> list[dict]:
        after = self.sessions.get(session)["context_after"]
        with self.database.connect() as db:
            rows = db.execute("""SELECT m.id AS message_id,m.role,m.content,m.extra,m.created
                                 FROM messages m JOIN turns t ON t.id=m.turn_id
                                 WHERE t.session_id=? AND t.id>? AND t.state!='running'
                                   AND instr(fold(m.content),?)>0 ORDER BY t.id DESC,m.position LIMIT ?""", (session, after, term.casefold(), limit))
            return [dict(row) for row in rows]

    def begin(self, session: str, model: str, user: dict) -> tuple[int, int]:
        self.sessions.get(session)
        with self.database.connect(write=True) as db:
            if db.execute("SELECT state FROM sessions WHERE id=?", (session,)).fetchone()[0] != "active":
                raise AssistenteError("A sessão está arquivada.")
            turn = db.execute("INSERT INTO turns(session_id,model,state,created) VALUES (?,?,'running',?)",
                              (session, model, now())).lastrowid
            return turn, insert(db, turn, 0, user, model)

    def batch(self, turn, model, position, message, placeholders) -> None:
        with self.database.connect(write=True) as db:
            insert(db, turn, position, message, model)
            for index, (call, slot) in enumerate(zip(message["tool_calls"], placeholders), position + 1):
                insert(db, turn, index, slot, model, "pending")
                call_id = call.get("id")
                db.execute("""INSERT INTO tool_executions(turn_id,position,call_id,name,state,created)
                              VALUES (?,?,?,?,'pending',?)""",
                           (turn, index, scrub(call_id) if isinstance(call_id, str) else None, scrub(slot["tool_name"]), now()))

    def running(self, turn, position, decision) -> None:
        with self.database.connect(write=True) as db:
            state = "denied" if decision in {"recusada", "proibida"} else "running"
            cursor = db.execute("""UPDATE tool_executions SET state=?,decision=?
                                   WHERE turn_id=? AND position=? AND state='pending'""", (state, decision, turn, position))
            if cursor.rowcount != 1:
                raise AssistenteError("A chamada já foi registrada e não pode ser executada novamente.")

    def result(self, turn, position, result, elapsed) -> None:
        returncode = result.get("returncode")
        if type(returncode) is not int or not -(2**63) <= returncode < 2**63:
            returncode = None
        with self.database.connect(write=True) as db:
            state = db.execute("SELECT state FROM tool_executions WHERE turn_id=? AND position=?", (turn, position)).fetchone()[0]
            if result.get("estado") == "efeito_desconhecido":
                state = "unknown"
            elif state == "denied" or result.get("estado_execucao") in {"recusada", "proibida"}:
                state = "denied"
            else:
                state = "failed" if result.get("ok") is False else "completed"
            db.execute("UPDATE tool_executions SET state=?,elapsed=?,returncode=? WHERE turn_id=? AND position=?",
                       (state, elapsed, returncode, turn, position))
            db.execute("UPDATE messages SET state=?,content=? WHERE turn_id=? AND position=?", (state, encode(scrub(result)), turn, position))

    def finish(self, turn, model, state, elapsed, final=None) -> None:
        with self.database.connect(write=True) as db:
            if final is not None:
                position = db.execute("SELECT max(position)+1 FROM messages WHERE turn_id=?", (turn,)).fetchone()[0]
                insert(db, turn, position, final, model)
            self._close(db, turn, state, elapsed)

    @staticmethod
    def _close(db, turn, state, elapsed):
        pending = db.execute("SELECT position,state FROM tool_executions WHERE turn_id=? AND state IN ('pending','running','denied') AND elapsed IS NULL",
                             (turn,)).fetchall()
        for row in pending:
            unknown = row["state"] == "running"
            outcome = "unknown" if unknown else "denied" if row["state"] == "denied" else "interrupted"
            content = encode({"ok": False, "estado": outcome, "erro": "Resultado desconhecido. Não repita automaticamente."
                              if unknown else "Autorização negada." if outcome == "denied" else "Chamada não iniciada."})
            args = (turn, row["position"])
            db.execute("UPDATE tool_executions SET state=? WHERE turn_id=? AND position=?", (outcome, *args))
            db.execute("UPDATE messages SET state=?,content=? WHERE turn_id=? AND position=?", (outcome, content, *args))
        db.execute("UPDATE model_metrics SET state='interrupted' WHERE turn_id=? AND state='running'", (turn,))
        db.execute("UPDATE turns SET state=?,elapsed=? WHERE id=?", (state, elapsed, turn))
        db.execute("UPDATE sessions SET updated=? WHERE id=(SELECT session_id FROM turns WHERE id=?)", (now(), turn))

    def interruptions(self, session: str) -> int:
        self.sessions.get(session)
        with self.database.connect() as db:
            return db.execute("SELECT count(*) FROM turns WHERE session_id=? AND state='interrupted'", (session,)).fetchone()[0]

    def recover(self, session: str) -> list[dict]:
        self.sessions.get(session)
        with self.database.connect(write=True) as db:
            rows = db.execute("SELECT id FROM turns WHERE session_id=? AND state='running'", (session,)).fetchall()
            for row in rows:
                turn = row["id"]
                position, model = db.execute("""SELECT (SELECT max(position)+1 FROM messages WHERE turn_id=t.id), model
                                                FROM turns t WHERE id=?""", (turn,)).fetchone()
                insert(db, turn, position, {"role": "assistant", "content": "Turno interrompido antes da resposta final."}, model)
                self._close(db, turn, "interrupted", None)
            return [dict(row) for row in db.execute("""SELECT e.name,e.turn_id,e.position FROM tool_executions e
                         JOIN turns t ON t.id=e.turn_id WHERE t.session_id=? AND e.state='unknown' ORDER BY e.id""", (session,))]
