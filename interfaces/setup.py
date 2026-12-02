"""Configuração administrativa sem inferência."""
import json
import re
from dataclasses import asdict, replace
from pathlib import Path
from platform import python_version
from types import SimpleNamespace
from uuid import uuid4

from core.config_io import read_object
from core.configuration import Configuration, GROUPS
from core.exceptions import ProviderError
from core.installation import apply_config, defaults, fingerprint, stage_config, update_json, write_file
from core.models import Models
from core.permissions import NATIVE_NETWORK_NOTICE
from core.skills import SKILLS
from environment.browser import browser_availability
from environment.detection import Environment
from providers.registry import Providers
from voice.settings import MODELS, VoiceSettings


def ask(label, default=""):
    return input(f"{label} [{default or 'Enter para manter/pular'}] ").strip() or default


def yes(label):
    return input(f"{label} [s/N] ").strip().lower() == "s"


def choose(label, choices, default):
    while True:
        value = ask(f"{label} ({', '.join(choices)})", default)
        if value in choices:
            return value
        print("Escolha uma das opções apresentadas.")


def inference(config, folder):
    choices = ("manter", "ollama-local", "ollama-remoto", "compatível", "depois")
    choice = choose("Provedor", choices, "manter")
    providers = read_object(folder / "providers.json")
    models = read_object(folder / "models.json")
    if "models" in models:
        models = {"roles": config.models.roles, "aliases": config.models.aliases,
                  "profiles": {f"{config.providers.default}/{item['name']}": {k: v for k, v in item.items() if k != "name"}
                               for item in models["models"].values()}}
    if choice not in {"manter", "depois"}:
        identity = ask("Identificador da instância", "ollama_local" if choice == "ollama-local" else "")
        if not identity:
            raise ValueError("Identificador obrigatório.")
        previous = providers["providers"].get(identity, {})
        kind = "openai_compatible" if choice == "compatível" else "ollama"
        url = ask("Endpoint", previous.get("endpoint") or ("http://127.0.0.1:11434" if choice == "ollama-local" else ""))
        timeout = int(ask("Timeout em segundos", str(previous.get("timeout_seconds", 120))))
        auth = ask("Nome da variável de autenticação ou - para remover", previous.get("api_key_env") or "-")
        remote = yes("Autoriza envio de contexto, memória, imagens e resultados a este endpoint fora de loopback?")
        discover = choose("Incluir em futuras descobertas explícitas", ("sim", "não"),
                          "sim" if previous.get("auto_discover", True) else "não") == "sim"
        options = previous | {"type": kind, "enabled": True, "endpoint": url, "timeout_seconds": timeout,
                              "auto_discover": discover, "allow_remote": remote}
        options.pop("api_key_env", None)
        if auth != "-":
            if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", auth):
                raise ValueError("Informe apenas o nome de uma variável de ambiente.")
            options["api_key_env"] = auth
        providers["default"] = identity
        providers["providers"][identity] = options
    registry = Providers(providers)
    catalog = Models(models, registry)
    if choice != "depois" and registry.instances and yes("Alterar seleção de modelos?"):
        instance = registry.default
        discover_now = yes("Consultar a lista e as capacidades do modelo principal no provedor selecionado?")
        if discover_now:
            registry.discovery = {name: name == instance for name in registry.instances}
            errors = catalog.refresh(timeout=4)
            if errors:
                print("A descoberta falhou. Confira o serviço e o endpoint em uso.")
            print("Modelos retornados:", ", ".join(sorted(catalog.installed.get(instance, ()))) or "nenhum")
        if not catalog.installed.get(instance):
            print("Informe o identificador de um modelo já instalado no servidor, ou deixe para depois.")
        for role in ("default", "fast", "reasoning", "vision", "coding"):
            value = ask(f"Modelo para {role}, - para limpar", models["roles"].get(role) or "-")
            models["roles"][role] = None if value == "-" else value if "/" in value and value.split("/", 1)[0] in registry.instances else f"{instance}/{value}"
        primary = models["roles"].get("default")
        if discover_now and primary in catalog.installed.get(instance, ()):
            try:
                capabilities = registry.model_info(catalog.select(primary)).get("capabilities", {})
                if capabilities:
                    print("Capacidades declaradas:", json.dumps(capabilities, ensure_ascii=False))
            except ProviderError:
                print("O servidor não retornou informações de capacidades.")
    update_json(folder, "providers", providers)
    update_json(folder, "models", models)


