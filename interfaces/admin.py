from time import monotonic

from core.models import ROLES
from core.exceptions import AssistenteError, ProviderError
from .session_cli import display

HELP = (
    "/providers  /provider info|health|loaded ID\n"
    "/models [refresh]  /model info [MODELO]  /model roles  /model role RESPONSABILIDADE [MODELO]\n"
    "/model benchmark MODELO  /model unload [MODELO]\n"
    "/agents  /agent ID  /agent info  /config [path|validate|reload]"
)


def command(cli, verb, argument):
    config = cli.configuration
    providers, models = config.providers, config.models
    action, _, value = argument.partition(" ")
    if verb == "/providers":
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
            errors = models.refresh()
            if errors:
                display({"falhas_de_descoberta": errors})
        display({"ativo": cli.alias, "aliases": models.aliases, "catálogo": {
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
            display({"agente": cli.agent_id, "perfil": config.agents[cli.agent_id], "modelo": cli.model().identity})
        elif action != cli.agent_id:
            replacement = cli.switch_agent(action)
            cli.use(replacement)
            display({"agente": cli.agent_id})
    elif verb == "/config":
        if action in {"", "path"}:
            display(str(config.root / "config"))
        elif action == "validate":
            cli.load_config()
            print("Configuração válida.")
        elif action == "reload":
            cli.reload_config()
            print("Configuração recarregada.")
        else:
            raise AssistenteError("Use /config path, /config validate ou /config reload.")
    else:
        return False
    return True
