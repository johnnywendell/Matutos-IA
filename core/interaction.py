"""Contratos síncronos de interação, independentes da apresentação."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from threading import Event, Lock
from uuid import uuid4

from .privacy import scrub

logger = logging.getLogger(__name__)
CURRENT_INTERACTION = ContextVar("current_interaction", default=None)
_active_requests = set()
_request_lock = Lock()


@contextmanager
def claim_request(request_id):
    with _request_lock:
        claimed = request_id not in _active_requests
        if claimed:
            _active_requests.add(request_id)
    try:
        yield claimed
    finally:
        if claimed:
            with _request_lock:
                _active_requests.remove(request_id)


class Decision(StrEnum):
    APPROVE = "approve"
    REFUSE = "refuse"
    CANCEL = "cancel"
    EXPIRE = "expire"


class Cancelled(KeyboardInterrupt):
    """Cancelamento cooperativo nos pontos de controle do turno."""


@dataclass(frozen=True)
class InteractionRequest:
    text: str
    session_id: str | None = None
    agent_id: str | None = None
    source: str = "local"
    request_id: str = field(default_factory=lambda: uuid4().hex)
    cancellation: Event = field(default_factory=Event, repr=False, compare=False)


@dataclass(frozen=True)
class PermissionRequest:
    request_id: str
    session_id: str | None
    permission_id: str
    tool_id: str
    operation: str
    arguments: dict
    risk: str | None = None


@dataclass(frozen=True)
class InteractionEvent:
    request_id: str
    session_id: str | None
    sequence: int
    time: datetime
    kind: str
    state: str
    data: dict


@dataclass(frozen=True)
class InteractionResponse:
    request_id: str
    session_id: str | None
    state: str
    text: str = ""
    results: tuple[dict, ...] = ()
    references: tuple[dict, ...] = ()
    attachments: tuple[dict, ...] = ()
    metrics: dict = field(default_factory=dict)
    error: dict | None = None
    cancellation: str | None = None


class TurnInteraction:
    def __init__(self, request, session_id, events, confirm):
        self.request, self.session_id = request, session_id
        self.events, self.confirm = events, confirm
        self.sequence = 0
        self.state = "processing"
        self.final_state = "completed"
        self.running_tool = None
        self.last_finished = None
        self.results = []
        self.refused = set()

    def emit(self, kind, state=None, **data):
        if state:
            self.state = state
        self.sequence += 1
        if self.events:
            event = InteractionEvent(self.request.request_id, self.session_id, self.sequence,
                                     datetime.now(timezone.utc), kind, self.state, data)
            try:
                self.events(event)
            except Exception as exc:
                logger.warning("falha no observador de interação tipo=%s", type(exc).__name__)

    def checkpoint(self):
        if self.request.cancellation.is_set():
            raise Cancelled()

    def authorize(self, name, args, op, risk):
        self.checkpoint()
        prompt = PermissionRequest(self.request.request_id, self.session_id, uuid4().hex, name, op,
                                   deepcopy(args), risk)
        previous = self.state
        self.emit("permission_requested", "awaiting_permission", permission_id=prompt.permission_id,
                  tool_id=name, operation=op, risk=risk)
        decision = Decision.REFUSE
        try:
            self.checkpoint()
            # Uma operação com dados ocultos não pode ser aprovada sem revisão integral.
            if self.confirm and scrub(args) == args:
                decision = self.confirm(prompt)
                if not isinstance(decision, Decision) or prompt.arguments != args:
                    decision = Decision.REFUSE
            if decision == Decision.CANCEL:
                self.request.cancellation.set()
            self.checkpoint()
        except KeyboardInterrupt:
            decision = Decision.CANCEL
            raise
        finally:
            self.emit("permission_resolved", previous, permission_id=prompt.permission_id, decision=decision)
        return decision == Decision.APPROVE
