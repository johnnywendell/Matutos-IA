import json

from .exceptions import ContextError


def size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


class Context:
    def __init__(self, system_prompt: str, max_bytes: int):
        self.system = {"role": "system", "content": system_prompt}
        self.max_bytes = max_bytes
        self.turns: list[list[dict]] = []

    def messages(self, active: list[dict], tools: list[dict], num_ctx: int, num_predict: int) -> list[dict]:
        budget = min(self.max_bytes, num_ctx - num_predict)
        # Uma estimativa conservadora usa cada byte como possível token e reserva espaço para o template.
        remaining = budget - 256 - size(tools) - sum(size(message) + 32 for message in [self.system, *active])
        if remaining < 0:
            raise ContextError("A solicitação e seus dados excederam o orçamento de contexto.")
        recent = []
        for turn in reversed(self.turns):
            cost = sum(size(message) + 32 for message in turn)
            if cost > remaining:
                break
            recent.append(turn)
            remaining -= cost
        return [self.system, *(message for turn in reversed(recent) for message in turn), *active]

    def save(self, turn: list[dict]) -> None:
        if size(turn) <= self.max_bytes:
            self.turns.append(turn)
        remaining = self.max_bytes
        for index in range(len(self.turns) - 1, -1, -1):
            remaining -= size(self.turns[index])
            if remaining < 0:
                del self.turns[:index + 1]
                break

    def clear(self) -> None:
        self.turns.clear()
