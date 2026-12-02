import json
from time import monotonic
from core.version import version
from core.paths import CODE

from core.models import ROLES
from core.permissions import OPERATIONS
from core.exceptions import AssistenteError, ProviderError
from .session_cli import display

HELP = (
    "/providers  /provider info|health|loaded ID\n"
    "/models [refresh]  /model info [MODELO]  /model roles  /model role RESPONSABILIDADE [MODELO]\n"
    "/model benchmark MODELO  /model unload [MODELO]\n"
    "/agents  /agent ID  /agent info  /agent set JSON  /config [path|validate|reload]\n"
    "/doctor [details]  /system [info|hardware|desktop|capabilities|refresh|packages|audio]\n"
    "/apps [defaults|refresh]  /system package NOME\n"
    "/permissions [show OPERAÇÃO|set OPERAÇÃO allow|ask|deny|inherit]\n"
    "/skills [refresh]  /skill info|enable|disable ID  /web-config status|set JSON"
)


def tool_command(cli, action=None, identity=None):
    from core.config_management import publish, read_documents, set_tool_flags
    from .setup import yes

    config, registry = cli.configuration, cli.agent.registry
    if identity is not None:
        registry.get(identity)
    if action in {"enable", "disable"}:
        enabled = action == "enable"
        original, docs = read_documents(config.paths, ("tools",))
        before = identity not in docs["tools"].get("disabled_tools", ())
        if before != enabled:
            if not yes(f"Gravar alteração persistente para a ferramenta {identity}?"):
                return
            set_tool_flags(docs["tools"], {identity: enabled}, registry)
            candidate, backup = publish(config.paths, original, docs)
            config.skills, config.groups, config.disabled = candidate.skills, candidate.groups, candidate.disabled
            display({"backup": str(backup)})
    display({name: {**state, "skill": skill, "habilitada_individualmente": name not in config.disabled}
             for skill, group in registry.skills(details=True).items()
             for name, state in group["ferramentas"].items() if identity in (None, name)})


def web_settings(config, *, legacy_consent=False):
    from core.config_management import WEB_FIELDS, WEB_GROUPS

    return {**{key: config.internet.get(key, legacy_consent if key == "accept_native_network_risk" else None) for key in WEB_FIELDS},
            **{f"grupo.{group}": config.groups.get(group, True) for group in WEB_GROUPS}, "sites": config.sites}


def web_config(paths, config, argument, *, legacy_consent=False):
    from core.config_management import publish, read_documents, set_web_settings
    from core.permissions import NATIVE_NETWORK_NOTICE
    from .setup import yes

    if argument in {"", "status"}:
        display(web_settings(config, legacy_consent=legacy_consent))
    elif argument.startswith("set "):
        changes = json.loads(argument.removeprefix("set "))
        if not isinstance(changes, dict):
            raise ValueError("Forneça um objeto JSON com as opções a alterar.")
        original, documents = read_documents(paths, ("internet", "tools", "sites"))
        set_web_settings(documents, changes)
        if changes.get("accept_native_network_risk") is True:
            print(NATIVE_NETWORK_NOTICE)
            print("O aceite persistente se aplica às próximas sessões deste Harness até ser revogado.")
        if yes("Gravar configuração web persistente?"):
            _, backup = publish(paths, original, documents)
            display({"backup": str(backup), "ativacao": "Reinicie a interface ou use /config reload."})
    else:
        raise AssistenteError("Use web-config status ou web-config set com um objeto JSON.")


def web_diagnostic(agent, web, environment, browser_state):
    browser = web.browser
    return {
        "perfil_ativo": agent.identity,
        "web_na_sessao": web.enabled,
        "motor": browser.engine, "canal": browser.channel, "headless": browser.headless,
        "aceite_rede_nativa": ("legado_local" if web.legacy_native_consent else "persistente" if browser.native_configured else
                               "temporario" if browser.native_session else "pendente"),
        "modulos": {key: value for key, value in environment.modules().items()
                    if key in {"playwright", "ddgs", "bs4", "trafilatura", "pymupdf"}},
        "binario": browser_state(browser.headless),
        "verificacao": "A sondagem do binário não inicia o navegador. Use a operação Iniciar para verificar bibliotecas e sandbox.",
        "ferramentas": {name: state for name, state in agent.registry.capabilities(agent.allowed, agent.permissions).items()
                        if state["skill"] in {"browser", "documents", "internet"} or name == "abrir_site"},
        "permissoes_por_operacao": {op: agent.permissions.describe(op)["efetiva"] for op in sorted(OPERATIONS)
                                   if op.startswith(("browser.", "internet.", "documents.", "reports."))},
    }


