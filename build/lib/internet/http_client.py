import http.client
import socket
import ssl
from contextlib import closing, contextmanager
from dataclasses import dataclass
from time import monotonic
from urllib.parse import quote, urljoin

from core.exceptions import ToolError
from .security import NetworkError, canonical


@dataclass(frozen=True)
class Response:
    url: str
    mime: str
    encoding: str | None
    disposition: str
    body: bytes


class HTTPClient:
    normalize = staticmethod(canonical)

    def __init__(self, policy, timeout=12, max_bytes=2_000_000):
        self.policy, self.timeout, self.max_bytes = policy, timeout, max_bytes

    @contextmanager
    def open(self, url, *, timeout=None, limit=None, accept=None, idle_timeout=None):
        deadline = monotonic() + min(self.timeout, timeout if timeout is not None else self.timeout)
        limit = self.max_bytes if limit is None else limit
        current = self.normalize(url)
        for _ in range(5):
            p, host, port, addresses = self.policy.target(current)
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise NetworkError("Tempo de rede excedido.", "prazo_http", "timeout")
            kind = http.client.HTTPSConnection if p.scheme == "https" else http.client.HTTPConnection
            conn = kind(host, port, timeout=min(remaining, idle_timeout or remaining))
            # O socket usa o endereço validado. HTTPS mantém hostname, SNI e verificação do certificado.
            conn._create_connection = lambda _endpoint, seconds, _source: socket.create_connection((addresses[0], port), seconds)
            target = quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~")
            if p.query:
                target += "?" + quote(p.query, safe="/?%:@!$&'()*+,;=-._~")
            try:
                with closing(conn):
                    conn.request("GET", target, headers={"User-Agent": "AssistenteIA/0.3 (leitura publica)",
                                                         "Accept": accept or "*/*", "Accept-Encoding": "identity"})
                    sock = conn.sock
                    with closing(conn.getresponse()) as reply:
                        if reply.status in {301, 302, 303, 307, 308}:
                            location = reply.getheader("Location")
                            if not location:
                                raise ToolError("Redirecionamento HTTP sem destino.")
                            current = self.normalize(urljoin(current, location))
                            continue
                        if reply.status != 200:
                            raise ToolError(f"Leitura interrompida por HTTP {reply.status}.")
                        if reply.getheader("Content-Encoding", "identity").lower() != "identity":
                            raise ToolError("Codificação de transferência não suportada.")
                        declared = reply.getheader("Content-Length", "")
                        if declared.isdecimal() and (len(declared) > 12 or int(declared) > limit):
                            raise NetworkError("Resposta excede o limite configurado.", "limite_de_bytes")
                        yield current, reply.headers, self._chunks(reply, limit, deadline, sock, idle_timeout)
                        return
            except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
                category = "timeout" if isinstance(exc, TimeoutError) else "falha_transporte"
                raise NetworkError("Falha ou timeout na leitura HTTP pública.", "conexao_ou_leitura", category) from exc
        raise ToolError("Limite de redirecionamentos atingido.")

    @staticmethod
    def _chunks(response, limit, deadline, sock, idle_timeout=None):
        total = 0
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise NetworkError("Tempo de leitura HTTP excedido.", "prazo_http", "timeout")
            if sock is not None:
                try:
                    sock.settimeout(min(remaining, idle_timeout or remaining))
                except OSError:
                    # A resposta pode manter o descritor via makefile mesmo após fechar o socket lógico.
                    pass
            part = response.read1(min(65536, limit - total + 1))
            if not part:
                if response.length:
                    raise ToolError("Resposta HTTP incompleta.")
                return
            total += len(part)
            if total > limit:
                raise NetworkError("Resposta excede o limite configurado.", "limite_de_bytes")
            yield part

    def get(self, url, **options):
        with self.open(url, **options) as (final, headers, chunks):
            return Response(final, headers.get_content_type(), headers.get_content_charset(),
                            headers.get("Content-Disposition", ""), b"".join(chunks))
