import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from uuid import uuid4

from core.exceptions import ToolError
from core.privacy import scrub
from storage.database import now
from .security import canonical, public_record

CITATION = re.compile(r"\[(w[0-9a-f]+|[0-9]+)\]")
HTTP_URL = re.compile(r'https?://[^\s<>\])"]+')


class SourceDiscoveryRequired(ToolError):
    pass


class WebRepository:
    def __init__(self, sessions):
        self.sessions = sessions

    def add(self, session, kind, item):
        self.sessions.get(session)
        with self.sessions.database.connect(write=True) as db:
            db.execute("""INSERT INTO web_records(session_id,kind,ref,data,created) VALUES (?,?,?,?,?)
                          ON CONFLICT(session_id,kind,ref) DO UPDATE SET data=excluded.data,created=excluded.created""",
                       (session, kind, item["id"], json.dumps(scrub(item), ensure_ascii=False), now()))

    def list(self, session, kind, limit=100):
        self.sessions.get(session)
        with self.sessions.database.connect() as db:
            return [json.loads(row[0]) for row in db.execute("""SELECT data FROM web_records WHERE session_id=? AND kind=?
                                                                ORDER BY created DESC LIMIT ?""", (session, kind, limit))]

    def content(self, session, reference, seconds):
        self.sessions.get(session)
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="microseconds")
        with self.sessions.database.connect() as db:
            row = db.execute("""SELECT data FROM web_records WHERE session_id=? AND kind='content'
                              AND ref=? AND created>=?""", (session, reference, cutoff)).fetchone()
            return json.loads(row[0]) if row else None

    def save_content(self, session, reference, page, count, seconds):
        self.sessions.get(session)
        self.add(session, "content", {"id": reference, **page})
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="microseconds")
        with self.sessions.database.connect(write=True) as db:
            db.execute("""DELETE FROM web_records WHERE session_id=? AND kind='content' AND
                          (created<? OR ref NOT IN (SELECT ref FROM web_records WHERE session_id=?
                          AND kind='content' ORDER BY created DESC,ref DESC LIMIT ?))""", (session, cutoff, session, count))


class SourceRegistry:
    def __init__(self):
        self.items = {}
        self.used = set()

    def reset(self, records=()):
        self.items = {row["id"]: row for row in records}
        self.used.clear()

    def register(self, url, *, state, title=None, original=None, mime=None, date=None):
        url = canonical(url, fragments=True)
        original = canonical(original or url, fragments=True)
        existing = next((item for item in self.items.values() if item["url"] == url), None)
        if existing and existing["estado"] == "extraido" and state != "extraido":
            return existing
        key = existing["id"] if existing else "w" + uuid4().hex[:8]
        item = {"id": key, "url": url, "original": original, "dominio": urlsplit(url).hostname, "estado": state, "data": now()}
        item.update({k: v for k, v in {"titulo": title, "tipo": mime, "publicado": date}.items() if v})
        if len(self.items) >= 300 and key not in self.items:
            for identifier in self.items:
                if identifier not in self.used:
                    self.items.pop(identifier)
                    break
        self.items[key] = item
        if state == "extraido":
            self.used.add(key)
        return item

    def get(self, key):
        if key not in self.items:
            raise ToolError("Referência não encontrada nesta sessão.")
        return self.items[key]

    def verify(self, text, sources=None):
        selected = []

        def citation(match):
            key = match[1]
            if key not in self.items or self.items[key]["estado"] != "extraido":
                return "[referência não verificada]"
            if key not in selected:
                selected.append(key)
            return match[0]

        text = CITATION.sub(citation, text)
        current = self.used if sources is None else sources
        verified_urls = {self.items[key]["url"] for key in current}
        text = HTTP_URL.sub(lambda match: match[0] if match[0].rstrip(".,;") in verified_urls else "[URL não verificada]", text)
        selected = selected or sorted(current)[:6]
        if selected:
            text += "\n\nFontes consultadas\n" + "\n".join(
                f"- [{key}] {' '.join(self.items[key].get('titulo', self.items[key]['dominio']).split())} — {self.items[key]['url']}"
                for key in selected)
        return text

    @staticmethod
    def persistent(item):
        result = {k: v for k, v in item.items() if k not in {"titulo", "publicado"}}
        result.update({key: public_record(item[key]) for key in ("url", "original")})
        return result
