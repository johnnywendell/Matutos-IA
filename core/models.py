from collections.abc import Mapping

from .exceptions import AssistenteError, ProviderError
from .inference import Model

ROLES = {"default", "fast", "reasoning", "vision", "coding", "embedding"}
DEFAULTS = {"temperature": 0.2, "context_size": 8192, "max_output_tokens": 4096, "keep_alive": "2m", "think": False}


def generation_settings(values):
    keys = {"num_ctx": "context_size", "num_predict": "max_output_tokens", "thinking": "think"}
    result = {}
    for name, value in values.items():
        key = keys.get(name, name)
        if key in result:
            raise ValueError(f"Parâmetro de geração duplicado: {key}.")
        result[key] = value
    return result


class Models(Mapping):
    def __init__(self, config, providers):
        self.providers = providers
        if "models" in config:
            profiles = {f"{providers.default}/{options['name']}": {k: v for k, v in options.items() if k != "name"}
                        for options in config["models"].values()}
            aliases = {alias: f"{providers.default}/{options['name']}" for alias, options in config["models"].items()}
            config = {"profiles": profiles, "aliases": aliases, "roles": {"default": aliases[config["default"]]}}
        if set(config) - {"profiles", "aliases", "roles", "defaults"}:
            raise ValueError("Campo desconhecido em models.json.")
        self.defaults = {**DEFAULTS, **generation_settings(config.get("defaults", {}))}
        self.configured = {key: self.make(key, values) for key, values in config.get("profiles", {}).items()}
        self.discovered, self.installed = {}, {}
        self.aliases = config.get("aliases", {})
        self.roles = dict(config["roles"])
        if self.roles.keys() - ROLES or "default" not in self.roles or self.roles.get("embedding") is not None:
            raise ValueError("Defina roles.default e mantenha embedding reservado em models.json.")
        for key in self.roles.values():
            if key is not None and key not in self.configured:
                self.configured[key] = self.make(key, {})
        for alias, key in self.aliases.items():
            if not alias or "/" in alias:
                raise ValueError("Alias de modelo inválido.")
            if key not in self.configured:
                self.configured[key] = self.make(key, {})

    def make(self, key, options):
        instance, sep, name = key.partition("/")
        if not sep or not name or instance not in self.providers.instances:
            raise ValueError(f"Identidade de modelo inválida: {key}.")
        return Model(name, **{**self.defaults, **generation_settings(options)}, provider=instance)

    def refresh(self, *, timeout=None):
        errors = {}
        for instance, active in self.providers.discovery.items():
            if not active:
                continue
            try:
                provider = self.providers.get(instance)
                names = provider.list_models() if timeout is None else provider.list_models(timeout=timeout)
                keys = {f"{instance}/{name}" for name in names if name}
                discovered = {key: self.make(key, {}) for key in keys}
            except (ProviderError, ValueError) as exc:
                errors[instance] = str(exc)
                continue
            self.installed[instance] = keys
            self.discovered.update(discovered)
            self.providers.observed = {key: value for key, value in self.providers.observed.items()
                                       if not key.startswith(instance + "/")}
        return errors

    def select(self, identifier, *, legacy=False):
        try:
            model = self[identifier]
        except KeyError as exc:
            if legacy:
                if identifier.partition("/")[0] in self.providers.instances:
                    return self.make(identifier, {})
                if "/" not in identifier:
                    return self.make(f"{self.providers.default}/{identifier}", {})
            raise AssistenteError("Modelo desconhecido ou ambíguo. Consulte /models refresh.") from exc
        if not legacy and model.provider in self.installed and model.identity not in self.installed[model.provider]:
            raise AssistenteError("O modelo configurado não apareceu na descoberta do provedor.")
        return model

    def __getitem__(self, identifier):
        models = {**self.discovered, **self.configured}
        key = self.aliases.get(identifier, identifier)
        if key in models:
            return models[key]
        matches = [model for model in models.values() if model.name == identifier]
        available = [model for model in matches if model.provider not in self.installed or
                     model.identity in self.installed[model.provider]]
        if len(available) == 1:
            return available[0]
        if not available and len(matches) == 1:
            return matches[0]
        raise KeyError(identifier)

    def __iter__(self):
        return iter(dict.fromkeys([*self.configured, *sorted(self.discovered)]))

    def __len__(self):
        return len(set(self.configured) | self.discovered.keys())

    def __setitem__(self, identifier, model):
        self.configured[self[identifier].identity] = model

    def role(self, name):
        if not self.roles.get(name):
            raise AssistenteError("Responsabilidade sem modelo configurado.")
        return self.select(self.roles[name])
