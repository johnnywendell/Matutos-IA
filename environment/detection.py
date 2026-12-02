"""Capacidades locais consultadas por demanda."""

import getpass
import os
import platform
import re
import socket
import sys
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from time import monotonic

from core.process import probe
from .applications import Applications
from .hardware import cgroup_limits, cpu_load, cpu_static, fields, gpu_devices, memory, number, read, storage

PACKAGES = ("apt", "apt-cache", "dpkg", "dpkg-query", "pacman", "dnf", "rpm", "zypper", "apk", "flatpak", "snap", "xbps-query", "emerge", "nix")
OPTIONAL = ("lscpu", "lspci", "nvidia-smi", "lsblk", "systemd-detect-virt", "loginctl", "xdpyinfo", "xdg-open",
            "xdg-mime", "xdg-settings", "xdg-terminal-exec", "gio", "pactl", "wpctl", "aplay", "arecord")


def os_release(etc=Path("/etc/os-release"), fallback=Path("/usr/lib/os-release")):
    # O parser da biblioteca padrão lê os arquivos sem interpretá-los como shell.
    try:
        values = platform.freedesktop_os_release() if etc == Path("/etc/os-release") else {}
        if not values:
            import shlex
            for line in (read(etc) or read(fallback)).splitlines():
                key, sep, value = line.partition("=")
                if sep and key in {"NAME", "PRETTY_NAME", "ID", "ID_LIKE", "VERSION_ID", "BUILD_ID"}:
                    try:
                        values[key] = " ".join(shlex.split(value, comments=True))
                    except ValueError:
                        continue
    except OSError:
        values = {}
    return {"nome": values.get("PRETTY_NAME") or values.get("NAME"), "id": values.get("ID"),
            "familias": values.get("ID_LIKE", "").split(), "versao": values.get("VERSION_ID") or values.get("BUILD_ID")}


def session(env, command):
    desktop = env.get("XDG_CURRENT_DESKTOP") or env.get("XDG_SESSION_DESKTOP") or env.get("DESKTOP_SESSION")
    remote = True if env.get("SSH_CONNECTION") or env.get("SSH_TTY") else None
    wayland, x11 = env.get("WAYLAND_DISPLAY"), env.get("DISPLAY")
    protocol = env.get("XDG_SESSION_TYPE")
    protocols = {"wayland": None, "x11": None}
    if wayland:
        runtime = env.get("XDG_RUNTIME_DIR")
        path = Path(wayland)
        if path.is_absolute() or runtime and Path(runtime).is_absolute():
            try:
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(0.2)
                    client.connect(str(path if path.is_absolute() else Path(runtime) / path))
                protocols["wayland"] = True
            except (OSError, ValueError):
                protocols["wayland"] = False
    if x11 and re.fullmatch(r":\d+(?:\.\d+)?", x11):
        verified = command(("xdpyinfo", "-display", x11), session=True, output_limit=262144)
        protocols["x11"] = True if verified else None
    if remote is None and (identifier := env.get("XDG_SESSION_ID")) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", identifier):
        answer = (command(("loginctl", "show-session", identifier, "--property=Remote", "--value"), session=True) or "").strip()
        remote = {"yes": True, "no": False}.get(answer)
    active = next((name for name in (protocol, "wayland", "x11") if protocols.get(name) is True), None)
    status = ("ok" if active else "sem_interface" if not (wayland or x11) else
              "inacessivel" if all(protocols[name] is False for name, display in (("wayland", wayland), ("x11", x11)) if display)
              else "desconhecido")
    return {"desktop": desktop, "protocolo_declarado": protocol, "protocolo_acessivel": active,
            "remota": remote, "dbus_declarado": bool(env.get("DBUS_SESSION_BUS_ADDRESS")), "estado": status}


