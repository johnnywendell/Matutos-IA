"""Dados e operações administrativas executados no worker do Harness."""
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version
import sys
import re

from core.config_management import publish, read_documents, require_revision, set_policies, set_tool_flags
from core.exceptions import AssistenteError
from core.installation import fingerprint
from core.interaction import CURRENT_INTERACTION, Decision, InteractionRequest, TurnInteraction
from core.permissions import OPERATIONS, TOOLS, require_allowed
from core.privacy import scrub
from core.skills import SKILLS
from environment.gui import check_portaudio, platform_report
from interfaces.voice_cli import input_report, models as voice_models
from voice.matuto_resources import report as matuto_report
from voice.settings import VoiceSettings


PAGES = {
    "skills": "Skills", "tools": "Ferramentas", "permissions": "Permissões", "models": "Modelos e provedores",
    "agents": "Agentes", "memory": "Memórias", "voice": "Voz", "general": "Geral e aparência",
    "web": "Internet e navegador", "wake": "Ativação por voz", "diagnostics": "Diagnóstico", "help": "Ajuda e comandos",
}
FILES = {"skills": ("tools",), "tools": ("tools",), "permissions": ("permissions",),
         "models": ("models", "providers"), "agents": ("agents",), "general": ("settings",), "web": ("internet", "tools", "sites")}


TERMINAL_CONTROL = re.compile(
    r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
    r"|(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)"
    r"|(?:\x1b[P_X^]|[\x90\x98\x9e\x9f])[^\x1b\x9c]*(?:\x1b\\|\x9c|$)"
    r"|\x1b[ -/]*[@-_]|[\x00-\x08\x0b-\x1f\x7f-\x9f]"
)


def terminal_text(value):
    return TERMINAL_CONTROL.sub("", value.replace("\r\n", "\n"))


TOOL_TITLES = {"obter_informacoes_sistema": "Informações do sistema", "pesquisar_web": "Pesquisa na internet",
               "abrir_pasta": "Abrir pasta", "ler_pdf": "Ler PDF", "ler_pagina": "Ler página",
               "interagir_pagina": "Interagir com página", "analisar_pagina_visual": "Analisar imagem da página",
               "consultar_memorias": "Consultar memórias", "salvar_memoria": "Salvar memória",
               "excluir_memoria": "Excluir memória", "atualizar_memoria": "Atualizar memória",
               "pesquisar_historico": "Pesquisar histórico", "executar_comando": "Executar comando",
               "exportar_relatorio_pesquisa": "Exportar relatório de pesquisa"}


def tool_title(identity):
    return TOOL_TITLES.get(identity, identity.replace("_", " ").capitalize())


def catalog(runtime):
    agent = runtime.agent
    registry = agent.registry
    skills = registry.skills(details=True)
    tools = {}
    for skill, group in skills.items():
        for name, availability in group["ferramentas"].items():
            tool = registry.get(name)
            policy = agent.permissions.describe(TOOLS.get(name, name), name=name, default=tool.policy, risk=tool.risk)
            individual = name not in runtime.config.disabled
            group_enabled = runtime.config.groups.get(tool.category, True)
            blocked = agent.permissions.blocks_schema(tool)
            reasons = [reason for applies, reason in (
                (not group["habilitada"], "Skill desabilitada"),
                (not individual, "Ferramenta desabilitada individualmente"),
                (not group_enabled, "Grupo desabilitado"),
                (not availability["no_perfil"], "Restrição do agente"),
                (blocked, "Permissão efetiva proíbe todas as operações"),
                (availability["disponivel"] is not True, availability.get("motivo") or "Dependência indisponível"),
                (availability.get("somente_diagnostico"), "Requer uma sessão persistente"),
                (not availability.get("ativa_na_sessao", True), "Suporte web desativado na sessão"),
                (not availability.get("aceite_rede_nativa", True), "Aceite da rede nativa pendente"),
            ) if applies]
            tools[name] = {**availability, "bloqueios": reasons, "skill": skill, "nome": tool_title(name),
                           "instalada": availability.get("instalada", True), "skill_habilitada": group["habilitada"],
                           "grupo_habilitado": group_enabled,
                           "descricao": tool.description, "schema": tool.schema, "extras_da_skill": SKILLS[skill].extras,
                           "habilitada_individualmente": individual,
                           "regra_de_autorizacao_base": policy, "seletor_de_operacao": bool(tool.authorize or
                               {"action", "mode"}.intersection(tool.schema.get("properties", {}))),
                           "elegivel": availability["elegivel"] and not blocked}
        group["quantidade_de_ferramentas"] = len(group["ferramentas"])
        group["elegiveis"] = sum(tools[name]["elegivel"] for name in group["ferramentas"])
        group["limitacoes"] = sorted({reason for name in group["ferramentas"] for reason in tools[name]["bloqueios"]})
    return skills, tools