def command(cli, verb, argument):
    config = cli.configuration
    providers, models = config.providers, config.models
    action, _, value = argument.partition(" ")
    if verb == "/web-config":
        web_config(config.paths, config, argument, legacy_consent=cli.web.legacy_native_consent)
        return True
    if verb in {"/doctor", "/system", "/apps"}:
        return environment_command(cli, verb, argument)
    if verb in {"/skills", "/skill"}:
        from core.skills import SKILLS
        from .setup import yes

        registry = cli.agent.registry
        if verb == "/skills" and argument in {"", "refresh"}:
            if action == "refresh":
                cli.environment.refresh()
            display(registry.skills())
        elif verb == "/skill" and action in {"info", "enable", "disable"} and value in SKILLS:
            if action != "info":
                enabled = action == "enable"
                if config.skill_enabled(value) != enabled:
                    if not yes(f"Gravar alteração persistente para a Skill {value}?"):
                        return True
                    backup = config.set_skill(value, enabled)
                    display({"backup": str(backup)})
            display({value: registry.skills(details=True)[value]})
        else:
            raise AssistenteError("Use /skills, /skills refresh ou /skill info|enable|disable ID.")
    elif verb == "/providers":
        display(list(providers.instances))
    elif verb == "/provider":
        client = providers.get(value)
        if action == "health":
            display(client.health())
        elif action == "loaded" and hasattr(client, "loaded"):
            display(client.loaded())
        elif action == "info":
            display({"id": value, "adaptador": type(client).__name__,
                     "descoberta": providers.discovery[value], "timeout_s": client.timeout,
                     "endpoint": f"{client.scheme}://{client.host}" + (f":{client.port}" if client.port else "") + client.prefix})
        else:
            raise AssistenteError("Operação indisponível neste provedor. Consulte /help.")
    elif verb == "/models":
        if action not in {"", "refresh"}:
            raise AssistenteError("Use /models ou /models refresh.")
        if action == "refresh":
            errors = models.refresh(timeout=4)
            if errors:
                display({"falhas_de_descoberta": errors})
        display({"ativo": getattr(cli, "alias", None), "aliases": models.aliases, "catálogo": {
            key: ("descoberto" if key in models.installed.get(models[key].provider, ()) else
                  "ausente" if models[key].provider in models.installed else "não consultado") for key in models}})
    elif verb == "/model":
        if action == "roles":
            display(models.roles)
        elif action == "role":
            role, _, target = value.partition(" ")
            if target:
                if role not in ROLES - {"embedding"}:
                    raise AssistenteError("Responsabilidade desconhecida.")
                models.roles[role] = models.select(target).identity
                display({"mapeamento_temporário": {role: models.roles[role]}})
                return True
            cli.change_model(models.role(role).identity)
            display({"ativo": cli.model().identity})
        elif action in {"info", "benchmark", "unload"}:
            model = models.select(value) if value else cli.model()
            if action == "info":
                info = providers.model_info(model)
                client = providers.get(model.provider)
                display({"id": model.identity, "configuração": vars(model), "provedor": info,
                         "contexto_efetivo": providers.context_window(model),
                         "contexto_solicitado": providers.context_window(model) if client.accepts_context_size else None,
                         "verificado": providers.verified.get(model.identity, {}),
                         "estratégia": "native" if providers.tools_enabled(model) else "chat_only"})
            elif action == "unload":
                if not providers.unload(model):
                    raise AssistenteError("Descarga indisponível neste provedor.")
                display({"descarga_solicitada": model.identity})
            else:
                started = monotonic()
                response = providers.chat(model, [{"role": "user", "content": "Responda com a palavra OK."}], [])
                if not response.message.get("content", "").strip() or response.message.get("tool_calls"):
                    raise ProviderError("O teste textual retornou uma resposta incompatível.")
                generation_ns = response.metrics.get("generation_ns")
                tokens = response.metrics.get("output_tokens")
                display({"modelo": model.identity, "resposta": response.message["content"], "segundos": monotonic() - started,
                         "métricas": response.metrics, "tokens_por_segundo": tokens * 1e9 / generation_ns
                         if generation_ns and tokens is not None else None})
        else:
            return False
    elif verb == "/agents":
        display({name: profile["name"] for name, profile in config.agents.items()})
    elif verb == "/agent":
        if action in {"", "info"}:
            display({"agente": cli.agent_id, "perfil": config.agents[cli.agent_id], "modelo": cli.alias})
        elif action == "set":
            from core.config_management import publish, read_documents
            from .setup import yes

            changes = json.loads(value)
            editable = {"tools", "web_tools", "persistent_tools", "tool_groups", "enabled_skills", "disabled_tools", "permissions"}
            if not isinstance(changes, dict) or set(changes) - editable:
                raise ValueError("Informe um objeto JSON com seletores ou restrições do perfil ativo.")
            original, documents = read_documents(config.paths, ("agents",))
            profile = documents["agents"]["agents"][cli.agent_id]
            profile.update(changes)
            if profile.get("enabled_skills") is None:
                profile.pop("enabled_skills", None)
            if yes(f"Gravar alterações no perfil {cli.agent_id}?"):
                _, backup = publish(config.paths, original, documents)
                display({"backup": str(backup), "ativacao": "Use /config reload."})
        elif action != cli.agent_id:
            replacement = cli.switch_agent(action)
            cli.use(replacement)
            display({"agente": cli.agent_id})
    elif verb == "/config":
        if action in {"", "path"}:
            display(str(config.paths.config))
        elif action == "validate":
            candidate = cli.load_config()
            from environment.detection import Environment
            from interfaces.gui.preferences import Preferences
            from voice.settings import VoiceSettings

            VoiceSettings.load(candidate.paths)
            Preferences.load(candidate.paths.config)
            problems = application_errors(Environment(candidate.system))
            display({"configuracao": "válida" if not problems else "preferências indisponíveis", "preferencias": problems})
        elif action == "reload":
            cli.reload_config()
            print("Configuração recarregada.")
        else:
            raise AssistenteError("Use /config path, /config validate ou /config reload.")
    else:
        return False
    return True


