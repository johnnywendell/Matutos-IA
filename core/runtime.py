"""Composição local dos serviços do Harness, sem dependência da CLI."""
from collections.abc import Callable
from functools import lru_cache
from typing import NamedTuple
from core.paths import CODE, RuntimePaths

from core.agent import Agent
from core.context import Context
from core.exceptions import AssistenteError, ToolError
from core.interaction import CURRENT_INTERACTION
from core.permissions import NATIVE_NETWORK_NOTICE, Permissions, Risk
from core.logger import configure
from core.config_io import read_object
from core.configuration import Configuration
from core.session import SessionManager
from core.summarizer import Summarizer
from core.tool_registry import ToolRegistry
from internet.service import WebService
from memory.manager import MemoryManager
from storage.database import Database
from storage.memory_repository import MemoryRepository
from tools.desktop import desktop_tools
from tools.memory import history_tool, memory_tools
from tools.system import system_tool
from environment.detection import Environment
from environment.browser import browser_availability
from core.process import SYSTEM_PATH
from shutil import which
from tools.terminal import COMMANDS, terminal_tool
from tools.web import WebSelection, tools_for

ROOT = CODE


def read_config(path: str) -> dict:
    return read_object(ROOT / path)


class Runtime(NamedTuple):
    agent: Agent
    web: WebService
    environment: Environment
    browser_state: Callable[[bool], tuple[bool | None, str]]
    memory: MemoryManager | None
    config: Configuration
    default_model: str | None


