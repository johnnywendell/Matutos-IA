from .database import now


class MetricsRepository:
    def __init__(self, sessions):
        self.sessions, self.database = sessions, sessions.database

    def begin(self, turn, model, kind):
        with self.database.connect(write=True) as db:
            return db.execute("""INSERT INTO model_metrics(turn_id,model,kind,state,created)
                                 VALUES (?,?,?,'running',?)""", (turn, model, kind, now())).lastrowid

    def finish(self, identifier, state, elapsed, data, calls):
        keys = ("prompt_eval_count", "eval_count", "total_duration", "load_duration", "prompt_eval_duration", "eval_duration")
        with self.database.connect(write=True) as db:
            db.execute("""UPDATE model_metrics SET state=?,elapsed=?,prompt_tokens=?,output_tokens=?,total_ns=?,
                          load_ns=?,prompt_ns=?,generation_ns=?,tool_calls=? WHERE id=?""",
                       (state, elapsed, *(data.get(key) for key in keys), calls, identifier))

    def requests(self, session, limit=20):
        self.sessions.get(session)
        with self.database.connect() as db:
            rows = db.execute("""SELECT m.*,t.elapsed AS turn_seconds,t.state AS turn_state FROM model_metrics m
                                  JOIN turns t ON t.id=m.turn_id WHERE t.session_id=? ORDER BY m.id DESC LIMIT ?""",
                              (session, limit))
            result = []
            for row in rows:
                item = dict(row)
                for field in ("total", "load", "prompt", "generation"):
                    nanos = item.pop(field + "_ns")
                    item[field + "_seconds"] = nanos / 1e9 if nanos is not None else None
                seconds = item["generation_seconds"]
                item["tokens_per_second"] = item["output_tokens"] / seconds if seconds and item["output_tokens"] is not None else None
                result.append(item)
            return result

    def stats(self, session=None):
        with self.database.connect() as db:
            totals = {}
            for row in db.execute("""SELECT t.model,count(*) AS turns,sum(t.elapsed) AS turn_seconds,
                         sum(t.state!='completed') AS turn_errors FROM turns t JOIN sessions s ON s.id=t.session_id
                         WHERE s.agent=? AND (? IS NULL OR s.id=?) GROUP BY t.model""", (self.sessions.agent, session, session)):
                totals[row["model"]] = dict(row)
            for row in db.execute("""SELECT m.model,count(*) AS requests,sum(m.state!='completed') AS request_errors,
                         sum(m.prompt_tokens) AS prompt_tokens,sum(m.output_tokens) AS output_tokens,
                         sum(m.elapsed) AS request_seconds,sum(m.load_ns)/1e9 AS load_seconds,
                         sum(m.total_ns)/1e9 AS ollama_seconds,
                         sum(CASE WHEN m.generation_ns>0 THEN m.output_tokens END)*1e9 /
                         sum(CASE WHEN m.output_tokens IS NOT NULL AND m.generation_ns>0 THEN m.generation_ns END) AS tokens_per_second
                         FROM model_metrics m JOIN turns t ON t.id=m.turn_id JOIN sessions s ON s.id=t.session_id
                         WHERE s.agent=? AND (? IS NULL OR s.id=?) GROUP BY m.model""", (self.sessions.agent, session, session)):
                totals[row["model"]].update(dict(row))
            for row in db.execute("""SELECT t.model,count(*) AS tools,sum(e.state='completed') AS tool_successes,
                         sum(e.state IN ('failed','unknown','interrupted')) AS tool_errors,sum(e.state='denied') AS tool_denials,
                         avg(CASE WHEN e.state NOT IN ('pending','running') THEN e.state='completed' END) AS tool_success_rate,sum(e.elapsed) AS tool_seconds
                         FROM tool_executions e JOIN turns t ON t.id=e.turn_id JOIN sessions s ON s.id=t.session_id
                         WHERE s.agent=? AND (? IS NULL OR s.id=?) GROUP BY t.model""", (self.sessions.agent, session, session)):
                totals[row["model"]].update(dict(row))
            return list(totals.values())
