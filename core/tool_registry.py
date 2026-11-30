import logging
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass
from time import monotonic

from .exceptions import AssistenteError, ToolError
from .inference import ToolDefinition
from .permissions import Permissions, Policy, Risk, require_allowed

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


class ToolRegistry:
    def __init__(self, available=None):
        self.available = available or (lambda tool: True)
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", tool.name) or tool.name in self._tools:
            raise ValueError("Nome de ferramenta inválido ou repetido.")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool:
        if name not in self._tools:
            raise ToolError("Ferramenta inexistente.")
        return self._tools[name]

    def list(self, allowed: Collection[str]) -> list[Tool]:
        return [tool for name, tool in self._tools.items() if name in allowed and self.available(tool)]

    def definitions(self, allowed: Collection[str]) -> list[ToolDefinition]:
        return [{"name": t.name, "description": t.description, "parameters": t.schema}
                for t in self.list(allowed)]

    def execute(self, name: str, args: dict, allowed: Collection[str], permissions: Permissions, before_run=None) -> dict:
        tool = self.get(name)
        if name not in allowed or not self.available(tool):
            raise ToolError("Ferramenta indisponível neste perfil.")
        start = monotonic()
        outcome = "erro"
        try:
            validate(args, tool.schema)
            prepared = tool.prepare(args) if tool.prepare else args
            decision = (tool.authorize(permissions, prepared) if tool.authorize
                        else permissions.check(name, prepared, tool.policy, tool.risk))
            if before_run is not None:
                decision = before_run(decision, prepared)
            logger.info("ferramenta=%s autorização=%s", name, decision)
            require_allowed(decision)
            result = tool.run(**prepared) if tool.timeout is None else tool.run(**prepared, timeout=tool.timeout)
            if not isinstance(result, dict):
                raise ToolError("Resultado de ferramenta inválido.")
            outcome = "falha" if result.get("ok") is False else "ok"
            return result
        except AssistenteError:
            raise
        except Exception as exc:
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
        raise ToolError("Valor de argumento fora das opções.")
    if kind == "object":
        properties = schema.get("properties", {})
        if not set(schema.get("required", ())).issubset(value):
            raise ToolError("Faltam argumentos obrigatórios.")
        for key, item in value.items():
            if key not in properties:
                if schema.get("additionalProperties") is False:
                    raise ToolError("Argumento desconhecido.")
                continue
            validate(item, properties[key])
    if kind == "array":
        if len(value) > schema.get("maxItems", 100):
            raise ToolError("Lista de argumentos excedeu o limite.")
        for item in value:
            validate(item, schema["items"])
    if kind == "string" and not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 4096):
        raise ToolError("Tamanho de argumento inválido.")
