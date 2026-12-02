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
    def __init__(self, available=None, runtime=None, *, skill_enabled=None, agent_allowed=None, permissions=None):
        self.enabled = available or (lambda tool: True)
        self.runtime = runtime or (lambda tool: {"disponivel": True})
        self.skill_enabled = skill_enabled or (lambda identity: True)
        self.agent_allowed = agent_allowed
        self.permissions = permissions
        self._tools: dict[str, Tool] = {}

    def configured(self, tool):
        return self.skill_enabled(tool.skill_id) and self.enabled(tool)

    @staticmethod
    def _runtime_limit(state):
        if state["disponivel"] is not True:
            return state.get("motivo") or "dependência indisponível"
        if state.get("somente_diagnostico"):
            return "requer uma sessão persistente"
        if not state.get("ativa_na_sessao", True):
            return "desabilitada na sessão"
        if not state.get("aceite_rede_nativa", True):
            return "aceite da rede nativa pendente"
        return None

    def _unavailability(self, tool):
        if not self.skill_enabled(tool.skill_id):
            return "Skill desabilitada"
        if not self.enabled(tool):
            return "ferramenta ou grupo desabilitado"
        return self._runtime_limit(self.runtime(tool))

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
            eligible = [tool.name for tool in tools if tool.name in profile and self.configured(tool)
                        and self._runtime_limit(states[tool.name]) is None]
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
                                             "no_perfil": tool.name in profile, "elegivel": tool.name in eligible}
                                 for tool in tools})
            report[identity] = entry
        return report

    def _allowed(self, name):
        return self.agent_allowed is None or name in self.agent_allowed

    def capabilities(self, allowed, permissions):
        return {
            name: {"implementada": True, "habilitada": self.configured(tool),
                   "no_perfil": name in allowed and self._allowed(name), "skill": tool.skill_id,
                   "autorizacao_base": permissions.describe(
                       operation(name, {}), name=name, default=tool.policy, risk=tool.risk)["efetiva"],
                   **self.runtime(tool)}
            for name, tool in self._tools.items()
        }

    def list(self, allowed: Collection[str]) -> list[Tool]:
        return [tool for name, tool in self._tools.items()
                if name in allowed and self._allowed(name) and self.available(tool)
                and (self.permissions is None or not self.permissions.blocks_schema(tool))]

    def definitions(self, allowed: Collection[str]) -> list[ToolDefinition]:
        return [{"name": t.name, "description": t.description, "parameters": t.definition_schema() if t.definition_schema else t.schema}
                for t in self.list(allowed)]

    def execute(self, name: str, args: dict, allowed: Collection[str], permissions: Permissions, before_run=None) -> dict:
        tool = self.get(name)
        permissions = self.permissions or permissions
        if not self._allowed(name):
            raise ToolError("Ferramenta indisponível: restrição do perfil do agente.")
        if reason := self._unavailability(tool):
            raise ToolError(f"Ferramenta indisponível: {reason}.")
        if name not in allowed:
            if permissions.blocks_schema(tool):
                raise ToolError("Execução proibida pela autorização.", state="proibida")
            raise ToolError("Ferramenta indisponível para esta solicitação no perfil ativo.")
        start = monotonic()
        outcome = "erro"
        try:
            validate(args, tool.schema)
            prepared = tool.prepare(args) if tool.prepare else args
            decision = (tool.authorize(permissions, prepared) if tool.authorize
                        else permissions.check(name, prepared, tool.policy, tool.risk))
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
