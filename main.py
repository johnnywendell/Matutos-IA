import argparse
import sys
from pathlib import Path

from core.agent import Agent
from core.context import Context
from core.exceptions import AssistenteError
from core.logger import configure
from core.config_io import read_object
from core.configuration import Configuration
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
    return read_object(ROOT / path)


def build_cli(options=None, *, configuration=None, agent_id=None):
    config = configuration or Configuration(ROOT, read_config)
    settings = config.settings
    agent_id = agent_id or getattr(options, "agent", None) or config.default
    if agent_id not in config.agents:
        raise AssistenteError("Agente desconhecido. Consulte /agents.")
    profile = config.agents[agent_id]
    client, models = config.providers, config.models
    default = config.model_for(profile).identity
    registry = ToolRegistry(config.available)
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
            memory = MemoryManager(MemoryRepository(database, agent_id), writable=not temporary)
            if not temporary:
                service = SessionManager(database, agent_id, memory)
    allowed = {tool.name for tool in initial_tools if config.enabled(profile, tool, "tools")}
    if memory:
        extra = memory_tools(memory)
        if service:
            extra.append(history_tool(service))
        for tool in extra:
            registry.register(tool)
            if config.enabled(profile, tool, "persistent_tools"):
                allowed.add(tool.name)
    permissions = Permissions(profile.get("permissions", {}), confirm, config.permission_path)
    context = Context(config.prompts[agent_id], min(settings["max_context_bytes"], profile.get("context_bytes", settings["max_context_bytes"])), config.ratio)
    if not temporary:
        configure(ROOT / "logs/runtime.log", settings["diagnostic"])
    agent = Agent(client, registry, permissions, context, allowed, settings["max_tool_iterations"], notify)
    if options is None:
        return CLI(agent, models, default)
    agent.sessions = service
    agent.summarizer = Summarizer(config.threshold)
    agent.memory_lookup = memory.retrieve if memory and profile.get("retrieve_memory", True) and "consultar_memorias" in allowed else None
    web = WebService(config.internet, ROOT, client, models, service, permissions, temporary=temporary)
    selector = WebSelection(web, registry, allowed, ())
    extra_names = set()
    for tool in tools_for(web, selector):
        registry.register(tool)
        if config.enabled(profile, tool, "web_tools"):
            extra_names.add(tool.name)
    selector.extra = frozenset(extra_names)
    agent.allowed = frozenset(allowed | selector.extra)
    agent.selection = selector
    cli = WebCLI(agent, models, default, service, memory)
    cli.web = web
    cli.configuration, cli.agent_id = config, agent_id
    cli.generation = lambda model: config.apply_generation(profile, model)
    cli.load_config = lambda: Configuration(ROOT, read_config)
    cli.rebuild = lambda candidate, alias: build_cli(
        argparse.Namespace(temporary=options.temporary, read_memories=options.read_memories,
                           model=None if service else alias, resume=service.active if service else None),
        configuration=candidate, agent_id=agent_id)
    cli.switch_agent = lambda name: build_cli(
        argparse.Namespace(temporary=options.temporary, read_memories=options.read_memories, model=None, resume=None),
        configuration=config, agent_id=name)
    cli.start(options.model, options.resume)
    return cli


def main() -> int:
    parser = argparse.ArgumentParser(description="Harness de IA para Linux")
    parser.add_argument("--model", metavar="MODELO")
    parser.add_argument("--agent", metavar="PERFIL")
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
        print(f"Erro de configuração ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1
    cli.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
