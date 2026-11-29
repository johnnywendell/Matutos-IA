import re
from time import monotonic

from core.exceptions import ToolError
from core.permissions import require_allowed
from .public_docs import DOCS, documentation


class ResearchService:
    def __init__(self, web):
        self.web = web

    def run(self, queries, *, authorized=False):
        if not authorized and hasattr(self.web, "permissions"):
            require_allowed(self.web.authorize_search(self.web.permissions, {"queries": queries}, deep=True))
        count, pages = {"fast": (1, 2), "normal": (3, 4), "deep": (4, 6)}.get(self.web.mode, (4, 4))
        candidates, providers, failures = {}, set(), 0
        text = self.web.text if isinstance(self.web.text, str) else ""
        official = documentation(text)
        if official == ["https://www.djangoproject.com/download/"]:
            release = self.django_release()
            if release:
                self.web.release = release
                return {"ok": True, "versao_estavel_confirmada": release["versao"], "fontes_extraidas": release["fontes"],
                        "nota": "Distinga novidades da série e correções da versão estável exata.",
                        "suficiente": len(release["fontes"]) >= 3}
        for url in official:
            source = self.web.source(url, state="encontrado")
            candidates[url] = source
        for query in queries[:1 if len(official) >= 3 and self.web.mode != "deep" else count]:
            try:
                for row in self.web.search([query], limit=3, authorized=True)["resultados"]:
                    candidates.setdefault(row["dominio"], row)
                    if row.get("provedor"):
                        providers.add(row["provedor"])
            except ToolError:
                failures += 1
        if providers and len(candidates) < 2 and self.web.mode != "fast":
            try:
                for row in self.web.search(queries[:1], limit=3, exclude=providers, authorized=True)["resultados"]:
                    candidates.setdefault(row["dominio"], row)
            except ToolError:
                failures += 1
        read, urls, extracted = [], set(), set()
        for row in candidates.values():
            url = row.get("url", row["id"])
            if url not in official and len(official) >= 3:
                continue
            if url in urls:
                continue
            if len(urls) >= pages or monotonic() >= self.web.deadline:
                break
            urls.add(url)
            try:
                result = self.web.read(row["id"])
                source = result["fonte"]
                text_value = result["texto"]
                if not text_value.strip():
                    continue
                words = {word for word in re.findall(r"\w+", text.casefold()) if len(word) >= 5}
                blocks = text_value.split("\n\n")
                focus = sorted(blocks, key=lambda block: len(words & set(re.findall(r"\w+", block.casefold()))), reverse=True)
                project = next((name for name, pages in DOCS.items() if url in pages), None)
                item = {key: source[key] for key in ("id", "url", "titulo") if key in source}
                if project:
                    item["projeto"] = project
                read.append({**item, "trecho": "\n".join(focus)[:470]})
                extracted.add(url)
            except ToolError:
                failures += 1
        return {"ok": bool(read), "fontes_extraidas": read, "dominios_encontrados": len(candidates), "falhas": failures,
                "limite": "IDs podem ser consultados por ler_pagina. Cite somente fontes lidas.",
                "suficiente": bool(official and set(official) <= extracted)}

    def django_release(self):
        download = self.web.source("https://www.djangoproject.com/download/", state="encontrado")
        evidence = []
        try:
            current = self.web.read(download["id"], term="The latest official version is")
            match = re.search(r"The latest official version is (\d{1,4}\.\d+(?:\.\d+)?)\b", current["texto"])
            if not match:
                return None
            version = match[1]
            series = ".".join(version.split(".")[:2]) if len(version.split(".")) > 2 else version
            evidence.append({"id": current["fonte"]["id"], "titulo": "Download oficial", "trecho": match[0]})
            for tag in dict.fromkeys((version, series)):
                url = f"https://docs.djangoproject.com/en/{series}/releases/{tag}/"
                source = self.web.source(url, state="encontrado")
                section = None if tag != series else "What’s new"
                try:
                    notes = self.web.read(source["id"], term=section)
                    if not notes["texto"]:
                        notes = self.web.read(source["id"])
                    excerpt = notes["texto"]
                    if tag != series:
                        excerpt = re.sub(r"(?s)\n\n# CVE-.*", "", excerpt)
                    if excerpt.strip():
                        evidence.append({"id": notes["fonte"]["id"], "titulo": f"Notas Django {tag}",
                                         "trecho": excerpt[:420 if tag != series else 880]})
                except ToolError:
                    continue
            return {"versao": version, "fontes": evidence}
        except ToolError:
            return None