def guided(paths, *, configure_voice=False):
    folder = paths.config
    config = Configuration(paths)
    env = Environment(config.system)
    print("Dependências opcionais:", json.dumps(env.modules(), ensure_ascii=False))
    print("Sessão gráfica:", env.desktop()["estado"])
    if configure_voice:
        voice = VoiceSettings.load(paths)
        voice = replace(voice, enabled=yes("Habilitar /voice listen por padrão?"),
                        device=ask("Entrada de áudio (default, ID, nome ou backend: nome)", voice.device),
                        model=choose("Modelo STT local", tuple(MODELS), voice.model))
        if isinstance(voice.device, str) and re.fullmatch(r"[0-9]+", voice.device):
            voice = replace(voice, device=int(voice.device))
        if not (folder / "voice.json").exists():
            write_file(folder / "voice.json", (defaults() / "voice.json").read_bytes())
        update_json(folder, "voice", asdict(voice))
        VoiceSettings.load(paths)
    inference(config, folder)
    agents = read_object(folder / "agents.json")
    identity = choose("Agente padrão", tuple(agents["agents"]), agents["default"])
    agents["default"] = identity
    if yes("Editar o perfil selecionado?"):
        profile = agents["agents"][identity]
        profile["name"] = ask("Nome do agente", profile["name"])
        profile["prompt_file"] = ask("Arquivo editável de instruções", profile["prompt_file"])
        if yes("Gravar novas instruções em um arquivo separado?"):
            instructions = ask("Instruções do agente")
            if not instructions:
                raise ValueError("Informe o texto das instruções.")
            relative = f"prompts/{identity}-{uuid4().hex[:8]}.md"
            write_file(folder / relative, (instructions + "\n").encode())
            profile["prompt_file"] = relative
        if yes("Alterar o modelo ou a responsabilidade do agente?"):
            role = ask("Responsabilidade ou identidade qualificada do modelo", profile.get("model_role", profile.get("model", "default")))
            profile.pop("model", None)
            profile.pop("model_role", None)
            profile["model" if "/" in role else "model_role"] = role
        selection = choose("Seleção do agente", ("manter", "skills", "grupos"), "manter")
        if selection == "skills":
            profile["enabled_skills"] = [key for key, skill in SKILLS.items() if yes(f"Incluir {skill.name} no perfil?")]
        elif selection == "grupos":
            profile["tool_groups"] = [group for group in sorted(GROUPS) if yes(f"Disponibilizar {group} ao agente?")]
            for key in ("tools", "persistent_tools", "web_tools"):
                profile.pop(key, None)
        if yes("Configurar restrições por ferramenta do agente?"):
            print("Informe um objeto JSON com identificadores de ferramentas e valores ask ou deny.")
            policy = json.loads(ask("Restrições", json.dumps(profile.get("permissions", {}))))
            if not isinstance(policy, dict) or set(policy.values()) - {"ask", "deny"}:
                raise ValueError("O perfil aceita restrições ask ou deny neste fluxo.")
            profile["permissions"] = policy
    update_json(folder, "agents", agents)

    tools = read_object(folder / "tools.json")
    internet = read_object(folder / "internet.json")
    skills = tools.setdefault("skills", {})
    if yes("Revisar Skills habilitadas?"):
        for identity, skill in SKILLS.items():
            label = skill.name + (f" (extras opcionais: {', '.join(skill.extras)})" if skill.extras else "")
            skills[identity] = choose(label, ("sim", "não"), "sim" if skills.get(identity, True) else "não") == "sim"
    internet["enabled"] = choose("Iniciar sessões com recursos web ativos", ("sim", "não"),
                                 "sim" if internet["enabled"] else "não") == "sim"
    browser = choose("Navegador", ("manter", "chrome", "chromium", "firefox", "desabilitar"), "manter")
    if browser == "desabilitar":
        skills["browser"] = internet["accept_native_network_risk"] = False
    elif browser != "manter":
        internet.update(browser_engine="chromium" if browser == "chrome" else browser,
                        browser_channel="chrome" if browser == "chrome" else None,
                        headless=choose("Modo", ("headless", "visível"), "headless") == "headless")
        skills["browser"] = True
        print(NATIVE_NETWORK_NOTICE)
        existing = internet.get("accept_native_network_risk", False)
        internet["accept_native_network_risk"] = choose(
            "Aceite persistente da rede nativa", ("sim", "não"), "sim" if existing else "não") == "sim"
        if not internet["accept_native_network_risk"]:
            print("O aceite temporário será solicitado ao iniciar ou navegar, se os demais requisitos estiverem atendidos.")
        motor = SimpleNamespace(engine=internet["browser_engine"], channel=internet["browser_channel"],
                                binaries=paths.storage(internet["browser_binaries"], "cache"))
        available, reason = browser_availability(motor, internet["headless"])
        if not available:
            print(f"Diagnóstico do navegador: {reason}. A leitura HTTP pode ser usada separadamente.")
    update_json(folder, "internet", internet)
    update_json(folder, "tools", tools)
    policy = choose("Permissões", ("manter", "restritivo", "personalizado"), "manter")
    policies = read_object(folder / "permissions.json")
    if policy != "manter":
        for module, operations in policies.items():
            for operation, value in operations.items():
                operations[operation] = ("ask" if value == "allow" else value) if policy == "restritivo" else choose(
                    f"{module}.{operation}", ("allow", "ask", "deny"), value)
        update_json(folder, "permissions", policies)
    buckets = {policy: [] for policy in ("allow", "ask", "deny")}
    for module, operations in policies.items():
        for operation, value in operations.items():
            buckets[value].append(f"{module}.{operation}")
    return buckets