def application_errors(environment):
    if not environment.options["applications"]:
        return {}
    return {key: details["origem"] for key, details in environment.apps.defaults().items()
            if details["origem"] == "preferência explícita indisponível"}


def environment_command(cli, verb, action):
    env = cli.environment
    env.expire()
    if verb == "/apps":
        if action not in {"", "defaults", "refresh"}:
            raise AssistenteError("Use /apps, /apps defaults ou /apps refresh.")
        if not env.options["applications"]:
            display({"estado": "desabilitado"})
        else:
            if action == "refresh":
                env.apps.refresh()
            display(env.apps.defaults() if action == "defaults" else
                    {key: record["nome"] for key, record in env.apps.catalog().items() if record["visivel"]})
        return True

    def capabilities(hardware=None, audio=None):
        tools = cli.agent.registry.capabilities(cli.agent.allowed, cli.agent.permissions)
        hardware = env.hardware(component="gpu") if hardware is None else hardware
        audio = env.audio() if audio is None else audio
        gpu = hardware.get("gpu")
        system = tools["obter_informacoes_sistema"]
        system["capacidades"] = {
            "metricas_gpu": {"implementada": True, "configurada": env.options["hardware"],
                             "disponivel": any(item["metricas"] for item in gpu) if gpu is not None else None},
            **{f"audio_{key}": {"implementada": True, "configurada": env.options["audio"],
                                "disponivel": bool(audio[key]) if audio.get(key) is not None else None}
               for key in ("entrada", "saida")},
        }
        return tools

    if verb == "/doctor":
        if action not in {"", "details"}:
            raise AssistenteError("Use /doctor ou /doctor details.")
        detailed = action == "details"
        hardware = env.hardware()
        if not detailed and "cpu" in hardware:
            hardware["cpu"].pop("recursos")
        browser = cli.web.browser
        browser_status = {}
        for mode in ("headless", "visivel"):
            found, reason = cli.browser_state(mode == "headless")
            browser_status[mode] = {"estado": "ok" if found else "desconhecido" if found is None else "indisponível", "motivo": reason}
        dependencies = env.dependencies()
        from environment.gui import report as gui_report
        from .voice_cli import status as voice_status

        audio = env.audio()
        report = {"harness": version(), "instalacao": installation_report(cli.configuration.paths, cli.configuration), "sistema": env.info(), "hardware": hardware, "desktop": env.desktop(),
                  "aplicativos": env.apps.defaults() if env.options["applications"] else {"estado": "desabilitado"},
                  "gerenciadores": env.packages(details=detailed), "audio": audio, "voz": voice_status(cli.configuration.paths, detailed=detailed),
                  "desktop_qt": gui_report(),
                  "navegador_controlado": {"motor": browser.engine, "canal": browser.channel, "headless_configurado": browser.headless,
                                           "aceite_rede_nativa": browser.enabled, "modos": browser_status},
                  "provedores_configurados": sorted(cli.configuration.providers.instances),
                  "catalogo_de_provedores": provider_catalog(cli.configuration.models, probe=getattr(cli, "probe_providers", False)),
                  "hardware_do_provedor": "desconhecido",
                  "modulos": env.modules(), "grupos_configurados": cli.configuration.groups, "dependencias_opcionais_ausentes": [key for key, value in dependencies.items() if not value],
                  "preferencias_indisponiveis": application_errors(env)}
        try:
            cli.load_config()
        except (AssistenteError, OSError, ValueError, KeyError, TypeError):
            report["configuracao_em_disco"] = "erro de validação; consulte /config validate"
        report["capacidades_web"] = web_diagnostic(cli.agent, cli.web, env, cli.browser_state)
        report["skills"] = cli.agent.registry.skills(details=detailed)
        if detailed:
            report["ferramentas"] = capabilities(hardware, audio)
        display(report)
        return True
    if action.startswith("package "):
        display(env.package(action.removeprefix("package ").strip()))
        return True
    if action == "refresh":
        env.refresh()
        display({"estado": "cache invalidado; próxima consulta atualiza a detecção"})
        return True
    sections = {"": env.info, "info": lambda: env.info(local=True), "hardware": lambda: env.hardware(details=True),
                "desktop": env.desktop, "packages": lambda: env.packages(details=True), "audio": env.audio,
                "capabilities": capabilities}
    if action not in sections:
        raise AssistenteError("Consulte /help para as opções de /system.")
    display(sections[action]())
    return True


