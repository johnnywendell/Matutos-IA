from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass
from time import monotonic

from .exceptions import AssistenteError, ToolError
from .inference import ToolDefinition
from .interaction import CURRENT_INTERACTION
from .privacy import scrub
from .permissions import Permissions, Policy, Risk, operation, require_allowed
from .skills import CATEGORY_SKILLS, SKILLS

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict
    run: Callable[..., dict]
    category: str
    risk: Risk
    policy: Policy
    timeout: float | None = None
    prepare: Callable[[dict], dict] | None = None
    authorize: Callable | None = None
    definition_schema: Callable[[], dict] | None = None

    @property
    def skill_id(self):
        return CATEGORY_SKILLS.get(self.category)


class ToolRegistry:
    def __init__(self, available=None, runtime=None, *, skill_enabled=None, agent_allowed=None, permissions=None, agent_id=None, approve_native=None):
        self.enabled = available or (lambda tool: True)
        self.runtime = runtime or (lambda tool: {"disponivel": True})
        self.skill_enabled = skill_enabled or (lambda identity: True)
        self.agent_allowed = agent_allowed
        self.permissions = permissions
        self.agent_id = agent_id
        self.approve_native = approve_native
        self._tools: dict[str, Tool] = {}

    def configured(self, tool):
        return self.skill_enabled(tool.skill_id) and self.enabled(tool)

    @staticmethod
    def _runtime_limit(state, *, pending=True):
        if state["disponivel"] is not True:
            return state.get("motivo") or "dependência indisponível"
        if state.get("somente_diagnostico"):
            return "requer uma sessão persistente"
        if not state.get("ativa_na_sessao", True):
            return "Recursos web desabilitados na sessão. Use Internet e navegador ou /web on."
        if pending and not state.get("aceite_rede_nativa", True):
            return "aceite da rede nativa pendente"
        return None

    def _unavailability(self, tool, *, pending=True, state=None):
        if not self.skill_enabled(tool.skill_id):
            return f"Skill desabilitada ({tool.skill_id}). Use a seção Skills ou skills enable {tool.skill_id}"
        if not self.enabled(tool):
            return "Ferramenta ou grupo desabilitado. Revise Ferramentas e Internet e navegador"
        return self._runtime_limit(self.runtime(tool) if state is None else state, pending=pending)

    def status(self, tool, allowed, *, state=None):
        if tool.name not in allowed or not self._allowed(tool.name):
            profile = f" {self.agent_id}" if self.agent_id else ""
            return "indisponivel", f"Restrição do perfil ativo{profile}. Revise a seleção em Agentes ou no setup."
        state = self.runtime(tool) if state is None else state
        if reason := self._unavailability(tool, pending=False, state=state):
            return "indisponivel", reason
        if self.permissions and self.permissions.blocks_schema(tool):
            return "proibida", "Permissão efetiva proíbe a ferramenta."
        if not state.get("aceite_rede_nativa", True):
            if tool.name == "navegador" and self.permissions and self.permissions.describe(
                    "browser.navigate_public", name=tool.name, default=tool.policy, risk=tool.risk)["efetiva"] == Policy.DENY:
                return "proibida", "Permissão browser.navigate_public proíbe iniciar ou navegar."
            return "autorizacao_pendente", "Aceite da rede nativa pendente. Autorize ao iniciar ou navegar."
        return "disponivel", None

    def available(self, tool):
        return self._unavailability(tool) is None

    def register(self, tool: Tool) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", tool.name) or tool.name in self._tools:
            raise ValueError("Nome de ferramenta inválido ou repetido.")
        self._tools[tool.name] = tool

    def known_name(self, name):
        return name if name in self._tools else "desconhecida"

    def get(self, name: str) -> Tool:
        if name not in self._tools:
            raise ToolError("Ferramenta inexistente.")
        return self._tools[name]

    def skills(self, *, details=False):
        report = {}
        for identity, skill in SKILLS.items():
            tools = [tool for tool in self._tools.values() if tool.skill_id == identity]
            states = {tool.name: self.runtime(tool) for tool in tools}
            available = sum(state["disponivel"] is True for state in states.values())
            installed = any(state.get("instalada", True) for state in states.values())
            profile = {tool.name for tool in tools if self._allowed(tool.name)}
            effective = {tool.name: self.status(tool, profile, state=states[tool.name]) for tool in tools}
            eligible = [name for name, (status, _) in effective.items() if status == "disponivel"]
            entry = {"nome": skill.name, "implementada": True, "instalada": installed,
                     "habilitada": self.skill_enabled(identity), "restrita_no_agente": len(profile) < len(tools),
                     "elegiveis": len(eligible),
                     "disponibilidade": "disponível" if available and available == len(tools) else
                     "parcial" if available else "indisponível"}
            reasons = sorted({state["motivo"] for state in states.values()
                              if state["disponivel"] is not True and state.get("motivo")})
            if reasons:
                entry["limitacoes"] = reasons
            if any(not state.get("aceite_rede_nativa", True) for state in states.values()):
                entry.setdefault("limitacoes", []).append("aceite da rede nativa pendente")
            if any(not state.get("ativa_na_sessao", True) for state in states.values()):
                entry.setdefault("limitacoes", []).append("suporte web desativado na sessão")
            if details:
                entry.update(descricao=skill.description, configuracao=("tools.json", *skill.config),
                             extras=skill.extras, ferramentas={
                                 tool.name: {**states[tool.name], "habilitada": self.configured(tool),
                                             "no_perfil": tool.name in profile, "elegivel": tool.name in eligible,
                                             "estado_efetivo": effective[tool.name][0], "orientacao": effective[tool.name][1]}
                                 for tool in tools})
            report[identity] = entry
        return report

    def _allowed(self, name):
        return self.agent_allowed is None or name in self.agent_allowed

    def capabilities(self, allowed, permissions):
        return {
            name: {"implementada": True, "habilitada": self.configured(tool),
                   "no_perfil": name in allowed and self._allowed(name), "skill": tool.skill_id,
                   "estado_efetivo": status, "orientacao": reason,
                   "autorizacao_base": permissions.describe(
                       operation(name, {}), name=name, default=tool.policy, risk=tool.risk)["efetiva"],
                   **self.runtime(tool)}
            for name, tool in self._tools.items()
            for status, reason in (self.status(tool, allowed),)
        }

    def list(self, allowed: Collection[str]) -> list[Tool]:
        tools = []
        for name, tool in self._tools.items():
            if name not in allowed:
                continue
            status, _ = self.status(tool, allowed)
            if status == "disponivel" or name == "navegador" and self.approve_native and status == "autorizacao_pendente":
                tools.append(tool)
        return tools

    def definitions(self, allowed: Collection[str]) -> list[ToolDefinition]:
        definitions = []
        for tool in self.list(allowed):
            description = tool.description
            schema = tool.definition_schema() if tool.definition_schema else tool.schema
            if tool.name == "capacidades_web" and not schema["properties"]["grupo"]["enum"]:
                continue
            if tool.name == "navegador":
                properties = schema["properties"]
                actions = properties["action"]["enum"]
                if not self.runtime(tool).get("aceite_rede_nativa", True):
                    description = "Navegador interno. Iniciar ou navegar exige aceite explícito da rede nativa."
                    actions = ["start", "navigate"]
                    properties = {key: properties[key] for key in ("action", "reference")}
                if self.permissions:
                    actions = [action for action in actions if self.permissions.describe(
                        operation(tool.name, {"action": action}), name=tool.name,
                        default=tool.policy, risk=tool.risk)["efetiva"] != Policy.DENY]
                if not actions:
                    continue
                schema = object_schema({**properties, "action": {**properties["action"], "enum": actions}}, ("action",))
            definitions.append({"name": tool.name, "description": description, "parameters": schema})
        return definitions

    def execute(self, name: str, args: dict, allowed: Collection[str], permissions: Permissions, before_run=None) -> dict:
        tool = self.get(name)
        permissions = self.permissions or permissions
        if not self._allowed(name):
            _, reason = self.status(tool, allowed)
            raise ToolError(f"Ferramenta indisponível: {reason}", state="indisponivel")
        if reason := self._unavailability(tool, pending=False):
            raise ToolError(f"Ferramenta indisponível: {reason}.", state="indisponivel")
        if permissions.blocks_schema(tool):
            raise ToolError("Execução proibida pela autorização.", state="proibida")
        if name not in allowed:
            status, reason = self.status(tool, {name})
            if status == "proibida":
                raise ToolError(reason, state=status)
            if reason := self._unavailability(tool):
                raise ToolError(f"Ferramenta indisponível: {reason}.", state="autorizacao_pendente")
            raise ToolError("Ferramenta indisponível para esta solicitação no perfil ativo.", state="indisponivel")
        start = monotonic()
        outcome = "erro"
        cleanup = None
        try:
            validate(args, tool.schema)
            prepared = tool.prepare(args) if tool.prepare else args
            decision = (tool.authorize(permissions, prepared) if tool.authorize
                        else permissions.check(name, prepared, tool.policy, tool.risk))
            grant_native = None
            state = self.runtime(tool)
            if reason := self._unavailability(tool, pending=False, state=state):
                raise ToolError(f"Ferramenta indisponível: {reason}.", state="indisponivel")
            local_status = name == "navegador" and prepared["action"] in {"current", "tabs", "diagnostics"}
            if not state.get("aceite_rede_nativa", True) and not local_status and decision in {"automática", "confirmada"}:
                if name != "navegador" or prepared["action"] not in {"start", "navigate", "new"} or not self.approve_native:
                    raise ToolError("Aceite da rede nativa pendente. Inicie o navegador para revisar a autorização.",
                                    state="autorizacao_pendente")
                grant_native = self.approve_native(prepared)
                validate(args, tool.schema)
                revalidated = tool.prepare(args) if tool.prepare else args
                if revalidated != prepared:
                    raise ToolError("Os argumentos mudaram após a autorização. Revise a solicitação.",
                                    state="autorizacao_pendente")
                if reason := self._unavailability(tool, pending=False):
                    raise ToolError(f"Ferramenta indisponível: {reason}.", state="indisponivel")
                effective = permissions.describe(operation(name, prepared), name=name, default=tool.policy,
                                                 risk=tool.risk)["efetiva"]
                if effective == Policy.DENY or effective == Policy.ASK and decision == "automática":
                    decision = permissions.check(name, prepared, tool.policy, tool.risk)
                if decision in {"automática", "confirmada"}:
                    decision = "confirmada"
            turn = CURRENT_INTERACTION.get()
            if turn:
                turn.checkpoint()
            if before_run is not None:
                journal_decision = before_run(decision, prepared)
                if decision in {"automática", "confirmada"}:
                    decision = journal_decision
            logger.info("ferramenta=%s autorização=%s", name, decision)
            require_allowed(decision)
            if turn:
                turn.checkpoint()
            if grant_native:
                cleanup = grant_native()
            if turn:
                turn.running_tool = name
                turn.emit("tool_started", "executing_tool", tool_id=name, skill_id=tool.skill_id, authorization=decision, validation="validado",
                          arguments=scrub(prepared))
            result = tool.run(**prepared) if tool.timeout is None else tool.run(**prepared, timeout=tool.timeout)
            if turn:
                turn.running_tool = None
                turn.last_finished = name
            if not isinstance(result, dict):
                raise ToolError("Resultado de ferramenta inválido.")
            outcome = "falha" if result.get("ok") is False else "ok"
            return result
        except AssistenteError:
            if turn := CURRENT_INTERACTION.get():
                turn.running_tool = None
            raise
        except Exception as exc:
            if turn := CURRENT_INTERACTION.get():
                turn.running_tool = None
            logger.debug("ferramenta=%s tipo_erro=%s", name, type(exc).__name__)
            raise ToolError("Falha na execução da ferramenta.") from exc
        finally:
            if cleanup:
                cleanup()
            logger.info("ferramenta=%s resultado=%s duração_s=%.3f", name, outcome, monotonic() - start)