def diagnostic(worker):
    from PySide6.QtCore import qVersion
    from interfaces.admin import web_diagnostic

    runtime = worker.runtime
    env = runtime.environment
    env.refresh()
    versions = {}
    for package in ("assistente-ia", "PySide6-Essentials", "sounddevice", "faster-whisper", "ctranslate2",
                    "numpy", "av", "onnxruntime", "ddgs", "beautifulsoup4", "trafilatura", "playwright", "pymupdf"):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            versions[package] = "ausente"
    voice = worker.voice or VoiceSettings.load(worker.paths)
    audio = input_report(voice)
    # Nomes de dispositivos e caminhos ficam fora do relatório compartilhável.
    qt = platform_report()
    return scrub({
        "ambiente": {"python": ".".join(map(str, sys.version_info[:3])), "virtualenv": sys.prefix != sys.base_prefix,
                     "instalacao": worker.paths.mode, "qt": qVersion(), "plataformas_qt": qt.get("plugins", []),
                     "wayland": qt.get("wayland_anunciado"), "x11": qt.get("x11_anunciado")},
        "sistema": env.info(), "hardware": {key: value for key, value in env.hardware().items() if key in {"cpu", "gpu", "ram"}},
        "distribuicoes_python": versions, "portaudio": check_portaudio() or "biblioteca carregável",
        "entradas_detectadas": len(audio["entradas"]), "entrada_selecionada": bool(audio["selecionado"]),
        "diagnostico_de_audio": audio["motivo"],
        "modelos_stt": [{key: entry[key] for key in ("modelo", "instalado", "disponivel_localmente", "selecionado", "carregado")}
                        for entry in voice_models(worker.paths, voice, loaded=voice.model if worker.recognizer and worker.recognizer.model is not None else None)],
        "navegador": {**{key: value for key, value in runtime.web.browser.diagnostic().items()
                         if key not in {"url", "dominio", "titulo", "aba"}},
                      "binario": runtime.browser_state(True),
                      "verificacao": "A presença do binário não testa a inicialização nem as bibliotecas nativas."},
        "capacidades_web": web_diagnostic(runtime.agent, runtime.web, env, runtime.browser_state),
        "provedores_configurados": sorted(worker.config.providers.instances),
        "skills": {key: {field: value for field, value in row.items() if field != "limitacoes"}
                   for key, row in runtime.agent.registry.skills().items()},
    })


