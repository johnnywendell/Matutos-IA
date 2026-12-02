import re
from urllib.parse import urlsplit

from core.exceptions import ProviderError, ProviderHTTPError
from .ollama import OllamaProvider
from .openai_compatible import OpenAICompatibleProvider

ADAPTERS = {"ollama": OllamaProvider, "openai_compatible": OpenAICompatibleProvider}


class Providers:
    def __init__(self, config):
        self.default = config["default"]
        self.instances, self.discovery, self.observed, self.verified = {}, {}, {}, {}
        for name, options in config["providers"].items():
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name):
                raise ValueError("Identificador de provedor inválido.")
            flags = {key: options.get(key, default) for key, default in
                     {"enabled": True, "auto_discover": True, "allow_remote": False}.items()}
            if any(type(value) is not bool for value in flags.values()):
                raise ValueError(f"Opção booleana inválida no provedor {name}.")
            if set(options) - {"type", "endpoint", "timeout_seconds", "api_key_env", *flags}:
                raise ValueError(f"Campo desconhecido no provedor {name}.")
            adapter = ADAPTERS[options["type"]]
            endpoint = options["endpoint"]
            if adapter is OllamaProvider and urlsplit(endpoint).path not in ("", "/"):
                raise ValueError("O endpoint nativo exige a raiz do servidor.")
            client = adapter(endpoint, options.get("timeout_seconds", 120),
                             allow_remote=flags["allow_remote"], api_key_env=options.get("api_key_env"))
            if flags["enabled"]:
                self.instances[name] = client
                self.discovery[name] = flags["auto_discover"]
        if (self.default is not None or self.instances) and self.default not in self.instances:
            raise ValueError("Provedor padrão ausente ou desabilitado.")

    @property
    def local_ports(self):
        return {client.port or (443 if client.scheme == "https" else 80) for client in self.instances.values() if client.local}

    def get(self, name):
        if name not in self.instances:
            raise ProviderError("Provedor desconhecido ou desabilitado.")
        return self.instances[name]

    def model_info(self, model):
        client = self.get(model.provider)
        if model.identity not in self.observed:
            try:
                self.observed[model.identity] = client.model_info(model.name) if hasattr(client, "model_info") else {}
            except ProviderHTTPError as exc:
                if exc.status not in {404, 405, 501}:
                    raise
                self.observed[model.identity] = {}
        return self.observed[model.identity]

    def capabilities(self, model):
        info = self.model_info(model)
        return info.get("capabilities", {})

    def context_window(self, model):
        declared = self.model_info(model).get("context_limit")
        return min(model.context_size, declared) if declared and declared > 1 else model.context_size

    def supports(self, model, capability):
        if capability in model.capabilities:
            return model.capabilities[capability]
        return self.capabilities(model).get(capability) is True

    def tools_enabled(self, model):
        if model.tool_strategy == "chat_only":
            return False
        allowed = self.supports(model, "tools")
        if not allowed and model.tool_strategy == "native":
            raise ProviderError("Ferramentas nativas indisponíveis. Configure auto ou chat_only.")
        return allowed

    def unload(self, model):
        client = self.get(model.provider)
        if hasattr(client, "unload"):
            client.unload(model)
            return True
        return False

    def chat(self, model, messages, tools, *, timeout=None):
        client = self.get(model.provider)
        if model.think and not self.supports(model, "thinking"):
            raise ProviderError("Thinking não está disponível no modelo ativo.")
        result = client.chat(model, messages, tools, timeout=timeout)
        checks = self.verified.setdefault(model.identity, {})
        if result.message.get("content", "").strip():
            checks["chat"] = True
        if result.message.get("tool_calls") and tools:
            checks["tools"] = True
        if any(message.get("images") for message in messages):
            checks["image_request_accepted"] = True
        return result
