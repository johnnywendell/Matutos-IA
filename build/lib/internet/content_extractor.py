import warnings
from urllib.parse import urljoin

from core.exceptions import ToolError
from .security import canonical


def extract(response, *, main_text=True):
    if response.mime == "text/plain":
        text = response.body.decode(response.encoding or "utf-8", errors="replace")
        return {"texto": text}
    if response.mime not in {"text/html", "application/xhtml+xml"}:
        raise ToolError(f"Tipo de conteúdo incompatível com leitura de página: {response.mime}.")
    try:
        from bs4 import BeautifulSoup
    except ImportError as exc:
        raise ToolError("Instale o extra internet para extrair HTML.") from exc
    soup = BeautifulSoup(response.body, "html.parser", from_encoding=response.encoding)
    metadata = {}
    for tag in soup.select("meta[content]"):
        name = tag.get("name") or tag.get("property")
        if name in {"author", "article:published_time", "description"}:
            metadata[name] = tag["content"][:350]
    title = soup.title.get_text(" ", strip=True)[:220] if soup.title else ""
    for node in soup.select("script,style,noscript,template,input,textarea,select"):
        node.decompose()
    area = soup.select_one("article,main,[role=main]") or soup
    links = []
    for node in area.select("a[href]", limit=100):
        try:
            target = canonical(urljoin(response.url, node["href"]), fragments=True)
        except ToolError:
            continue
        if target not in {item["url"] for item in links}:
            links.append({"url": target, "texto": node.get_text(" ", strip=True)[:100]})
    tables = [[[cell.get_text(" ", strip=True)[:180] for cell in row.find_all(["th", "td"], recursive=False)[:12]]
               for row in table.find_all("tr", limit=36)] for table in area.find_all("table", limit=12)]
    blocks = []
    for node in area.select("h1,h2,h3,h4,p,li,pre"):
        if node.find_parent(["li", "pre"]) or (node.name == "li" and node.find("p", recursive=False)):
            continue
        text = node.get_text("\n" if node.name == "pre" else " ", strip=True)
        if text:
            blocks.append((("# " if node.name.startswith("h") else "- " if node.name == "li" else "") + text)[:12000])
    structured = "\n\n".join(blocks) or area.get_text(" ", strip=True)
    primary = ""
    if main_text and len(response.body) <= 1_000_000:
        try:
            from urllib3.exceptions import DependencyWarning
            # Trafilatura importa o suporte opcional de rede, embora aqui só processe HTML já recebido.
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message=r"SOCKS support in urllib3 requires.*PySocks.*",
                                        category=DependencyWarning, module=r"urllib3\.contrib\.socks")
                from trafilatura import extract as extract_main
            primary = extract_main(str(soup), include_tables=True, output_format="markdown") or ""
        except ImportError:
            pass
    return {"titulo": title, "texto": structured, "principal": primary[:10000], "links": links,
            "tabelas": tables, "autor": metadata.get("author"), "publicado": metadata.get("article:published_time")}
