"""Diagnóstico Linux de áudio e plataforma gráfica sem importar Qt no chamador."""
import ctypes
from importlib.util import find_spec
import os
from pathlib import Path
import subprocess
import sys

from core.process import SYSTEM_PATH

PACKAGES = {
    "libportaudio.so.2": ("portaudio", "libportaudio2", "portaudio"),
    "libxcb-cursor.so.0": ("xcb-util-cursor", "libxcb-cursor0", "xcb-util-cursor"),
    "libxkbcommon-x11.so.0": ("libxkbcommon-x11", "libxkbcommon-x11-0", "libxkbcommon-x11"),
    "libwayland-client.so.0": ("wayland", "libwayland-client0", "wayland-libs"),
    "libEGL.so.1": ("libglvnd", "libegl1", "libglvnd-egl"),
    "libGL.so.1": ("libglvnd", "libgl1", "libglvnd-glx"),
}


def package_hint(soname):
    try:
        distro = os.freedesktop_os_release()
    except OSError:
        distro = {}
    family = {distro.get("ID"), *distro.get("ID_LIKE", "").split()}
    managers = (("arch", "pacman -S"), ("debian", "apt install"), ("fedora", "dnf install"))
    for index, (name, command) in enumerate(managers):
        if name in family and soname in PACKAGES:
            return f"{soname}: peça ao administrador para executar {command} {PACKAGES[soname][index]}."
    return f"{soname}: instale o pacote que fornece essa biblioteca pelo gerenciador da distribuição."


def check_portaudio():
    try:
        ctypes.CDLL("libportaudio.so.2")
    except OSError:
        return package_hint("libportaudio.so.2")
    return None


def candidates():
    platform = os.environ.get("QT_QPA_PLATFORM")
    if platform:
        return (platform,)
    return tuple(name for name, variable in (("wayland", "WAYLAND_DISPLAY"), ("xcb", "DISPLAY")) if os.environ.get(variable))


def platform_report(*, probe=False):
    spec = find_spec("PySide6")
    if spec is None or spec.origin is None:
        return {"erro": "PySide6 ausente. Instale o extra gui ou full no ambiente virtual."}
    plugins = Path(spec.origin).parent / "Qt/plugins/platforms"
    platforms = candidates()
    report = {"plugins": sorted(path.name for path in plugins.glob("libq*.so")),
              "wayland_anunciado": bool(os.environ.get("WAYLAND_DISPLAY")),
              "x11_anunciado": bool(os.environ.get("DISPLAY")), "tentativas": {}}
    if not platforms:
        return {**report, "erro": "Sessão gráfica ausente. Execute em um desktop Wayland ou X11, ou use o comando sem --gui."}
    if not probe:
        return report
    code = ("import resource; resource.setrlimit(resource.RLIMIT_CORE, (0, 0)); "
            "from PySide6.QtWidgets import QApplication; app = QApplication([]); print(app.platformName())")
    for platform in platforms:
        env = {**os.environ, "QT_QPA_PLATFORM": platform}
        try:
            result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            report["tentativas"][platform] = "Teste de inicialização indisponível ou excedeu 5 segundos."
            continue
        report["tentativas"][platform] = result.stderr.strip()[-1500:] if result.returncode else "ok"
        if not result.returncode:
            return {**report, "plataforma": platform}
        plugin = plugins / f"libq{platform}.so"
        if plugin.is_file():
            try:
                linked = subprocess.run(["ldd", str(plugin)], env={"PATH": SYSTEM_PATH}, capture_output=True,
                                        text=True, timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                continue
            missing = [line.split()[0] for line in linked.stdout.splitlines() if "=> not found" in line]
            if missing:
                report["tentativas"][platform] += "\n" + "\n".join(map(package_hint, missing))
    return {**report, "erro": "Qt não conseguiu acessar a plataforma gráfica. Confira a sessão e as dependências com assistente doctor."}


def report():
    portaudio = check_portaudio()
    return {"qt": platform_report(probe=True), "portaudio_nativo": portaudio or "biblioteca carregável"}
