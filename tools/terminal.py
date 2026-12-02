from functools import partial
from pathlib import Path

from core.process import executable, run_command
from core.exceptions import ToolError
from core.permissions import Policy, Risk
from core.tool_registry import Tool, object_schema

COMMANDS = {("uname", "-a"), ("uname", "-r"), ("nproc",), ("uptime",), ("free", "-h")}


def directory(value: str) -> Path:
    try:
        path = Path(value).expanduser().resolve(strict=True)
        if path.is_dir():
            return path
    except (OSError, RuntimeError, ValueError):
        pass
    raise ToolError("Informe uma pasta existente.")


def prepare_command(args: dict) -> dict:
    command = tuple(args["argv"])
    if command not in COMMANDS:
        raise ToolError("Comando fora da lista de diagnósticos permitidos.")
    return {"argv": [executable(command[0]), *command[1:]], "cwd": str(directory(args["cwd"]))}


def terminal_tool(timeout: float, output_limit: int) -> Tool:
    commands = ", ".join(" ".join(command) for command in sorted(COMMANDS))
    schema = object_schema({"argv": {"type": "array", "items": {"type": "string", "maxLength": 64}, "maxItems": 3},
                            "cwd": {"type": "string", "minLength": 1}}, ("argv", "cwd"))
    return Tool("executar_comando", f"Executa somente diagnósticos da lista mediante confirmação. Para CPU, RAM, GPU e VRAM, use obter_informacoes_sistema. Opções: {commands}. Use cwd explícito, como ~.",
                schema, partial(run_command, output_limit=output_limit), "terminal", Risk.COMMAND, Policy.ASK, timeout, prepare_command)