def view(worker, page, query=""):
    runtime, config = worker.runtime, worker.config
    if page in FILES:
        revision, documents = read_documents(worker.paths, FILES[page])
        worker.admin_edits[page] = revision, documents
    else:
        documents = {}
    if page in {"skills", "tools", "permissions"}:
        config.load_tools()
        runtime.agent.permissions.reload()
        require_revision(worker.paths, revision)
        skills, tools = catalog(runtime)
        if page == "skills":
            return skills
        if page == "tools":
            return tools
        rows = {}
        for op in sorted(OPERATIONS):
            name = next((name for name, identity in TOOLS.items() if identity == op), None)
            tool = tools.get(name, {})
            if name:
                policy = tool["regra_de_autorizacao_base"]
            else:
                policy = runtime.agent.permissions.describe(op)
            group, item = op.split(".", 1)
            override = documents["permissions"].get(group, {}).get(item)
            skills_by_operation = {"history": "memory", "reports": "internet", "terminal": "system"}
            rows[op] = {**policy, "individual": override, "skill": tool.get("skill", skills_by_operation.get(group, group)),
                        "disponivel": tool.get("disponivel"), "habilitada": tool.get("habilitada"),
                        "no_perfil": tool.get("no_perfil"), "motivo": tool.get("motivo")}
        return rows
    if page == "models":
        models = config.models
        return {
            "Seleção atual": {"modelo": worker.conversation.alias, "aliases": models.aliases, "papéis": models.roles},
            **{key: {**asdict(models[key]), "descoberta": (key in models.installed[models[key].provider]
                 if models[key].provider in models.installed else "não consultado"),
                 "observado": config.providers.observed.get(key, {})} for key in models},
            **{f"Provedor {key}": {**{field: value for field, value in item.items() if field != "api_key_env"},
                                   "credencial_por_variável": bool(item.get("api_key_env"))}
               for key, item in documents["providers"]["providers"].items()},
        }
    if page == "agents":
        return {key: {**profile, "prompt": scrub(config.prompts.get(key, ""))}
                for key, profile in documents["agents"]["agents"].items()}
    if page == "memory":
        require_allowed(runtime.agent.permissions.check("consultar_memorias", {"consulta": query}, op="memory.read"))
        if runtime.memory is None:
            raise AssistenteError("Memórias indisponíveis no modo atual.")
        return {row["id"]: scrub(runtime.memory.repo.find(row["id"])) for row in runtime.memory.search(query, limite=30)}
    if page == "wake":
        wake = worker.wake_config().wake
        report = matuto_report(worker.paths, wake.model)
        return {"Configuração efetiva": asdict(wake), "Detector oficial Matuto": {key: value for key, value in report.items()
                if key != "componentes"}, **report["componentes"]}
    if page == "voice":
        voice = worker.voice or VoiceSettings.load(worker.paths)
        return {"Configuração efetiva": asdict(voice), "PortAudio": input_report(voice),
                **{entry["modelo"]: {key: value for key, value in entry.items() if key != "modelo"}
                   for entry in voice_models(worker.paths, voice, loaded=voice.model if worker.recognizer and worker.recognizer.model is not None else None)}}
    if page == "web":
        from types import SimpleNamespace
        from interfaces.admin import web_settings

        return {"Configuração web": web_settings(SimpleNamespace(internet=documents["internet"], sites=documents["sites"],
                                                                 groups=documents["tools"].get("groups", {})),
                                                  legacy_consent=runtime.web.legacy_native_consent)}
    if page == "general":
        return {"Configuração do Harness": documents["settings"], "Aparência": asdict(worker.preferences)}
    if page == "diagnostics":
        return diagnostic(worker)
    if page == "help":
        from interfaces.admin import HELP as ADMIN_HELP
        from interfaces.cli import HELP
        from interfaces.entrypoint import parser_for
        from interfaces.session_cli import SESSION_HELP
        from interfaces.web_cli import VOICE_HELP, WEB_HELP
        import argparse

        def entries(parser, purpose=None):
            yield parser.prog, {"finalidade": purpose or parser.description or "Operação administrativa",
                                "sintaxe": terminal_text(parser.format_usage()).strip(),
                                "argumentos": terminal_text(parser.format_help()).strip(),
                                "exemplo": f"{parser.prog} {getattr(parser, 'example', '--help')}"}
            for action in parser._actions:
                if isinstance(action, argparse._SubParsersAction):
                    purposes = {item.dest: item.help for item in action._choices_actions}
                    for name, sub in action.choices.items():
                        yield from entries(sub, purposes.get(name, purpose))

        interactive = {}
        for source in (HELP, SESSION_HELP, WEB_HELP, ADMIN_HELP, VOICE_HELP):
            for syntax in re.split(r"\s+(?=/)", source):
                command = syntax.split()[0]
                interactive.setdefault(command, {}).setdefault("sintaxe", [])
                if syntax not in interactive[command]["sintaxe"]:
                    interactive[command]["sintaxe"].append(syntax)
        return {"CLI administrativa": dict(entries(parser_for(graphical=True))),
                "Comandos interativos": interactive,
                "Ferramentas do agente": {key: {"finalidade": entry["descricao"], "argumentos": entry["schema"]}
                                          for key, entry in catalog(runtime)[1].items()},
                "Interface gráfica": {title: {"página": title} for key, title in PAGES.items() if key != "help"}}
    raise ValueError("Página administrativa desconhecida.")