def build_harness(options=None, *, configuration=None, agent_id=None, inspect=False, allow_unconfigured=False):
    config = configuration or Configuration(RuntimePaths.select("development", root=ROOT), read_config)
    settings = config.settings
    agent_id = agent_id or getattr(options, "agent", None) or config.default
    if agent_id not in config.agents:
        raise AssistenteError("Agente desconhecido. Consulte /agents.")
    profile = config.agents[agent_id]
    client, models = config.providers, config.models
    model = config.models.select(options.model) if getattr(options, "model", None) else config.model_for(profile, optional=inspect or allow_unconfigured)
    default = model.identity if model else None
    environment = Environment(config.system)
    web = memory = service = None

    @lru_cache(maxsize=4)
    def browser_binary(headless, generation):
        return browser_availability(web.browser, headless)

    def browser_state(headless):
        if not headless:
            state = environment.desktop()["estado"]
            if state != "ok":
                available = None if state in {"desconhecido", "desabilitado"} else False
                return available, f"sessão gráfica: {state}"
        environment.expire()
        return browser_binary(headless, environment.generation)

    def runtime(tool):
        environment.expire()
        if tool.category in {"memória", "histórico"}:
            if inspect:
                return {"disponivel": True, "instalada": True, "somente_diagnostico": True,
                        "verificacao": "validação do SQLite na abertura de uma sessão persistente"}
            available = bool(service if tool.category == "histórico" else
                             memory and (tool.name == "consultar_memorias" or memory.writable))
            return {"disponivel": available, "instalada": True,
                    "motivo": None if available else "requer armazenamento disponível no modo atual"}
        if tool.category == "desktop":
            desktop = environment.desktop()["estado"]
            if not environment.options["applications"] or desktop == "desabilitado":
                return {"disponivel": None, "configurada": False, "motivo": "detecção de desktop ou aplicativos desabilitada"}
            if desktop != "ok":
                return {"disponivel": None if desktop == "desconhecido" else False, "motivo": f"sessão gráfica: {desktop}"}
            roles = {"abrir_pasta": "file_manager", "abrir_site": "browser"}
            if tool.name in roles:
                argv, reason = environment.apps.resolve(roles[tool.name])
                return {"disponivel": bool(argv), "motivo": reason}
            if tool.name == "abrir_arquivo" and not environment.dependencies()["xdg-mime"]:
                return {"disponivel": False, "motivo": "xdg-mime ausente"}
            keys = tool.schema["properties"].get("app", {}).get("enum", ("text_editor", "image_viewer", "pdf_viewer"))
            return {"disponivel": any(environment.apps.resolve(key)[0] for key in keys) or
                    tool.name == "abrir_arquivo" and bool(environment.apps.opener()) and
                    any(environment.apps.settings.get(key, "auto") == "auto" for key in keys)}
        if tool.category == "terminal":
            return {"disponivel": any(which(argv[0], path=SYSTEM_PATH) for argv in COMMANDS)}
        if tool.name == "ler_pdf" and not environment.modules()["pymupdf"]:
            return {"disponivel": False, "instalada": False, "motivo": "PyMuPDF ausente. Instale o extra pdf."}
        if tool.category in {"browser", "vision"}:
            available, reason = browser_state(web.browser.headless)
            return {"disponivel": available, "motivo": reason, "configurada": True,
                    "instalada": environment.modules()["playwright"],
                    "aceite_rede_nativa": web.browser.enabled, "ativa_na_sessao": web.enabled}
        if tool.category.startswith("web_") or tool.category == "documents":
            modules = environment.modules()
            if tool.name in {"ler_pagina", "pesquisar_aprofundado"} and not modules["bs4"]:
                return {"disponivel": False, "instalada": False, "motivo": "Instale o extra internet para leitura de HTML.",
                        "ativa_na_sessao": web.enabled}
            if tool.category == "web_search" and not web.config["providers"]:
                return {"disponivel": False, "motivo": "Configure um provedor de pesquisa em Internet e navegador.",
                        "ativa_na_sessao": web.enabled}
            if tool.category == "web_search" and web.config["providers"] == ["ddgs"] and not modules["ddgs"]:
                return {"disponivel": False, "instalada": False, "motivo": "DDGS ausente. Instale o extra internet ou configure outro provedor.",
                        "ativa_na_sessao": web.enabled}
            return {"disponivel": True, "ativa_na_sessao": web.enabled}
        return {"disponivel": True}

    def approve_native(args):
        turn = CURRENT_INTERACTION.get()
        if not turn or not turn.confirm:
            raise ToolError("Aceite da rede nativa pendente. Use uma interface interativa.", state="autorizacao_pendente")
        from core.config_management import require_revision
        from core.installation import fingerprint

        def verify_revision(revision):
            try:
                require_revision(config.paths, revision)
            except AssistenteError as exc:
                raise ToolError(str(exc), state="autorizacao_pendente") from exc

        revision = fingerprint(config.paths.config)
        if "browser.native_network" in turn.refused or not turn.authorize(
                "navegador", {**args, "escopo": NATIVE_NETWORK_NOTICE}, "browser.native_network", Risk.WEB):
            turn.refused.add("browser.native_network")
            raise ToolError("Aceite da rede nativa recusado. Operação encerrada.", state="recusada")
        def grant():
            verify_revision(revision)
            web.browser.native_session = True

            def revoke_if_inactive():
                if web.browser.context is None:
                    web.browser.native_session = False

            return revoke_if_inactive

        verify_revision(revision)
        permissions.reload()
        return grant

    permissions = Permissions(profile.get("permissions", {}), path=config.permission_path)
    registry = ToolRegistry(config.available, runtime, skill_enabled=config.skill_enabled,
                            agent_allowed=set(), permissions=permissions, agent_id=agent_id, approve_native=approve_native)
    terminal = terminal_tool(settings["command_timeout"], settings["command_output_bytes"])
    initial_tools = [system_tool(environment), *desktop_tools(environment), terminal]
    temporary = options is None or bool(getattr(options, "temporary", False))
    data_path = config.paths.database(settings)
    if options is not None and not inspect and (not temporary or getattr(options, "read_memories", False)):
        if not temporary or data_path.exists():
            database = Database(data_path, readonly=temporary)
            memory = MemoryManager(MemoryRepository(database, agent_id), writable=not temporary)
            if not temporary:
                service = SessionManager(database, agent_id, memory)

    def register(tools, field):
        allowed = set()
        for tool in tools:
            registry.register(tool)
            if config.enabled(profile, tool, field):
                registry.agent_allowed.add(tool.name)
                allowed.add(tool.name)
        return allowed

    allowed = register(initial_tools, "tools")
    persistent = register([*memory_tools(memory), history_tool(service)], "persistent_tools")
    allowed |= {name for name in persistent if runtime(registry.get(name))["disponivel"]}
    context = Context(config.prompts[agent_id], min(settings["max_context_bytes"], profile.get("context_bytes", settings["max_context_bytes"])), config.ratio)
    if not temporary and not inspect:
        configure(config.paths.logs / "runtime.log", settings["diagnostic"])
    agent = Agent(client, registry, permissions, context, allowed, settings["max_tool_iterations"])
    agent.identity = agent_id
    agent.temporary = temporary
    agent.sessions = service
    agent.summarizer = Summarizer(config.threshold)
    if memory and profile.get("retrieve_memory", True) and "consultar_memorias" in allowed:
        reader = registry.get("consultar_memorias")
        agent.memory_lookup = lambda text: memory.retrieve(text) if registry.available(reader) else []
    web = WebService(config.internet, config.paths, client, models, service, permissions, temporary=temporary)
    selector = WebSelection(web, registry, allowed, ())
    extra_names = register(tools_for(web, selector), "web_tools")
    selector.extra = frozenset(extra_names)
    agent.allowed = frozenset(allowed | selector.extra)
    agent.selection = selector
    return Runtime(agent, web, environment, browser_state, memory, config, default)
