import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from importlib.util import find_spec
from pathlib import Path
from time import monotonic, sleep
from typing import Protocol
from urllib.parse import urlsplit

from core.exceptions import ToolError
from core.privacy import SECRET
from storage.database import now
from .security import canonical


@dataclass(frozen=True)
class SearchQuery:
    terms: str
    mode: str = "web"
    region: str = "br-pt"
    period: str | None = None
    limit: int = 5


class SearchProvider(Protocol):
    name: str

    def search(self, query: SearchQuery, timeout: float) -> list[dict]: ...


class DDGSProvider:
    name = "ddgs"

    def search(self, query, timeout):
        if find_spec("ddgs") is None:
            raise ToolError("DDGS indisponível no ambiente virtual.")
        payload = {**asdict(query), "timeout": max(1, min(5, timeout / 2))}
        worker = Path(__file__).with_name("ddgs_worker.py")
        try:
            process = subprocess.run([sys.executable, str(worker)], input=json.dumps(payload), text=True,
                                     capture_output=True, timeout=timeout, check=True)
            output = json.loads(process.stdout)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("Prazo do provedor DDGS excedido.") from exc
        except (subprocess.SubprocessError, ValueError, OSError) as exc:
            raise ToolError("Falha ao executar o provedor DDGS.") from exc
        if "rows" not in output:
            if "timeout" in output.get("error", "").lower():
                raise TimeoutError("Timeout no motor do DDGS.")
            return []
        return output["rows"]


def normalized_results(rows, provider, limit):
    seen = set()
    results = []
    stamp = now()
    for row in rows:
        if not isinstance(row, dict):
            continue
        url = row.get("href") or row.get("url") or row.get("content") or row.get("image")
        try:
            url = canonical(url)
        except ToolError:
            continue
        if url in seen:
            continue
        seen.add(url)
        item = {"url": url, "dominio": urlsplit(url).hostname, "provedor": provider, "consulta_em": stamp}
        for source, target in (("title", "titulo"), ("body", "descricao"), ("description", "descricao"), ("date", "publicado")):
            if isinstance(row.get(source), str) and row[source]:
                item.setdefault(target, row[source][:250])
        results.append(item)
        if len(results) >= limit:
            break
    return results


class SearchManager:
    def __init__(self, providers, *, interval=1, timeout=8):
        self.providers = tuple(providers)
        self.interval, self.timeout = interval, timeout
        self.next_query = 0.0

    def query(self, query, deadline, *, exclude=()):
        if not 1 <= query.limit <= 12 or query.mode not in {"web", "news", "images", "videos"}:
            raise ToolError("Tipo de pesquisa ou limite inválido.")
        if not query.terms.strip() or SECRET.search(query.terms):
            raise ToolError("Consulta vazia ou potencialmente confidencial.")
        answered = False
        for provider in self.providers:
            if provider.name in exclude:
                continue
            for attempt in range(2):
                delay = max(0, self.next_query - monotonic())
                if deadline - monotonic() <= delay:
                    raise ToolError("Tempo da pesquisa excedido.")
                sleep(delay)
                self.next_query = monotonic() + self.interval
                try:
                    rows = provider.search(query, min(self.timeout, deadline - monotonic()))
                    normalized = normalized_results(rows, provider.name, query.limit)
                    if normalized:
                        return normalized
                    answered = True
                    break
                except Exception as exc:
                    label = type(exc).__name__.casefold()
                    if not any(word in label for word in ("timeout", "connection")) or attempt:
                        break
        if answered:
            return []
        raise ToolError("Nenhum provedor respondeu. Use uma URL pública conhecida ou a navegação manual.")


class WikimediaProvider:
    name = "wikimedia"

    def __init__(self, http):
        self.http = http

    def search(self, query, timeout):
        from urllib.parse import quote, urlencode

        if query.mode != "web" or query.period:
            return []
        lang = query.region.rsplit("-", 1)[-1]
        host = f"{lang}.wikipedia.org"
        endpoint = f"https://{host}/w/rest.php/v1/search/page?" + urlencode({"q": query.terms, "limit": query.limit})
        body = self.http.get(endpoint, timeout=timeout, limit=200_000, accept="application/json")
        return [{"title": item["title"], "url": f"https://{host}/wiki/" + quote(item["key"], safe="()_"),
                 "description": item.get("description")} for item in json.loads(body.body).get("pages", [])]


class GitHubProvider:
    name = "github"

    def __init__(self, http):
        self.http = http

    def search(self, query, timeout):
        from urllib.parse import urlencode

        if query.mode != "web" or query.period or "site:" in query.terms.casefold():
            return []
        endpoint = "https://api.github.com/search/repositories?" + urlencode({"q": query.terms, "per_page": query.limit})
        body = self.http.get(endpoint, timeout=timeout, limit=350_000, accept="application/vnd.github+json")
        rows = []
        for item in json.loads(body.body).get("items", []):
            url = item.get("homepage") or item["html_url"]
            try:
                canonical(url)
            except ToolError:
                url = item["html_url"]
            rows.append({"title": item["full_name"], "url": url, "description": item.get("description")})
        return rows
