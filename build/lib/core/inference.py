"""Contrato de inferência. Mensagens JSON são compartilhadas com contexto e SQLite."""
from dataclasses import dataclass, field
from typing import Literal, NotRequired, Protocol, TypedDict


class ToolDefinition(TypedDict):
    name: str
    description: str
    parameters: dict


class ToolFunction(TypedDict):
    name: str
    arguments: dict


class ToolCall(TypedDict):
    function: ToolFunction
    id: NotRequired[str]


class Message(TypedDict):
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    tool_calls: NotRequired[list[ToolCall]]
    tool_name: NotRequired[str]
    tool_call_id: NotRequired[str]
    images: NotRequired[list[str]]


@dataclass(frozen=True)
class Model:
    name: str
    temperature: float
    context_size: int
    max_output_tokens: int
    keep_alive: str | int
    think: bool
    context_budget: int | None = None
    provider: str = ""
    tool_strategy: str = "auto"
    capabilities: dict[str, bool] = field(default_factory=dict)

    @property
    def identity(self):
        return f"{self.provider}/{self.name}" if self.provider else self.name

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip() or len(self.name) > 512 or not self.name.isprintable():
            raise ValueError("Modelo sem nome.")
        if type(self.context_size) is not int or type(self.max_output_tokens) is not int or not 0 < self.max_output_tokens < self.context_size:
            raise ValueError("O modelo exige 0 < max_output_tokens < context_size.")
        if type(self.think) is not bool or type(self.temperature) not in (int, float) or not 0 <= self.temperature <= 2:
            raise ValueError("Thinking ou temperatura inválidos.")
        if self.context_budget is not None and (type(self.context_budget) is not int or self.context_budget < 512):
            raise ValueError("Orçamento de contexto inválido.")
        if not isinstance(self.capabilities, dict) or any(
                key not in {"chat", "tools", "vision", "thinking", "embedding", "structured", "streaming"} or type(value) is not bool
                for key, value in self.capabilities.items()):
            raise ValueError("Capacidades do modelo inválidas.")
        if self.tool_strategy not in ("auto", "native", "chat_only"):
            raise ValueError("Estratégia de ferramentas inválida.")
        if type(self.keep_alive) not in (str, int):
            raise ValueError("keep_alive inválido.")


@dataclass(frozen=True)
class ChatResponse:
    message: Message
    metrics: dict[str, int]
    done_reason: str = ""


class Provider(Protocol):
    def chat(self, model: Model, messages: list[Message], tools: list[ToolDefinition], *, timeout=None) -> ChatResponse: ...
