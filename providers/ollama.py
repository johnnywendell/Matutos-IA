import json

from core.exceptions import ProviderError, ProviderHTTPError
from core.inference import ChatResponse, Model
from .http import JSONEndpoint, function_tools

METRICS = {'prompt_eval_count': 'prompt_tokens', 'eval_count': 'output_tokens', 'total_duration': 'total_ns', 'load_duration': 'load_ns', 'prompt_eval_duration': 'prompt_ns', 'eval_duration': 'generation_ns'}


class OllamaProvider(JSONEndpoint):
    accepts_context_size = True
    default_port = 11434

    def health(self):
        return self.version()

    def loaded(self):
        return self._names("/api/ps")

    def version(self) -> str:
        version = self._request("/api/version").get("version")
        if not isinstance(version, str) or not version:
            raise ProviderError("Versão inválida do Ollama.")
        return version

    def list_models(self, *, timeout=None) -> list[str]:
        return self._names("/api/tags", timeout=timeout)

    def _names(self, path, *, timeout=None):
        result = self._request(path) if timeout is None else self._request(path, timeout=timeout)
        models = result.get("models")
        if not isinstance(models, list) or any(not isinstance(m, dict) or not isinstance(m.get("name"), str) for m in models):
            raise ProviderError("Lista de modelos inválida.")
        return [m["name"] for m in models]

    def unload(self, model: Model) -> None:
        try:
            self._request("/api/chat", {"model": model.name, "messages": [], "keep_alive": 0, "stream": False})
        except ProviderHTTPError as exc:
            if exc.status != 404:
                raise

    def model_info(self, model):
        data = self._request("/api/show", {"model": model})
        result = data.get("capabilities", [])
        if not isinstance(result, list) or any(not isinstance(item, str) for item in result):
            raise ProviderError("Capacidades do modelo inválidas.")
        mapping = {"completion": "chat", "tools": "tools", "vision": "vision", "thinking": "thinking", "embedding": "embedding"}
        details = data.get("model_info")
        key = details.get("general.architecture") if isinstance(details, dict) else None
        window = details.get(f"{key}.context_length") if isinstance(key, str) else None
        return {"capabilities": {internal: external in result for external, internal in mapping.items()} if result else {},
                "context_limit": window if type(window) is int and window > 0 else None}

    def chat(self, model: Model, messages: list[dict], tools: list[dict], *, timeout=None) -> ChatResponse:
        options = {"temperature": model.temperature, "num_ctx": model.context_size, "num_predict": model.max_output_tokens}
        payload = {"model": model.name, "messages": [{k: v for k, v in message.items() if k != "tool_call_id"} for message in messages], "tools": function_tools(tools), "stream": False,
                   "options": options, "keep_alive": model.keep_alive, "think": model.think}
        result = self._request("/api/chat", payload) if timeout is None else self._request("/api/chat", payload, timeout=timeout)
        message = result.get("message")
        if result.get("done") is not True or not isinstance(message, dict) or message.get("role") != "assistant":
            raise ProviderError("Resposta de chat incompleta ou inválida.")
        calls = message.get("tool_calls", [])
        if (not isinstance(calls, list) or any(not _valid_call(call) for call in calls)
                or not isinstance(message.get("content", ""), str)
                or ("content" not in message and not calls)):
            raise ProviderError("Mensagem ou chamada de ferramenta inválida.")
        message = {"role": "assistant", "content": message.get("content", "")}
        if calls:
            message["tool_calls"] = [
                {"function": {key: call["function"][key] for key in ("name", "arguments")},
                 **({"id": call["id"]} if isinstance(call.get("id"), str) and call["id"] else {})} for call in calls
            ]
        try:
            json.dumps(message, ensure_ascii=False, allow_nan=False).encode()
        except (ValueError, RecursionError) as exc:
            raise ProviderError("Mensagem do Ollama contém valores inválidos.") from exc
        metrics = {internal: result[key] for key, internal in METRICS.items() if type(result.get(key)) is int and 0 <= result[key] < 2**63}
        reason = result.get("done_reason")
        return ChatResponse(message, metrics, reason if isinstance(reason, str) else "")


def _valid_call(call: object) -> bool:
    if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
        return False
    function = call["function"]
    return bool(isinstance(function.get("name"), str) and function["name"] and isinstance(function.get("arguments"), dict))
