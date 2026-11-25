import os
import platform
import shutil
from pathlib import Path

from core.exceptions import ToolError
from core.permissions import Policy, Risk
from core.tool_registry import Tool, object_schema

from .terminal import executable, run_command


def read_text(path: str) -> str:
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return ""


def system_info() -> dict:
    try:
        distribution = platform.freedesktop_os_release().get("PRETTY_NAME")
    except OSError:
        distribution = None
    cpu_lines = read_text("/proc/cpuinfo").splitlines()
    processor = next((line.partition(":")[2].strip() for line in cpu_lines if line.startswith("model name")), None)
    physical = set()
    for block in "\n".join(cpu_lines).split("\n\n"):
        fields = {key.strip(): value.strip() for key, _, value in (line.partition(":") for line in block.splitlines())}
        if "physical id" in fields and "core id" in fields:
            physical.add((fields["physical id"], fields["core id"]))
    mem = {}
    for line in read_text("/proc/meminfo").splitlines():
        key, _, value = line.partition(":")
        if key in {"MemTotal", "MemAvailable"}:
            mem[key] = int(value.split()[0]) * 1024
    gpu = _gpu_names()
    disk = shutil.disk_usage(Path.home())
    return {"distribuicao": distribution, "kernel": platform.release(), "processador": processor or platform.machine(),
            "nucleos_fisicos": len(physical) or None, "processadores_logicos": os.cpu_count(), "ram_bytes": mem,
            "gpu": gpu, "ambiente_grafico": os.environ.get("XDG_CURRENT_DESKTOP"),
            "tipo_sessao": os.environ.get("XDG_SESSION_TYPE"),
            "disco_pasta_pessoal_bytes": {"total": disk.total, "livre": disk.free}}


def _gpu_names() -> list[str]:
    probes = [("nvidia-smi", "--query-gpu=name", "--format=csv,noheader"), ("lspci",)]
    for program, *args in probes:
        try:
            result = run_command([executable(program), *args], "/", timeout=2, output_limit=16384)
        except (ToolError, OSError):
            continue
        if result["ok"]:
            rows = result["stdout"].splitlines()
            if program == "lspci":
                rows = [row for row in rows if any(label in row for label in ("VGA compatible", "3D controller", "Display controller"))]
            if rows:
                return rows
    return []


SYSTEM_TOOL = Tool("obter_informacoes_sistema", "Obtém dados reais de Linux, CPU, RAM, GPU, desktop, sessão e disco.",
                   object_schema({}), system_info, "sistema", Risk.SYSTEM, Policy.ALLOW)