def provider_catalog(models, *, probe=False):
    errors = models.refresh(timeout=4) if probe else {}
    report = {}
    for name, enabled in models.providers.discovery.items():
        discovered = models.installed.get(name)
        state = ("desabilitado" if not enabled else "indisponível" if name in errors else
                 "consultado" if discovered is not None else "use doctor --providers para consultar")
        report[name] = {"estado": state, "motivo": errors.get(name),
                        "modelos": sorted(discovered) if discovered is not None else None,
                        "configurados_ausentes": sorted(key for key in models.configured
                                                       if key.startswith(name + "/") and key not in discovered)
                        if discovered is not None and name not in errors else None}
    return report


def installation_report(paths, config=None):
    import os
    import platform
    from importlib.util import find_spec
    from core.installation import CONFIG_FILES, defaults

    directories = {name: getattr(paths, name) for name in ("config", "data", "state", "cache", "logs")}
    try:
        resources = defaults()
        missing = [name for name in (*CONFIG_FILES, "prompts/personal.md") if not resources.joinpath(name).is_file()]
    except ModuleNotFoundError:
        missing = list(CONFIG_FILES)
    access = {}
    for name, path in directories.items():
        parent = next((parent for parent in (path, *path.parents) if parent.exists()), None)
        writable = bool(parent and parent.is_dir() and os.access(parent, os.R_OK | os.W_OK | os.X_OK))
        access[name] = {"caminho": str(path), "existe": path.is_dir(), "acesso_em_teste": writable}
    modules = {"gui": ("PySide6",), "voice": ("sounddevice", "faster_whisper", "av", "ctranslate2", "numpy", "onnxruntime"),
               "internet": ("ddgs", "bs4", "trafilatura"), "browser": ("playwright",), "pdf": ("pymupdf",)}
    extras = {}
    for extra, names in modules.items():
        absent = [name for name in names if find_spec(name) is None]
        extras[extra] = {"estado": "opcional ausente" if absent else "módulos localizados",
                         "ausentes": absent, "instalacao": f'python -m pip install ".[{extra}]"' if absent else None}
    return {"modo": paths.mode, "codigo": str(CODE), "diretorios": access,
            "banco": str(paths.database(config.settings if config else {})), "python": platform.python_version(),
            "dependencias_python_obrigatorias": [], "extras_python": extras, "recursos_ausentes": missing,
            "diretorios_sem_acesso": [key for key, item in access.items() if not item["acesso_em_teste"]],
            "esquema": config.schema if config else None, "migracao_de_configuracao": config.schema == 0 if config else None}
