import http.client
import socket
import ssl
from contextlib import closing, contextmanager
from dataclasses import dataclass
from time import monotonic
from urllib.parse import quote, urljoin

from core.exceptions import ToolError
from .security import canonical


@dataclass(frozen=True)
class Response:
    url: str
    mime: str
    encoding: str | None
    disposition: str
    body: bytes


class HTTPClient:
    def __init__(self, policy, timeout=12, max_bytes=2_000_000):
        self.policy, self.timeout, self.max_bytes = policy, timeout, max_bytes

    @contextmanager
    def open(self, url, *, timeout=None, limit=None, accept=None, redirect_guard=None):
        deadline = monotonic() + min(self.timeout, timeout if timeout is not None else self.timeout)
        limit = self.max_bytes if limit is None else limit
        current = canonical(url)
        for _ in range(5):
            p, host, port, addresses = self.policy.target(current)
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ToolError("Tempo de rede excedido.")
            kind = http.client.HTTPSConnection if p.scheme == "https" else http.client.HTTPConnection
            conn = kind(host, port, timeout=remaining)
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
                            current = canonical(urljoin(current, location))
                            if redirect_guard and not redirect_guard(current):
                                raise ToolError("Redirecionamento fora do destino confirmado.")
                            continue
                        if reply.status != 200:
                            raise ToolError(f"Leitura interrompida por HTTP {reply.status}.")
                        if reply.getheader("Content-Encoding", "identity").lower() != "identity":
                            raise ToolError("Codificação de transferência não suportada.")
                        declared = reply.getheader("Content-Length", "")
                        if declared.isdecimal() and (len(declared) > 12 or int(declared) > limit):
                            raise ToolError("Resposta excede o limite configurado.")
                        yield current, reply.headers, self._chunks(reply, limit, deadline, sock)
                        return
            except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
                raise ToolError("Falha ou timeout na leitura HTTP pública.") from exc
        raise ToolError("Limite de redirecionamentos atingido.")

    @staticmethod
    def _chunks(response, limit, deadline, sock):
        total = 0
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ToolError("Tempo de leitura HTTP excedido.")
            if sock is not None:
                try:
                    sock.settimeout(remaining)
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
                raise ToolError("Resposta excede o limite configurado.")
            yield part

    def get(self, url, **options):
        with self.open(url, **options) as (final, headers, chunks):
            return Response(final, headers.get_content_type(), headers.get_content_charset(),
                            headers.get("Content-Disposition", ""), b"".join(chunks))
