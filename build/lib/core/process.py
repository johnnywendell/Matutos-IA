import os
import selectors
import shutil
import subprocess
from time import monotonic

from .exceptions import ToolError

SYSTEM_PATH = "/usr/bin:/bin"


def executable(name: str) -> str:
    path = shutil.which(name, path=SYSTEM_PATH)
    if not path:
        raise ToolError("Executável indisponível no sistema.")
    return path


def run_command(argv: list[str], cwd: str, timeout: float, output_limit: int, *, env=None) -> dict:
    deadline = monotonic() + timeout
    timed_out = False
    truncated = False
    output = {}
    env = {"PATH": SYSTEM_PATH, "LANG": "C"} if env is None else env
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


def probe(argv, *, timeout=2, output_limit=65536, session=False):
    try:
        env = {**os.environ, "LC_ALL": "C"} if session else None
        result = run_command([executable(argv[0]), *argv[1:]], "/", timeout, output_limit, env=env)
        if result["ok"] and not result["truncated"]:
            return result["stdout"]
    except (OSError, ToolError):
        pass
    return None
