import base64
import binascii
import json
from urllib.parse import quote

from core.exceptions import ProviderError
from core.inference import ChatResponse
from .http import JSONEndpoint, function_tools, _invalid_json_constant


class OpenAICompatibleProvider(JSONEndpoint):
    def health(self):
        self.list_models()
        return "Endpoint de modelos disponível"

    def list_models(self, *, timeout=None):
        data = (self._request("/models") if timeout is None else self._request("/models", timeout=timeout)).get("data")
        if not isinstance(data, list) or any(not isinstance(item, dict) or not isinstance(item.get("id"), str) for item in data):
            raise ProviderError("Lista de modelos inválida.")
        return [item["id"] for item in data]

    def model_info(self, model):
        data = self._request("/models/" + quote(model, safe=""))
        return {"id": data.get("id")}

    def chat(self, model, messages, tools, *, timeout=None):
        if model.think:
            raise ProviderError("Este adaptador não oferece controle de thinking.")
        payload = {"model": model.name, "messages": self.encode_messages(messages), "stream": False,
                   "temperature": model.temperature, "max_tokens": model.max_output_tokens}
        if tools:
            payload["tools"] = function_tools(tools)
        result = self._request("/chat/completions", payload, timeout=timeout)
        try:
            choice = result["choices"][0]
            reply = choice["message"]
            calls = reply.get("tool_calls") or []
            content = reply.get("content")
            if reply["role"] != "assistant" or not isinstance(calls, list) or (
                    not isinstance(content, str) and not (content is None and calls)):
                raise ValueError
            message = {"role": "assistant", "content": content or ""}
            if calls:
                message["tool_calls"] = [self.decode_call(call) for call in calls]
                if len({call["id"] for call in message["tool_calls"]}) != len(calls):
                    raise ValueError
            json.dumps(message, ensure_ascii=False, allow_nan=False).encode()
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError) as exc:
            raise ProviderError("Resposta incompatível com Chat Completions.") from exc
        usage = result.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        metrics = {internal: usage[key] for key, internal in (("prompt_tokens", "prompt_tokens"), ("completion_tokens", "output_tokens"))
                   if type(usage.get(key)) is int and 0 <= usage[key] < 2**63}
        reason = choice.get("finish_reason")
        return ChatResponse(message, metrics, reason if isinstance(reason, str) else "")

    @staticmethod
    def decode_call(call):
        function = call["function"]
        arguments = json.loads(function["arguments"], parse_constant=_invalid_json_constant)
        if (call["type"] != "function" or not isinstance(call["id"], str) or not call["id"]
                or not isinstance(function["name"], str) or not function["name"] or not isinstance(arguments, dict)):
            raise ValueError
        return {"id": call["id"], "function": {"name": function["name"], "arguments": arguments}}

    @staticmethod
    def encode_messages(messages):
        encoded, pending = [], []
        for message in messages:
            role, content = message["role"], message.get("content", "")
            item = {"role": role, "content": content}
            if message.get("images"):
                item["content"] = [{"type": "text", "text": content}, *(
                    {"type": "image_url", "image_url": {"url": image_url(image)}} for image in message["images"])]
            if message.get("tool_calls"):
                pending.clear()
                item["tool_calls"] = []
                for index, call in enumerate(message["tool_calls"]):
                    identifier = call.get("id") or f"call_history_{len(encoded)}_{index}"
                    pending.append(identifier)
                    function = call["function"]
                    item["tool_calls"].append({"id": identifier, "type": "function", "function": {
                        "name": function["name"], "arguments": json.dumps(function["arguments"], ensure_ascii=False)}})
            if role == "tool":
                inferred = pending.pop(0) if pending else None
                item["tool_call_id"] = message.get("tool_call_id") or inferred
                if not inferred or item["tool_call_id"] != inferred:
                    raise ProviderError("Resultado de ferramenta sem chamada correspondente.")
            encoded.append(item)
        return encoded


def image_url(image):
    try:
        header = base64.b64decode(image[:16], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ProviderError("Imagem de inferência inválida.") from exc
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "png"
    elif header.startswith(b"\xff\xd8\xff"):
        mime = "jpeg"
    elif header.startswith(b"RIFF") and header[8:] == b"WEBP":
        mime = "webp"
    else:
        raise ProviderError("Formato de imagem de inferência desconhecido.")
    return f"data:image/{mime};base64,{image}"