class Environment:
    def __init__(self, config):
        self.options = config["detection"]
        self.apps = Applications(config["applications"], self.command)
        self._static = lru_cache(maxsize=1)(self._detect_static)
        self._desktop = lru_cache(maxsize=1)(lambda: session(os.environ, self.command))
        self._cpu = lru_cache(maxsize=1)(lambda: cpu_static(self.command))
        self.modules = lru_cache(maxsize=1)(self._modules)
        self._dependencies = lru_cache(maxsize=1)(self._detect_dependencies)
        self._updated = monotonic()
        self.generation = 0

    def command(self, argv, **kwargs):
        return probe(argv, timeout=self.options["command_timeout_seconds"], **kwargs)

    def refresh(self):
        for cached in (self._static, self._desktop, self._cpu, self._dependencies, self.modules):
            cached.cache_clear()
        self.apps.refresh()
        self.generation += 1
        self._updated = monotonic()

    def expire(self):
        if monotonic() - self._updated >= self.options["cache_seconds"]:
            self.refresh()

    def _detect_static(self):
        container = read("/run/systemd/container") or ("docker" if Path("/.dockerenv").exists() else
                    "podman" if Path("/run/.containerenv").exists() else None)
        virt = container or (self.command(("systemd-detect-virt",)) or "").strip() or None
        kind = ("container" if container or virt in {"docker", "podman", "lxc", "lxc-libvirt", "systemd-nspawn", "openvz", "wsl", "container-other", "proot"}
                else "virtualizado" if virt else "desconhecido")
        return {"sistema": platform.system(), "distribuicao": os_release(), "kernel": platform.release(),
                "arquitetura": platform.machine(), "ambiente": kind, "virtualizacao": virt,
                "escopo": "ambiente visível ao processo", "python": platform.python_version(),
                "venv": sys.prefix != sys.base_prefix}

    def info(self, *, local=False):
        self.expire()
        result = {**self._static(), "uptime_s": number(next(iter(read("/proc/uptime").split()), None), float)}
        if local:
            result.update(hostname=socket.gethostname(), usuario=getpass.getuser(), home=str(Path.home()))
        return result

    def desktop(self):
        self.expire()
        return self._desktop() if self.options["desktop"] else {"estado": "desabilitado"}

    def hardware(self, *, details=False, component=None):
        self.expire()
        if not self.options["hardware"]:
            return {"estado": "desabilitado"}
        result = {}
        limits = cgroup_limits() if component in {None, "cpu", "ram"} else None
        if component in {None, "cpu"}:
            cpu = dict(self._cpu())
            affinity = cpu.pop("afinidade")
            first_cpu = affinity[0] if affinity else 0
            khz = number(read(f"/sys/devices/system/cpu/cpu{first_cpu}/cpufreq/scaling_cur_freq"))
            mhz = khz / 1000 if khz is not None else number(fields(read("/proc/cpuinfo").split("\n\n", 1)[0]).get("cpu MHz"), float)
            result["cpu"] = {**cpu, "frequencia_mhz": mhz, "utilizacao_percentual": cpu_load(affinity),
                             "cota_cgroup_em_cpus": limits["cpu_quota"]}
        if component in {None, "ram"}:
            result["ram"] = memory(limits)
        if component in {None, "gpu"}:
            result["gpu"] = gpu_devices(self.command)
        if component in {None, "armazenamento"}:
            result["armazenamento"] = storage(self.command, details=details)
        return result

    @staticmethod
    def _detect_dependencies():
        from shutil import which
        from core.process import SYSTEM_PATH

        return {name: which(name, path=SYSTEM_PATH) is not None for name in (*PACKAGES, *OPTIONAL)}

    def dependencies(self):
        self.expire()
        return self._dependencies()

    def packages(self, *, details=False):
        if not self.options["package_managers"]:
            return {"estado": "desabilitado"}
        dependencies = self.dependencies()
        return {name: ((self.command((name, "--version")) or "").strip().splitlines() or [None])[0] if details else True
                for name in PACKAGES if dependencies[name]}

    def package(self, name):
        if not self.options["package_managers"]:
            return {"estado": "desabilitado"}
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+@-]{0,127}", name):
            raise ValueError("Nome de pacote inválido.")
        installed = (("dpkg-query", "-W", "-f=${Status} ${Version}\n", "--", name),
                     ("pacman", "-Q", "--", name), ("rpm", "-q", "--", name),
                     ("apk", "info", "-e", "--", name))
        cached = (("apt-cache", "show", "--", name), ("pacman", "-Si", "--", name))
        available = self.dependencies()
        def query(argv):
            result = (self.command(argv) or "").splitlines()
            if argv[0] == "dpkg-query" and result and not result[0].startswith("install ok installed "):
                return None
            return result[0] if result else None

        return {key: {argv[0]: query(argv) for argv in commands if available[argv[0]]}
                for key, commands in (("instalado_e_confirmado", installed), ("catalogo_local", cached))}

    def audio(self):
        if not self.options["audio"]:
            return {"estado": "desabilitado"}
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
        configured = os.environ.get("PULSE_SERVER", "")
        pulse_socket = Path(configured.removeprefix("unix:")) if configured.startswith("unix:/") else runtime / "pulse/native"
        pulse_command = ("pactl", f"--server=unix:{pulse_socket}")
        pulse = self.command((*pulse_command, "info"), session=True) if pulse_socket.is_absolute() and pulse_socket.is_socket() else None
        pipewire = self.command(("wpctl", "status"), session=True) if not pulse else None
        alsa_cards = read("/proc/asound/cards")
        result = {"pulseaudio": True if pulse else None,
                  "pipewire": True if pipewire or pulse and "pipewire" in pulse.lower() else None,
                  "alsa": True if alsa_cards and not alsa_cards.startswith("---") else None,
                  "pulse_sobre_pipewire": True if pulse and "pipewire" in pulse.lower() else None}
        for kind, pulse_type, pipewire_title, alsa_tool in (
                ("entrada", "sources", "Sources", "arecord"), ("saida", "sinks", "Sinks", "aplay")):
            raw = self.command((*pulse_command, "list", "short", pulse_type), session=True) if pulse else None
            if raw is not None:
                count = sum(len(parts) >= 2 and not parts[1].endswith(".monitor")
                            for parts in (line.split() for line in raw.splitlines()))
            elif pipewire is not None:
                section = re.search(rf"{pipewire_title}:([^:]*?)(?=\n[^\n]*:|\Z)", pipewire)
                count = len(re.findall(r"(?m)^.*?\b\d+\.\s", section[1])) if section else None
            else:
                raw = self.command((alsa_tool, "-l"))
                count = sum(bool(re.match(r"^card \d+:", line)) for line in raw.splitlines()) if raw is not None else None
            result[kind] = count
        return result

    @staticmethod
    def _modules():
        return {name: find_spec(name) is not None for name in ("playwright", "ddgs", "bs4", "trafilatura", "pymupdf")}
