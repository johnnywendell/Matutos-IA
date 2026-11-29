from core.privacy import scrub
from .database import now


class SummaryRepository:
    def __init__(self, sessions):
        self.sessions, self.database = sessions, sessions.database

    def latest(self, session, after):
        self.sessions.get(session)
        with self.database.connect() as db:
            row = db.execute("""SELECT * FROM session_summaries WHERE session_id=? AND first_turn>?
                                ORDER BY version DESC LIMIT 1""", (session, after)).fetchone()
            return dict(row) if row else None

    def save(self, session, first_turn, last_turn, content, model):
        self.sessions.get(session)
        with self.database.connect(write=True) as db:
            version = db.execute("SELECT coalesce(max(version),0)+1 FROM session_summaries WHERE session_id=?",
                                 (session,)).fetchone()[0]
            db.execute("""INSERT INTO session_summaries(session_id,first_turn,last_turn,content,model,created,version)
                          VALUES (?,?,?,?,?,?,?)""", (session, first_turn, last_turn, scrub(content), model, now(), version))
