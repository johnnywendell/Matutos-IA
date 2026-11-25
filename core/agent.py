import json
import logging
from collections.abc import Callable
from time import monotonic

from .context import Context, size
from .exceptions import AssistenteError, ToolError
from .ollama_client import Model, OllamaClient
from .permissions import Permissions
from .tool_registry import ToolRegistry

logger = logging.getLogger(__name__)


class Agent:
    def __init__(self, client: OllamaClient, registry: ToolRegistry, permissions: Permissions,
                 context: Context, allowed: set[str], max_iterations: int, notify: Callable[[str, dict | None], None]):
        self.client = client
        self.registry = registry
        self.permissions = permissions
        self.context = context
        self.allowed = frozenset(allowed)
        self.max_iterations = max_iterations
        self.notify = notify

    def respond(self, text: str, model: Model) -> str:
        active = [{"role": "user", "content": text}]
        definitions = self.registry.definitions(self.allowed)
        seen = set()
        start = monotonic()
        logger.info("início modelo=%s", model.name)
        try:
            for iteration in range(self.max_iterations + 1):
                messages = self.context.messages(active, definitions, model.num_ctx, model.num_predict)
                response = self.client.chat(model, messages, definitions)
                message = response.message
                calls = message.get("tool_calls", [])
                if not calls:
                    content = message.get("content", "").strip()
                    if response.done_reason == "length":
                        content += "\n[Resposta interrompida pelo limite de geração.]"
                    if not content:
                        raise AssistenteError("O modelo retornou uma resposta vazia.")
                    active.append({**{key: value for key, value in message.items() if key != "thinking"}, "content": content})
                    self.context.save([{key: value for key, value in item.items() if key != "thinking"} for item in active])
                    return content
                logger.debug("rodada=%d chamadas=%d", iteration + 1, len(calls))
                if iteration == self.max_iterations or len(calls) > 8:
                    raise AssistenteError("Limite de chamadas de ferramentas atingido.")
                active.append(message)
                placeholder = [{"role": "tool", "tool_name": call["function"]["name"], "content": '{"ok": false, "erro": "Chamada interrompida."}'}
                               for call in calls]
                self.context.messages(active + placeholder, definitions, model.num_ctx, model.num_predict)
                active.extend(placeholder)
                for call, slot in zip(calls, placeholder):
                    function = call["function"]
                    result = self._execute(function["name"], function["arguments"], seen)
                    content = json.dumps(result, ensure_ascii=False, allow_nan=False)
                    slot["content"] = content
                    try:
                        self.context.messages(active, definitions, model.num_ctx, model.num_predict)
                    except AssistenteError:
                        slot["content"] = json.dumps({"ok": result.get("ok", True), "resumo": "ver CLI"})
        except (AssistenteError, KeyboardInterrupt) as exc:
            logger.warning("turno interrompido modelo=%s tipo=%s", model.name, type(exc).__name__)
            if any(message["role"] == "tool" for message in active):
                saved = [{key: value for key, value in message.items() if key != "thinking"} for message in active]
                if saved[-1]["role"] == "assistant":
                    saved.pop()
                saved.append({"role": "assistant", "content": "Turno encerrado antes da resposta final."})
                self.context.save(saved)
            raise
        finally:
            logger.info("fim modelo=%s duração_s=%.3f", model.name, monotonic() - start)
        raise AssistenteError("Limite de iterações atingido.")

    def _execute(self, name: str, args: dict, seen: set) -> dict:
        self.notify(name, None)
        key = (name, json.dumps(args, sort_keys=True, ensure_ascii=False))
        try:
            if key in seen:
                raise ToolError("Chamada repetida neste turno. Use o resultado anterior.")
            seen.add(key)
            result = self.registry.execute(name, args, self.allowed, self.permissions)
            size(result)
            json.dumps(result, allow_nan=False)
        except ToolError as exc:
            logger.info("chamada rejeitada tipo=%s", type(exc).__name__)
            result = {"ok": False, "erro": str(exc)}
        except (ValueError, TypeError, RecursionError):
            result = {"ok": False, "erro": "Resultado não pôde ser serializado."}
        self.notify(name, result)
        return result
