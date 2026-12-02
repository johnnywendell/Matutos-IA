"""Edição validada e publicação de configurações compartilhadas."""
from .config_io import read_object
from .configuration import Configuration
from .exceptions import AssistenteError
from .installation import CONFIG_FILES, apply_config, fingerprint, stage_config, update_json, write_file
from .permissions import OPERATIONS, Policy


def require_revision(paths, original):
    if fingerprint(paths.config) != original:
        raise AssistenteError("A configuração mudou em outra instância. Atualize a página e revise a alteração.")


def read_documents(paths, names):
    original = fingerprint(paths.config)
    values = {name: read_object(paths.config / f"{name}.json") for name in names}
    require_revision(paths, original)
    return original, values


def publish(paths, original, documents, *, prompts=None):
    require_revision(paths, original)
    with stage_config(paths, paths.config) as staged:
        require_revision(staged, original)
        for name, values in documents.items():
            filename = f"{name}.json"
            if filename not in CONFIG_FILES or not isinstance(values, dict):
                raise ValueError("Documento de configuração inválido.")
            if not (staged.config / filename).exists():
                write_file(staged.config / filename, b"{}")
            update_json(staged.config, name, values)
        for name, content in (prompts or {}).items():
            path = staged.prompt(name)
            if not path.is_relative_to(staged.config / "prompts") or not path.is_file() or not content.strip():
                raise ValueError("A edição exige um arquivo de instruções existente em prompts/.")
            path.unlink()
            write_file(path, content.encode())
        candidate = Configuration(staged)
        if "voice" in documents:
            from voice.settings import VoiceSettings
            VoiceSettings.load(staged)
        if "gui" in documents:
            from interfaces.gui.preferences import Preferences
            Preferences.load(staged.config)
        backup = apply_config(paths, staged, original)
    return candidate, backup


def set_policies(current, changes):
    for operation, value in changes.items():
        if operation not in OPERATIONS:
            raise ValueError("Operação de autorização desconhecida.")
        section, key = operation.split(".", 1)
        group = current.setdefault(section, {})
        if value is None:
            group.pop(key, None)
        else:
            group[key] = Policy(value)
    return current


def set_tool_flags(current, changes, registry):
    disabled = set(current.get("disabled_tools", ()))
    for name, enabled in changes.items():
        registry.get(name)
        if type(enabled) is not bool:
            raise ValueError("Habilitação de ferramenta deve ser verdadeira ou falsa.")
        if enabled:
            disabled.discard(name)
        else:
            disabled.add(name)
    current["disabled_tools"] = sorted(disabled)
    return current

WEB_FIELDS = ("enabled", "providers", "region", "browser_engine", "browser_channel", "headless",
              "browser_binaries", "browser_locale", "browser_viewport", "browser_timeout", "persistent_profiles",
              "accept_native_network_risk")
WEB_GROUPS = ("browser", "documents", "vision", "web_discovery", "web_read", "web_report", "web_search")


def set_web_settings(documents, changes):
    if set(changes) - (set(WEB_FIELDS) | {"sites"} | {f"grupo.{group}" for group in WEB_GROUPS}):
        raise ValueError("Opção de administração web desconhecida.")
    internet = documents["internet"]
    tools = documents["tools"]
    for key, value in changes.items():
        if key == "sites":
            if not isinstance(value, dict):
                raise ValueError("O catálogo de sites deve ser um objeto JSON.")
            documents["sites"] = value
        elif key.startswith("grupo."):
            tools.setdefault("groups", {})[key.removeprefix("grupo.")] = value
        else:
            internet[key] = value
    return documents
