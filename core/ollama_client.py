import http.client
import ipaddress
import json
import logging
from dataclasses import dataclass
from urllib.parse import urlsplit

from .exceptions import OllamaError, OllamaHTTPError

logger = logging.getLogger(__name__)
METRICS = ("total_duration", "load_duration", "prompt_eval_count", "prompt_eval_duration", "eval_count", "eval_duration")


@dataclass(frozen=True)
class Model:
    name: str
    temperature: float
    num_ctx: int
    num_predict: int
    keep_alive: str | int
    think: bool
    context_budget: int | None = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Modelo sem nome.")
        if type(self.num_ctx) is not int or type(self.num_predict) is not int or not 0 < self.num_predict < self.num_ctx:
            raise ValueError("O modelo exige 0 < num_predict < num_ctx.")
        if type(self.think) is not bool or type(self.temperature) not in (int, float) or not 0 <= self.temperature <= 2:
            raise ValueError("Thinking ou temperatura inválidos.")
        if self.context_budget is not None and (type(self.context_budget) is not int or self.context_budget < 512):
            raise ValueError("Orçamento de contexto inválido.")
        if type(self.keep_alive) not in (str, int):
            raise ValueError("keep_alive inválido.")


@dataclass(frozen=True)
class ChatResponse:
    message: dict
    metrics: dict[str, int]
    done_reason: str = ""


class OllamaClient:
    def __init__(self, base_url: str, timeout: float):
        url = urlsplit(base_url)
        host = url.hostname or ""
        if host == "localhost":
            host = "127.0.0.1"
        if (url.scheme != "http" or url.username is not None or url.path not in ("", "/")
                or url.query or url.fragment or not ipaddress.ip_address(host).is_loopback):
            raise ValueError("Use um endereço HTTP de loopback para o Ollama.")
        if type(timeout) not in (int, float) or not 0 < timeout <= 3600:
            raise ValueError("Timeout do Ollama inválido.")
        self.host, self.port, self.timeout = host, url.port or 11434, timeout

    def _request(self, path: str, payload: dict | None = None, *, timeout=None) -> dict:
        connection = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout if timeout is None else timeout)
        try:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode() if payload is not None else None
            connection.request("POST" if body is not None else "GET", path, body, {"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise OllamaHTTPError(response.status, path)
            limit = 4 * 1024 * 1024
            data = response.read(limit + 1)
            if len(data) > limit:
                raise OllamaError("Resposta do Ollama excedeu o limite.")
            result = json.loads(data, parse_constant=_invalid_json_constant)
        except TimeoutError as exc:
            raise OllamaError(f"Tempo limite do Ollama em {path}.") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise OllamaError(f"Falha de comunicação com o Ollama em {path}.") from exc
        except (ValueError, RecursionError) as exc:
            raise OllamaError("JSON inválido na comunicação com o Ollama.") from exc
        finally:
            connection.close()
        if not isinstance(result, dict) or "error" in result:
            raise OllamaError("Resposta inesperada do Ollama.")
        return result

    def version(self) -> str:
        version = self._request("/api/version").get("version")
        if not isinstance(version, str) or not version:
            raise OllamaError("Versão inválida do Ollama.")
        return version

    def list_models(self) -> list[str]:
        models = self._request("/api/tags").get("models")
        if not isinstance(models, list) or any(not isinstance(m, dict) or not isinstance(m.get("name"), str) for m in models):
            raise OllamaError("Lista de modelos inválida.")
        return [m["name"] for m in models]

    def unload(self, model: Model) -> None:
        try:
            self._request("/api/chat", {"model": model.name, "messages": [], "keep_alive": 0, "stream": False})
        except OllamaHTTPError as exc:
            if exc.status != 404:
                raise

    def capabilities(self, model: str) -> list[str]:
        result = self._request("/api/show", {"model": model}).get("capabilities", [])
        if not isinstance(result, list) or any(not isinstance(item, str) for item in result):
            raise OllamaError("Capacidades do modelo inválidas.")
        return result

    def chat(self, model: Model, messages: list[dict], tools: list[dict], *, timeout=None) -> ChatResponse:
        options = {"temperature": model.temperature, "num_ctx": model.num_ctx, "num_predict": model.num_predict}
        payload = {"model": model.name, "messages": messages, "tools": tools, "stream": False,
                   "options": options, "keep_alive": model.keep_alive, "think": model.think}
        result = self._request("/api/chat", payload) if timeout is None else self._request("/api/chat", payload, timeout=timeout)
        message = result.get("message")
        if result.get("done") is not True or not isinstance(message, dict) or message.get("role") != "assistant":
            raise OllamaError("Resposta de chat incompleta ou inválida.")
        calls = message.get("tool_calls", [])
        if (not isinstance(calls, list) or any(not _valid_call(call) for call in calls)
                or not isinstance(message.get("content", ""), str)
                or not isinstance(message.get("thinking", ""), str)
                or ("content" not in message and not calls)):
            raise OllamaError("Mensagem ou chamada de ferramenta inválida.")
        try:
            json.dumps(message, ensure_ascii=False, allow_nan=False).encode()
        except (ValueError, RecursionError) as exc:
            raise OllamaError("Mensagem do Ollama contém valores inválidos.") from exc
        metrics = {key: result[key] for key in METRICS if type(result.get(key)) is int and 0 <= result[key] < 2**63}
        logger.info("modelo=%s métricas=%s chamadas=%d", model.name, metrics, len(calls))
        reason = result.get("done_reason")
        return ChatResponse(message, metrics, reason if isinstance(reason, str) else "")


def _invalid_json_constant(value: str):
    raise ValueError(value)


def _valid_call(call: object) -> bool:
    if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
        return False
    function = call["function"]
    return bool(isinstance(function.get("name"), str) and function["name"] and isinstance(function.get("arguments"), dict))
