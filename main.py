import json
import sys
from pathlib import Path

from core.agent import Agent
from core.context import Context
from core.exceptions import AssistenteError
from core.logger import configure
from core.ollama_client import Model, OllamaClient
from core.permissions import Permissions
from core.tool_registry import ToolRegistry
from interfaces.cli import CLI, confirm, notify
from tools.desktop import desktop_tools
from tools.system import SYSTEM_TOOL
from tools.terminal import terminal_tool

ROOT = Path(__file__).resolve().parent


def read_config(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def build_cli() -> CLI:
    settings = read_config("config/settings.json")
    config = read_config("config/models.json")
    profile = read_config("agents/personal/config.json")
    models = {alias: Model(**values) for alias, values in config["models"].items()}
    default = config["default"]
    if default not in models:
        raise ValueError("Modelo padrão desconhecido.")
    for name, maximum in {"max_tool_iterations": 100, "max_context_bytes": 1048576,
                          "command_timeout": 120, "command_output_bytes": 65536}.items():
        if type(settings[name]) is not int or not 0 < settings[name] <= maximum:
            raise ValueError(f"Configuração inválida em {name}.")
    client = OllamaClient(settings["ollama_url"], settings["request_timeout"])
    registry = ToolRegistry()
    terminal = terminal_tool(settings["command_timeout"], settings["command_output_bytes"])
    for tool in [SYSTEM_TOOL, *desktop_tools(settings["applications"]), terminal]:
        registry.register(tool)
    allowed = set(profile["tools"])
    for name in allowed | profile["permissions"].keys():
        registry.get(name)
    permissions = Permissions(profile["permissions"], confirm)
    prompt = (ROOT / "agents/personal/system_prompt.md").read_text(encoding="utf-8")
    context = Context(prompt, settings["max_context_bytes"])
    configure(ROOT / "logs/runtime.log", settings["diagnostic"])
    agent = Agent(client, registry, permissions, context, allowed, settings["max_tool_iterations"], notify)
    return CLI(agent, models, default)


def main() -> int:
    try:
        cli = build_cli()
    except (ValueError, KeyError, TypeError, OSError, AssistenteError) as exc:
        print(f"Erro de configuração ({type(exc).__name__}). Confira os arquivos do projeto.", file=sys.stderr)
        return 1
    cli.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
