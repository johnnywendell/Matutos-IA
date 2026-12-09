import ipaddress
import re
import socket
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from core.exceptions import ToolError

SENSITIVE = re.compile(r"token|secret|password|senha|cookie|session|credential|signature|(?:^|_)key$|^auth|^code$", re.I)


class NetworkError(ToolError):
    def __init__(self, message, reason, category="bloqueado"):
        super().__init__(message)
        self.network_reason, self.network_category = reason, category


def url_parts(url, *, signed_query=False):
    if not isinstance(url, str) or len(url) > (8192 if signed_query else 2048) or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise NetworkError("URL da internet inválida.", "url_malformada")
    try:
        p = urlsplit(url)
        if p.scheme and p.scheme not in {"http", "https"}:
            raise NetworkError("Protocolo da URL proibido.", "protocolo_proibido")
        if p.username is not None:
            raise NetworkError("URL com credenciais embutidas.", "credenciais_na_url")
        if not p.scheme or not p.hostname or p.port == 0 or p.netloc.endswith(":"):
            raise ValueError
        host = p.hostname.rstrip(".").encode("idna").decode().lower()
        if "%" in host:
            raise ValueError
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*", host):
                raise
        if re.search(r"%(?![0-9a-fA-F]{2})", url):
            raise ValueError
        if not signed_query and any(SENSITIVE.search(key) for key, _ in parse_qsl(p.query, max_num_fields=50)):
            raise NetworkError("URL com parâmetro potencialmente confidencial.", "parametro_sensivel")
        if p.fragment and ("=" in p.fragment or "?" in p.fragment):
            raise NetworkError("Fragmento potencialmente confidencial.", "fragmento_sensivel")
        return p, host, p.port or (443 if p.scheme == "https" else 80)
    except (ValueError, UnicodeError) as exc:
        raise NetworkError("URL da internet inválida.", "url_malformada") from exc


def canonical(url, *, fragments=False):
    p, host, port = url_parts(url)
    authority = f"[{host}]" if ":" in host else host
    if port != (443 if p.scheme == "https" else 80):
        authority += f":{port}"
    return urlunsplit((p.scheme, authority, p.path or "/", p.query, p.fragment if fragments else ""))


class NetworkPolicy:
    parts = staticmethod(url_parts)
    def __init__(self, local_origins=()):
        self.local = set()
        for origin in local_origins:
            p, host, port = url_parts(origin)
            if p.path not in ("", "/") or p.query or p.fragment:
                raise ValueError("A lista local aceita apenas origens.")
            if port == 11434:
                raise ValueError("A porta padrão do Ollama não é permitida na lista de testes web.")
            self.local.add((p.scheme, host, port))

    def target(self, url):
        p, host, port = self.parts(url)
        allowed = (p.scheme, host, port) in self.local
        if not allowed and ("." not in host and ":" not in host or host.endswith((".localhost", ".local", ".internal"))):
            raise NetworkError("Destino de rede interno bloqueado.", "destino_interno")
        if not allowed and port != (443 if p.scheme == "https" else 80):
            raise NetworkError("Porta pública fora da política.", "porta_fora_da_politica")
        try:
            addresses = tuple(dict.fromkeys(row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
        except OSError as exc:
            raise NetworkError("Não foi possível resolver o domínio.", "resolucao_dns", "falha_transporte") from exc
        if not addresses or (not allowed and any(not self._public(address) for address in addresses)):
            raise NetworkError("Destino de rede interno ou reservado bloqueado.", "destino_interno_ou_reservado")
        return p, host, port, addresses

    @staticmethod
    def _public(address):
        ip = ipaddress.ip_address(address)
        if isinstance(ip, ipaddress.IPv6Address):
            if ip.ipv4_mapped:
                return NetworkPolicy._public(str(ip.ipv4_mapped))
            if not ip in ipaddress.ip_network("2000::/3") or ip.sixtofour or ip.teredo:
                return False
        return ip.is_global and not ip.is_multicast and not ip.is_reserved


def public_record(url):
    """A referência persistida exclui query e fragmento."""
    p = urlsplit(canonical(url))
    if len(p.path) > 400 or any(len(segment) > 96 for segment in p.path.split("/")):
        return urlunsplit((p.scheme, p.netloc, "/", "", ""))
    return urlunsplit((p.scheme, p.netloc, p.path, "", ""))


WEB_REFERENCE = re.compile(
    r"(?<![\w.@/:=-])(?:https?://[^\s<>\])\"']+|"
    r"(?:[\w-]+\.)+[^\W\d_]{2,63}(?::\d+)?(?:[/?#][^\s<>\])\"']*)?)(?![\w@-])", re.I)


def normalize_web_url(reference):
    if not isinstance(reference, str):
        raise ToolError("Informe um endereço público.")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", reference, re.I):
        if not WEB_REFERENCE.fullmatch(reference):
            raise ToolError("Informe um domínio público ou uma URL HTTP(S).")
        reference = "https://" + reference
    return canonical(reference, fragments=True)


def web_references(text):
    candidates = set()
    for match in WEB_REFERENCE.finditer(text):
        try:
            candidates.add(normalize_web_url(match[0].rstrip(".,;!?")))
        except ToolError:
            continue
    return candidates
