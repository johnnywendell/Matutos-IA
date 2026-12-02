import re
from dataclasses import replace

from .paths import RuntimePaths
from .config_io import read_object
from .permissions import Policy, TOOLS, load_policies
from .models import Models, generation_settings
from providers.registry import Providers
from environment.applications import system_config

from .skills import CATEGORY_SKILLS, SKILLS

GROUPS = CATEGORY_SKILLS.keys()


class Configuration:
    def __init__(self, paths, read=None):
        self.paths = paths if isinstance(paths, RuntimePaths) else RuntimePaths.select("development", root=paths)
        read = read or (lambda name: read_object(self.paths.config / name.removeprefix("config/")))
        self.settings = settings = read("config/settings.json")
        allowed_settings = {"max_tool_iterations", "max_context_bytes", "command_timeout", "command_output_bytes",
                            "context_bytes_per_token", "summary_threshold_bytes", "database_path", "diagnostic",
                            "applications", "ollama_url", "request_timeout", "schema_version"}
        self.schema = settings.get("schema_version", 0)
        if type(self.schema) is not int or self.schema not in (0, 1):
            raise ValueError("Versão de esquema incompatível.")
        if set(settings) - allowed_settings or type(settings.get("diagnostic")) is not bool:
            raise ValueError("Campos inválidos em settings.json.")
        if not isinstance(settings.get("database_path", "data/assistant.db"), str):
            raise ValueError("Caminho de banco inválido.")
        self.paths.database(settings)
        self.system = system_config(read("config/system.json"), settings.get("applications"))
        self.permission_path = self.paths.config / "permissions.json"
        load_policies(self.permission_path)
        for name, maximum in {"max_tool_iterations": 100, "max_context_bytes": 1048576,
                              "command_timeout": 120, "command_output_bytes": 65536}.items():
            if type(settings[name]) is not int or not 0 < settings[name] <= maximum:
                raise ValueError(f"Configuração inválida em {name}.")
        self.ratio = settings.get("context_bytes_per_token", 2)
        self.threshold = settings.get("summary_threshold_bytes", 5000)
        if type(self.ratio) not in (int, float) or not 1 <= self.ratio <= 3:
            raise ValueError("Estimativa de contexto inválida.")
        if type(self.threshold) is not int or not 256 <= self.threshold <= 1048576:
            raise ValueError("Limite de sumarização inválido.")
        provider_config = read("config/providers.json")
        if "ollama_url" in settings or "request_timeout" in settings:
            native = provider_config["providers"][provider_config["default"]]
            if native["type"] != "ollama":
                raise ValueError("Migre a URL e o timeout antigos para providers.json.")
            for old, new in (("ollama_url", "endpoint"), ("request_timeout", "timeout_seconds")):
                if old in settings:
                    native[new] = settings[old]
        self.providers = Providers(provider_config)
        self.models = Models(read("config/models.json"), self.providers)
        self.internet = read("config/internet.json")
        from internet.service import validate_config
        validate_config(self.internet, self.models)
        from internet.security import NetworkPolicy
        if any(port in self.providers.local_ports for _, _, port in NetworkPolicy(self.internet["local_test_origins"]).local):
            raise ValueError("Uma porta de inferência não é permitida nas origens de teste web.")
        read("config/sites.json")
        config = read("config/agents.json")
        if set(config) != {"agents", "default"} or not isinstance(config["agents"], dict):
            raise ValueError("Campos inválidos em agents.json.")
        self.agents, self.default = config["agents"], config["default"]
        if self.default not in self.agents:
            raise ValueError("Perfil padrão desconhecido.")
        self.prompts = {}
        for name, profile in self.agents.items():
            self.validate_profile(name, profile)
        tools = read("config/tools.json")
        self.skills = tools.get("skills", {})
        self.groups, self.disabled = tools.get("groups", {}), tools.get("disabled_tools", [])
        if (set(tools) - {"groups", "skills", "disabled_tools"} or not isinstance(self.skills, dict)
                or any(key not in SKILLS or type(value) is not bool for key, value in self.skills.items()) or not isinstance(self.groups, dict)
                or any(key not in GROUPS or type(value) is not bool for key, value in self.groups.items())
                or not isinstance(self.disabled, list)
                or any(not isinstance(name, str) or name not in TOOLS and name != "pesquisar_no_site" for name in self.disabled)):
            raise ValueError("Configuração inválida em tools.json.")

    def validate_profile(self, name, profile):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name):
            raise ValueError("Identificador de agente inválido.")
        if set(profile) - {"name", "description", "prompt_file", "model", "model_role", "tools", "persistent_tools",
                           "web_tools", "tool_groups", "enabled_skills", "disabled_tools", "permissions", "retrieve_memory", "context_bytes", "generation"}:
            raise ValueError(f"Campo desconhecido no agente {name}.")
        if not isinstance(profile.get("name"), str) or not profile["name"]:
            raise ValueError(f"Nome ausente no agente {name}.")
        for key in ("tools", "persistent_tools", "web_tools", "tool_groups", "enabled_skills", "disabled_tools"):
            values = profile.get(key, [])
            valid = {"tool_groups": GROUPS, "enabled_skills": SKILLS}.get(key, TOOLS.keys() | {"pesquisar_no_site"})
            if not isinstance(values, list) or any(not isinstance(value, str) or value not in valid for value in values):
                raise ValueError(f"Lista inválida no agente {name}: {key}.")
        permissions = profile.get("permissions", {})
        if not isinstance(permissions, dict) or any(key not in TOOLS and key != "pesquisar_no_site" or value not in tuple(Policy)
                                                   for key, value in permissions.items()):
            raise ValueError(f"Política inválida no agente {name}.")
        if type(profile.get("retrieve_memory", True)) is not bool:
            raise ValueError(f"Opção retrieve_memory inválida no agente {name}.")
        if type(profile.get("context_bytes", 512)) is not int or not 512 <= profile.get("context_bytes", 512) <= 1048576:
            raise ValueError(f"Opção context_bytes inválida no agente {name}.")
        model = self.model_for(profile, optional=True)
        self.apply_generation(profile, model)
        path = self.paths.prompt(profile["prompt_file"])
        self.prompts[name] = path.read_text(encoding="utf-8")

    def model_for(self, profile, *, optional=False):
        if "model" in profile and "model_role" in profile:
            raise ValueError("Escolha model ou model_role no perfil.")
        if "model" in profile:
            return self.models.select(profile["model"])
        role = profile.get("model_role", "default")
        if optional and role == "default" and not self.models.roles.get(role):
            return None
        return self.models.role(role)

    @staticmethod
    def apply_generation(profile, model):
        values = generation_settings(profile.get("generation", {}))
        if set(values) - {"temperature", "context_size", "max_output_tokens", "think", "keep_alive", "context_budget"}:
            raise ValueError("O perfil de agente contém ajustes de geração inválidos.")
        return replace(model, **values) if model is not None else None

    def skill_enabled(self, identity):
        return self.skills.get(identity, True)

    def available(self, tool):
        return self.groups.get(tool.category, True) and tool.name not in self.disabled

    def enabled(self, profile, tool, field):
        if tool.name in profile.get("disabled_tools", ()):
            return False
        if "enabled_skills" in profile and tool.skill_id not in profile["enabled_skills"]:
            return False
        selectors = ("tool_groups", "tools", "persistent_tools", "web_tools")
        if "enabled_skills" in profile and not any(key in profile for key in selectors):
            return True
        return tool.category in profile.get("tool_groups", ()) or tool.name in profile.get(field, ())

    def set_skill(self, identity, enabled):
        from .installation import apply_config, fingerprint, stage_config, update_json

        if identity not in SKILLS or type(enabled) is not bool:
            raise ValueError("Skill ou estado inválido.")
        original = fingerprint(self.paths.config)
        with stage_config(self.paths, self.paths.config) as staged:
            if fingerprint(staged.config) != original:
                raise ValueError("A configuração mudou durante a cópia. Tente novamente.")
            tools = read_object(staged.config / "tools.json")
            tools.setdefault("skills", {})[identity] = enabled
            update_json(staged.config, "tools", tools)
            backup = apply_config(self.paths, staged, original)
        self.skills = tools["skills"]
        return backup