def setup(paths, *, non_interactive=False, source=None, configure_voice=False):
    if non_interactive and configure_voice:
        raise ValueError("--configure-voice exige setup interativo.")
    print(f"Python {python_version()} · modo {paths.mode}\nConfiguração {paths.config}\nDados {paths.data}")
    exists = paths.config.exists()
    if source and exists:
        raise ValueError("Use um destino novo para importar arquivos preparados.")
    if non_interactive and exists:
        raise ValueError("Configuração existente. Use setup interativo para revisar e aplicar mudanças.")
    if source and not non_interactive:
        raise ValueError("--from-config exige --non-interactive.")
    original = fingerprint(paths.config) if exists else None
    source = Path(source).absolute() if source else paths.config if exists else None
    with stage_config(paths, source) as staged:
        if original is not None and fingerprint(staged.config) != original:
            raise ValueError("A configuração mudou durante a leitura.")
        policies = None if non_interactive else guided(staged, configure_voice=configure_voice)
        settings = read_object(staged.config / "settings.json")
        # Valide o esquema de origem antes de gravar o marcador atual.
        Configuration(staged)
        if settings.get("schema_version", 0) == 0:
            settings["schema_version"] = 1
            update_json(staged.config, "settings", settings)
            print("A aplicação registrará a evolução do esquema 0 para 1.")
        config = Configuration(staged)
        from interfaces.gui.preferences import Preferences
        from voice.stt import model_available

        voice = VoiceSettings.load(staged)
        Preferences.load(staged.config)
        available = [name for name in MODELS if model_available(replace(voice, model=name).model_path(paths))]
        print("Modelos STT locais: " + (", ".join(available) or "nenhum. Consulte docs/VOICE.md para instalar os pesos."))
        agent = config.agents[config.default]
        model = config.model_for(agent, optional=True)
        print(json.dumps({"agente": config.default, "provedores": sorted(config.providers.instances),
                          "modelo": model.identity if model else None, "responsabilidades": config.models.roles,
                          "skills": {identity: config.skill_enabled(identity) for identity in SKILLS},
                          "grupos": config.groups, "rede_nativa": config.internet.get("accept_native_network_risk"),
                          "permissoes": policies}, ensure_ascii=False, indent=2))
        if not non_interactive and not yes("Aplicar a configuração apresentada?"):
            print("Configuração cancelada.")
            return 1
        previous = apply_config(paths, staged, original)
    if previous:
        print(f"Backup de configuração: {previous}")
    from voice.matuto_resources import native, needs_preparation

    if native(voice.wake.model) and needs_preparation(paths):
        print("Matuto 0.3.0: classificador nativo. Prepare os extratores com assistente voice wake prepare ou na GUI.")
        if configure_voice:
            from .voice_cli import prepare_matuto

            prepare_matuto(paths)
    print("Configuração válida. Execute assistente doctor.")
    if model is None:
        print("Use /models refresh no terminal ou Consultar modelos na GUI para escolher um modelo. Execute setup interativo para salvar um modelo padrão.")
    else:
        print("Execute assistente para usar o terminal ou assistente --gui para abrir a janela.")
    return 0
