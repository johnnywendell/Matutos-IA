from collections.abc import Callable
from enum import StrEnum

from .exceptions import ToolError


class Policy(StrEnum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


class Risk(StrEnum):
    SYSTEM = "informações públicas do sistema"
    APP = "abertura de aplicativos"
    WEB = "abertura de páginas web"
    READ = "leitura de arquivos"
    WRITE = "alteração de arquivos"
    COMMAND = "execução de comandos"
    TRANSFER = "transferência de dados"
    DESTRUCTIVE = "operações destrutivas"


class Permissions:
    def __init__(self, overrides: dict[str, str], confirm: Callable[[str, dict], bool]):
        self._overrides = {name: Policy(value) for name, value in overrides.items()}
        self._confirm = confirm

    def check(self, name: str, args: dict, default: Policy, risk: Risk) -> str:
        policy = self._overrides.get(name, default)
        if default == Policy.DENY or policy == Policy.DENY or risk == Risk.DESTRUCTIVE:
            return "proibida"
        if default == Policy.ASK or policy == Policy.ASK or risk == Risk.COMMAND:
            return "confirmada" if self._confirm(name, args) is True else "recusada"
        return "automática"


def require_allowed(decision: str) -> None:
    if decision in {"proibida", "recusada"}:
        raise ToolError(f"Execução {decision} pela autorização.")
