import argparse
import json
import sys
from pathlib import Path

from core.agent import Agent
from core.context import Context
from core.exceptions import AssistenteError
from core.logger import configure
from core.ollama_client import Model, OllamaClient
from core.permissions import Permissions
from core.session import SessionManager
from core.summarizer import Summarizer
from core.tool_registry import ToolRegistry
from interfaces.cli import CLI, confirm, notify
from interfaces.web_cli import WebCLI
from internet.service import WebService
from memory.manager import MemoryManager
from storage.database import Database
from storage.memory_repository import MemoryRepository
from tools.desktop import desktop_tools
from tools.memory import history_tool, memory_tools
from tools.system import SYSTEM_TOOL
from tools.terminal import terminal_tool
from tools.web import WebSelection, tools_for

ROOT = Path(__file__).resolve().parent


def read_config(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def build_cli(options=None) -> CLI:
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
    initial_tools = [SYSTEM_TOOL, *desktop_tools(settings["applications"]), terminal]
    for tool in initial_tools:
        registry.register(tool)
    service = memory = None
    temporary = options is not None and options.temporary
    data_path = ROOT / Path(settings.get("database_path", "data/assistant.db")).expanduser()
    if options is not None and (not temporary or options.read_memories):
        if not temporary or data_path.exists():
            database = Database(data_path, readonly=temporary)
            memory = MemoryManager(MemoryRepository(database, "personal"), writable=not temporary)
            if not temporary:
                service = SessionManager(database, "personal", memory)
    available = {tool.name for tool in initial_tools}
    if memory:
        extra = memory_tools(memory)
        if service:
            extra.append(history_tool(service))
        for tool in extra:
            registry.register(tool)
            available.add(tool.name)
    base_tools = set(profile["tools"])
    configured = base_tools | set(profile.get("persistent_tools", ()))
    web_names = set(profile.get("web_tools", ()))
    if base_tools - available or set(profile["permissions"]) - (configured | web_names):
        raise ValueError("O perfil referencia ferramentas inválidas.")
    allowed = base_tools
    if options is not None:
        allowed |= set(profile.get("persistent_tools", [])) & available
    overrides = {name: value for name, value in profile["permissions"].items() if name in available or options is not None and name in web_names}
    permissions = Permissions(overrides, confirm, ROOT / "config/permissions.json")
    prompt = (ROOT / "agents/personal/system_prompt.md").read_text(encoding="utf-8")
    ratio = settings.get("context_bytes_per_token", 2)
    if type(ratio) not in (int, float) or not 1 <= ratio <= 3:
        raise ValueError("Estimativa de contexto inválida.")
    threshold = settings.get("summary_threshold_bytes", 5000)
    if type(threshold) is not int or not 256 <= threshold <= 1048576:
        raise ValueError("Limite de sumarização inválido.")
    context = Context(prompt, settings["max_context_bytes"], ratio)
    if not temporary:
        configure(ROOT / "logs/runtime.log", settings["diagnostic"])
    agent = Agent(client, registry, permissions, context, allowed, settings["max_tool_iterations"], notify)
    if options is None:
        return CLI(agent, models, default)
    agent.sessions = service
    agent.summarizer = Summarizer(threshold)
    agent.memory_lookup = memory.retrieve if memory and "consultar_memorias" in allowed else None
    web = WebService(read_config("config/internet.json"), ROOT, client, models, service, permissions, temporary=temporary)
    selector = WebSelection(web, registry, allowed, profile.get("web_tools", ()))
    for tool in tools_for(web, selector):
        registry.register(tool)
    for name in selector.extra:
        registry.get(name)
    agent.allowed = frozenset(allowed | selector.extra)
    agent.selection = selector
    cli = WebCLI(agent, models, default, service, memory)
    cli.web = web
    cli.start(options.model, options.resume)
    return cli


def main() -> int:
    parser = argparse.ArgumentParser(description="Assistente local com Ollama")
    parser.add_argument("--model", metavar="ALIAS")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--resume", metavar="ID")
    group.add_argument("--temporary", action="store_true")
    parser.add_argument("--read-memories", action="store_true", help="Autoriza leitura de memórias em sessão temporária")
    options = parser.parse_args()
    if options.read_memories and not options.temporary:
        parser.error("--read-memories exige --temporary")
    if options.temporary:
        import logging
        logging.disable(logging.CRITICAL)
    try:
        cli = build_cli(options)
    except AssistenteError as exc:
        print(f"Erro ao iniciar: {exc}", file=sys.stderr)
        return 1
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f"Erro de configuração ({type(exc).__name__}). Confira os arquivos do projeto.", file=sys.stderr)
        return 1
    cli.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
