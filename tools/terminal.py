import os
import selectors
import shutil
import subprocess
from functools import partial
from pathlib import Path
from time import monotonic

from core.exceptions import ToolError
from core.permissions import Policy, Risk
from core.tool_registry import Tool, object_schema

COMMANDS = {("uname", "-a"), ("uname", "-r"), ("nproc",), ("uptime",), ("free", "-h")}


def executable(name: str) -> str:
    path = shutil.which(name, path="/usr/bin:/bin")
    if not path:
        raise ToolError("Executável indisponível no sistema.")
    return path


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


def run_command(argv: list[str], cwd: str, timeout: float, output_limit: int) -> dict:
    deadline = monotonic() + timeout
    timed_out = False
    truncated = False
    output = {}
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
    with subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process, selectors.DefaultSelector() as ready:
        try:
            for name in ("stdout", "stderr"):
                ready.register(getattr(process, name), selectors.EVENT_READ, name)
                output[name] = bytearray()
            while ready.get_map():
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, timeout)
                for key, _ in ready.select(remaining):
                    chunk = os.read(key.fd, 8192)
                    if not chunk:
                        ready.unregister(key.fileobj)
                        continue
                    buffer = output[key.data]
                    available = output_limit - len(buffer)
                    buffer.extend(chunk[:available])
                    truncated |= len(chunk) > available
            process.wait(timeout=max(0, deadline - monotonic()))
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    return {"ok": not timed_out and process.returncode == 0, "returncode": process.returncode,
            "timeout": timed_out, "truncated": truncated,
            **{name: data.decode(errors="replace") for name, data in output.items()}}


def terminal_tool(timeout: float, output_limit: int) -> Tool:
    commands = ", ".join(" ".join(command) for command in sorted(COMMANDS))
    schema = object_schema({"argv": {"type": "array", "items": {"type": "string", "maxLength": 64}, "maxItems": 3},
                            "cwd": {"type": "string", "minLength": 1}}, ("argv", "cwd"))
    return Tool("executar_comando", f"Executa um diagnóstico mediante confirmação. Opções: {commands}. Use cwd explícito, como ~.",
                schema, partial(run_command, output_limit=output_limit), "terminal", Risk.COMMAND, Policy.ASK, timeout, prepare_command)