def object_schema(properties: dict, required: tuple[str, ...] = ()) -> dict:
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def validate(value, schema: dict) -> None:
    kind = schema["type"]
    types = {"object": (dict,), "string": (str,), "array": (list,), "integer": (int,), "number": (int, float), "boolean": (bool,)}
    if kind not in types or type(value) not in types[kind]:
        raise ToolError("Tipo de argumento inválido.")
    if "enum" in schema and value not in schema["enum"]:
        raise ToolError("Valor fora das opções: " + ", ".join(map(str, schema["enum"])) + ".")
    if kind == "object":
        properties = schema.get("properties", {})
        if missing := set(schema.get("required", ())) - value.keys():
            raise ToolError("Argumentos obrigatórios ausentes: " + ", ".join(sorted(missing)) + ".")
        for key, item in value.items():
            if key not in properties:
                if schema.get("additionalProperties") is False:
                    raise ToolError("Argumento desconhecido. Campos aceitos: " + ", ".join(properties) + ".")
                continue
            validate(item, properties[key])
    if kind == "array":
        if len(value) > schema.get("maxItems", 100):
            raise ToolError("Lista de argumentos excedeu o limite.")
        for item in value:
            validate(item, schema["items"])
    if kind == "string" and not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 4096):
        raise ToolError("Tamanho de argumento inválido.")