def apply(worker, page, changes):
    from copy import deepcopy

    original, values = worker.admin_edits[page]
    values = deepcopy(values)
    docs, prompts = {}, {}
    if page in {"skills", "tools"}:
        tools = values["tools"]
        if page == "skills":
            tools.setdefault("skills", {}).update(changes)
        else:
            set_tool_flags(tools, changes, worker.runtime.agent.registry)
        docs["tools"] = tools
    elif page == "permissions":
        docs["permissions"] = set_policies(values["permissions"], changes)
    elif page == "agents":
        identity, fields = changes
        profile = values["agents"]["agents"][identity]
        fields = dict(fields)
        prompt = fields.pop("prompt", None)
        profile.update(fields)
        if profile.get("enabled_skills") is None:
            profile.pop("enabled_skills", None)
        if prompt is not None:
            prompts[profile["prompt_file"]] = prompt
        docs["agents"] = values["agents"]
    elif page == "models":
        filename, identity, fields = changes
        if filename == "providers":
            values[filename]["providers"][identity].update(fields)
        elif filename == "models":
            models = values[filename]
            if "models" in models:
                raise ValueError("Migre a configuração legada de modelos antes de editar seus perfis.")
            if identity is None:
                for field, value in fields.items():
                    kind, _, name = field.partition(".")
                    group = "aliases" if kind == "alias" else "roles"
                    if group == "aliases" and not value:
                        models[group].pop(name, None)
                    else:
                        models.setdefault(group, {})[name] = value or None
            else:
                from core.models import generation_settings
                profiles = models.setdefault("profiles", {})
                profiles[identity] = {**generation_settings(profiles.get(identity, {})), **fields}
        else:
            raise ValueError("Documento de modelo inválido.")
        docs[filename] = values[filename]
    elif page == "web":
        from core.config_management import set_web_settings

        docs = set_web_settings(values, changes)
    elif page == "general":
        docs["settings"] = {**values["settings"], **changes}
    else:
        raise ValueError("Página sem alterações persistentes.")
    candidate, _ = publish(worker.paths, original, docs, prompts=prompts)
    runtime = worker.runtime
    if "tools" in docs and page != "web":
        worker.config.skills, worker.config.groups, worker.config.disabled = candidate.skills, candidate.groups, candidate.disabled
    if "permissions" in docs:
        runtime.agent.permissions.reload()
    del worker.admin_edits[page]
    if page in {"agents", "models", "general", "web"}:
        return "Configuração salva. Reinicie a interface para ativar a alteração."
    return "Configuração salva e aplicada ao runtime."


def confirm(worker, job, prompt, description, original):
    require_revision(worker.paths, original)
    answer = worker.prompt(job, "permission", prompt.permission_id, (prompt, description), Decision.EXPIRE, timeout=120)
    if answer == Decision.APPROVE:
        require_revision(worker.paths, original)
    return answer


def storage_action(worker, job, operation, value):
    agent = worker.runtime.agent
    manager = worker.conversation.manager
    request = InteractionRequest("", manager.active if manager else None, agent.identity, "gui", job[0], job[3])
    original = fingerprint(worker.paths.config)
    turn = TurnInteraction(request, request.session_id, None, lambda prompt: confirm(worker, job, prompt, "Confirme a operação no armazenamento local.", original))
    token = CURRENT_INTERACTION.set(turn)
    try:
        agent.permissions.reload()
        if operation == "memory_action":
            name, args = value
            if name not in {"salvar_memoria", "atualizar_memoria", "excluir_memoria"}:
                raise ValueError("Operação de memória inválida.")
            return agent.registry.execute(name, args, agent.allowed, agent.permissions)
        if operation == "memory":
            return view(worker, "memory", value)
        if manager is None:
            raise AssistenteError("Operação indisponível no modo temporário.")
        session = manager.sessions.get(value)
        if operation == "delete_session":
            require_allowed(agent.permissions.check("excluir_sessao", {"id": value, "titulo": session["title"]}, op="history.delete_session"))
            manager.modify(value, delete=True)
        else:
            manager.modify(value, state="archived" if operation == "archive_session" else "active")
        if value == manager.active and operation != "unarchive_session":
            worker.conversation.new()
            worker.runtime.web.sync()
    finally:
        CURRENT_INTERACTION.reset(token)
