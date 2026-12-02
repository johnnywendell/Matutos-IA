import http.client
import ipaddress
import json
import os
import re
from urllib.parse import urlsplit

from core.exceptions import ProviderError, ProviderHTTPError


class JSONEndpoint:
    accepts_context_size = False
    default_port = None

    def __init__(self, base_url: str, timeout: float, *, allow_remote=False, api_key_env=None):
        url = urlsplit(base_url)
        host = url.hostname or ""
        if host == "localhost":
            host = "127.0.0.1"
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = False
        if (url.scheme not in {"http", "https"} or url.username is not None or not host
                or url.query or url.fragment or not (local or allow_remote is True and url.scheme == "https")):
            raise ValueError("Use loopback ou um endpoint HTTPS remoto explicitamente autorizado.")
        if type(timeout) not in (int, float) or not 0 < timeout <= 3600:
            raise ValueError("Timeout do provedor inválido.")
        if api_key_env is not None and (not isinstance(api_key_env, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", api_key_env)):
            raise ValueError("Referência de credencial inválida.")
        if any(ord(char) <= 32 or ord(char) >= 127 for char in base_url):
            raise ValueError("Endpoint contém caracteres inválidos.")
        self.host, self.port, self.timeout = host, url.port if url.port is not None else self.default_port, timeout
        self.local = local
        self.scheme, self.prefix, self.api_key_env = url.scheme, url.path.rstrip("/"), api_key_env

    def _request(self, path: str, payload: dict | None = None, *, timeout=None) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key_env:
            key = os.environ.get(self.api_key_env, "")
            if not key or not key.isascii() or any(ord(char) <= 32 or ord(char) >= 127 for char in key):
                raise ProviderError("Credencial do provedor ausente ou inválida.")
            headers["Authorization"] = "Bearer " + key
        connect = http.client.HTTPSConnection if self.scheme == "https" else http.client.HTTPConnection
        connection = connect(self.host, self.port, timeout=self.timeout if timeout is None else min(timeout, self.timeout))
        try:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode() if payload is not None else None
            connection.request("POST" if body is not None else "GET", self.prefix + path, body, headers)
            response = connection.getresponse()
            if not 200 <= response.status < 300:
                raise ProviderHTTPError(response.status, path)
            limit = 4 * 1024 * 1024
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ProviderError("Resposta do provedor excedeu o limite.")
            result = json.loads(data, parse_constant=_invalid_json_constant)
        except TimeoutError as exc:
            raise ProviderError("Tempo limite do provedor.") from exc
        except ConnectionRefusedError as exc:
            raise ProviderError("Conexão recusada pelo provedor. Confira se o serviço está ativo e o endpoint correto.") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise ProviderError("Falha de comunicação com o provedor.") from exc
        except (ValueError, RecursionError) as exc:
            raise ProviderError("JSON inválido na comunicação com o provedor.") from exc
        finally:
            connection.close()
        if not isinstance(result, dict) or "error" in result:
            raise ProviderError("Resposta inesperada do provedor.")
        return result

def _invalid_json_constant(value):
    raise ValueError(value)


def function_tools(definitions):
    return [{"type": "function", "function": tool} for tool in definitions]
