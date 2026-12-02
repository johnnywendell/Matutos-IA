"""Leituras Linux com unidades em bytes, MHz, watts e graus Celsius."""

import csv
import json
import os
import platform
import re
import shutil
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from time import sleep


def read(path):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return ""


def number(value, convert=int):
    try:
        return convert(value)
    except (ValueError, TypeError):
        return None


def fields(source, separator=":"):
    return {key.strip(): value.strip() for line in source.splitlines()
            for key, found, value in [line.partition(separator)] if found}


def cgroup_limits(proc=Path("/proc"), root=Path("/sys/fs/cgroup")):
    """Consulta cgroup v2 e controladores v1 montados nos caminhos usuais."""
    limits = {"memory_limit": None, "memory_current": None, "cpu_quota": None}
    for line in read(proc / "self/cgroup").splitlines():
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        _, controllers, path = parts
        for controller in controllers.split(","):
            if controller not in {"", "cpu", "memory"}:
                continue
            base = root / controller
            relative = Path(path.lstrip("/"))
            if ".." in relative.parts:
                continue
            group = base / relative
            for directory in (group, *group.parents):
                if not directory.is_relative_to(base):
                    break
                if controller in {"", "memory"}:
                    limit = number(read(directory / ("memory.max" if not controller else "memory.limit_in_bytes")))
                    current = number(read(directory / ("memory.current" if not controller else "memory.usage_in_bytes")))
                    previous = limits["memory_limit"]
                    if limit is not None and 0 < limit < 2**60 and (previous is None or limit < previous):
                        limits.update(memory_limit=limit, memory_current=current)
                if controller in {"", "cpu"}:
                    quota = (read(directory / "cpu.max").split() if not controller else
                             [read(directory / "cpu.cfs_quota_us"), read(directory / "cpu.cfs_period_us")])
                    if len(quota) == 2:
                        maximum, period = map(number, quota)
                        previous = limits["cpu_quota"]
                        if maximum and maximum > 0 and period and period > 0:
                            value = maximum / period
                            limits["cpu_quota"] = value if previous is None else min(value, previous)
    return limits


def cpu_static(command, proc=Path("/proc"), sys=Path("/sys")):
    blocks = [fields(block) for block in read(proc / "cpuinfo").split("\n\n")]
    first = blocks[0]
    affinity = os.sched_getaffinity(0) if hasattr(os, "sched_getaffinity") else None
    topology = set()
    for block in blocks:
        cpu = number(block.get("processor"))
        if affinity is not None and cpu not in affinity:
            continue
        path = sys / f"devices/system/cpu/cpu{cpu}/topology"
        pair = (read(path / "physical_package_id"), read(path / "core_id"))
        if not all(pair):
            pair = (block.get("physical id"), block.get("core id"))
        if all(value and value != "-1" for value in pair):
            topology.add(pair)
    info = fields(command(("lscpu",)) or "") if not first.get("model name") or not first.get("vendor_id") else {}
    return {"arquitetura": platform.machine(), "modelo": first.get("model name") or info.get("Model name") or first.get("Hardware"),
            "fabricante": first.get("vendor_id") or info.get("Vendor ID") or first.get("CPU implementer"),
            "logicos_visiveis": os.cpu_count(), "logicos_afinidade": len(affinity) if affinity is not None else None,
            "nucleos_fisicos": len(topology) or None,
            "recursos": (first.get("flags") or first.get("Features") or "").split(),
            "afinidade": sorted(affinity) if affinity is not None else None}


def cpu_load(affinity, proc=Path("/proc")):
    def sample():
        rows = [line.split() for line in read(proc / "stat").splitlines()]
        names = {"cpu"} if affinity is None else {f"cpu{cpu}" for cpu in affinity}
        values = [[int(value) for value in row[1:9]] for row in rows if len(row) >= 6 and row[0] in names]
        return sum(map(sum, values)), sum(sum(row[3:5]) for row in values)

    total, idle = sample()
    sleep(0.05)
    end, end_idle = sample()
    completed, waiting = end - total, end_idle - idle
    return round(100 * (1 - waiting / completed), 1) if completed > 0 and 0 <= waiting <= completed else None


def convert_bytes(value, unit="gib"):
    divisor = {"mib": 2**20, "gib": 2**30, "mb": 10**6, "gb": 10**9}[unit]
    return None if value is None else round(value / divisor, 2)


def percentage(used, total, digits=2):
    return round(100 * used / total, digits) if total and used is not None and 0 <= used <= total else None


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def vram(total, used, free):
    values = {"total": total, "utilizada": used, "livre": free}
    return {**{f"{key}_bytes": value for key, value in values.items()},
            **{f"{key}_gib": convert_bytes(value) for key, value in values.items()},
            "ocupacao_percentual": percentage(used, total)}


def memory(limits, proc=Path("/proc")):
    values = {key: int(value.split()[0]) * 1024 for key, value in fields(read(proc / "meminfo")).items()
              if re.fullmatch(r"[0-9]+\s+kB", value)}
    total, available = values.get("MemTotal"), values.get("MemAvailable")
    swap = values.get("SwapTotal"), values.get("SwapFree")
    used = total - available if total is not None and available is not None else None
    return {"total_visivel": total, "disponivel_visivel": available, "usado_visivel": used,
            "percentual_visivel": percentage(used, total, 1),
            "total_gib": convert_bytes(total), "disponivel_gib": convert_bytes(available), "usada_gib": convert_bytes(used),
            "origem": "proc/meminfo", "coletado_em": timestamp(), "swap_total": swap[0], "swap_livre": swap[1],
            "limite_cgroup": limits["memory_limit"], "uso_cgroup": limits["memory_current"]}


VENDORS = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x8086": "Intel"}


def gpu_devices(command, sys=Path("/sys")):
    devices = {}
    cards = (card / "device" for card in (sys / "class/drm").glob("card[0-9]*") if re.fullmatch(r"card\d+", card.name))
    pci = (path for path in (sys / "bus/pci/devices").glob("*") if read(path / "class").startswith("0x03"))
    for path in (*cards, *pci):
        if not path.exists():
            continue
        key = path.resolve().name
        if key in devices:
            continue
        vendor, device = read(path / "vendor"), read(path / "device")
        driver = path / "driver"
        devices[key] = {"endereco": key, "fabricante": VENDORS.get(vendor, vendor or None), "modelo": None,
                        "id_dispositivo": device or None, "driver": driver.resolve().name if driver.is_symlink() else None,
                        "memoria_dedicada_bytes": None, "memoria_compartilhada_bytes": None, "metricas": {},
                        "backend_compute": None, "aceleracao_do_provedor": None}
        gpu = devices[key]
        total = number(read(path / "mem_info_vram_total"))
        used = number(read(path / "mem_info_vram_used"))
        # sysfs não oferece um contador independente de VRAM livre nesta coleta.
        gpu["vram"] = vram(total, used, None)
        gpu["memoria_dedicada_bytes"] = total
        gpu["origem_vram"] = "sysfs" if total is not None or used is not None else None
        busy = number(read(path / "gpu_busy_percent"))
        if busy is not None:
            gpu["metricas"]["utilizacao_gpu_percentual"] = busy
        for sensor in sorted((path / "hwmon").glob("hwmon*")):
            for filename, metric, scale in (("temp1_input", "temperatura_c", 1000), ("power1_average", "consumo_w", 1000000)):
                if (value := number(read(sensor / filename))) is not None:
                    gpu["metricas"].setdefault(metric, value / scale)
        if gpu["metricas"]:
            gpu["metricas"]["backend"] = "sysfs"
    for line in (command(("lspci", "-Dnn")) or "").splitlines():
        match = re.fullmatch(r"(\S+) .+? \[03[0-9a-fA-F]{2}\]: (.+) \[([\da-fA-F]{4}):([\da-fA-F]{4})\](?: .*)?", line)
        if match:
            key, model, vendor, device = match.groups()
            gpu = devices.setdefault(key, {"endereco": key, "fabricante": VENDORS.get(f"0x{vendor}", vendor), "driver": None,
                                           "id_dispositivo": f"0x{device}", "memoria_dedicada_bytes": None,
                                           "memoria_compartilhada_bytes": None, "metricas": {},
                                           "backend_compute": None, "aceleracao_do_provedor": None})
            gpu["modelo"] = model
    if any(gpu["fabricante"] == "NVIDIA" for gpu in devices.values()) or not devices:
        query = "--query-gpu=pci.bus_id,name,memory.total,memory.used,memory.free,utilization.gpu,utilization.memory,temperature.gpu,power.draw"
        for row in csv.reader((command(("nvidia-smi", query, "--format=csv,noheader,nounits")) or "").splitlines(), skipinitialspace=True):
            if len(row) != 9:
                continue
            address, model, total, used, free, usage, controller, temp, power = row
            key = address.lower().removeprefix("0000") if re.fullmatch(r"[0-9a-fA-F]{8}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]", address) else address.lower()
            gpu = devices.setdefault(key, {"endereco": key, "fabricante": "NVIDIA", "id_dispositivo": None,
                                           "driver": None, "memoria_compartilhada_bytes": None, "backend_compute": None,
                                           "aceleracao_do_provedor": None, "metricas": {}})
            gpu["modelo"] = model
            if not re.search(r"tegra|jetson|thor", model, re.I):
                capacities = [int(raw) * 2**20 if raw.isdecimal() else None for raw in (total, used, free)]
                if any(value is not None for value in capacities):
                    gpu["vram"] = vram(*capacities)
                    gpu["memoria_dedicada_bytes"] = capacities[0]
                    gpu["origem_vram"] = "nvidia-smi"
            metrics = {name: value for name, raw in (("utilizacao_gpu_percentual", usage),
                       ("atividade_controlador_memoria_percentual", controller), ("temperatura_c", temp), ("consumo_w", power))
                       if (value := number(raw, float)) is not None and isfinite(value)}
            if metrics:
                gpu["metricas"] = {**metrics, "backend": "nvidia-smi"}
    for gpu in devices.values():
        gpu.setdefault("memoria_dedicada_bytes", None)
        gpu.setdefault("vram", vram(None, None, None))
        gpu.setdefault("origem_vram", None)
        gpu["coletado_em"] = timestamp()
        for key in ("utilizacao_gpu_percentual", "atividade_controlador_memoria_percentual", "temperatura_c", "consumo_w", "backend"):
            gpu["metricas"].setdefault(key, None)
    return list(devices.values())


def storage(command, *, details=False, proc=Path("/proc")):
    def usage(path):
        try:
            total, used, free = shutil.disk_usage(path)
            return {"total_bytes": total, "usado_bytes": used, "disponivel_bytes": free,
                    "percentual": percentage(used, used + free, 1), "total_gib": convert_bytes(total),
                    "usado_gib": convert_bytes(used), "disponivel_gib": convert_bytes(free)}
        except OSError:
            return None

    result = {"pasta_pessoal": usage(Path.home())}
    if not details:
        return result

    def unescape(value):
        return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), value)

    mounts = []
    for line in read(proc / "self/mountinfo").splitlines():
        left, separator, right = line.partition(" - ")
        parts, fs = left.split(), right.split()
        if separator and len(parts) >= 5 and len(fs) >= 2:
            mount, kind = unescape(parts[4]), fs[0]
            local = kind in {"ext2", "ext3", "ext4", "xfs", "btrfs", "f2fs", "vfat", "exfat", "ntfs3", "tmpfs", "overlay", "zfs"}
            mounts.append({"montagem": mount, "tipo": kind, "dispositivo": parts[2],
                           "uso": usage(mount) if local else None})
    raw = command(("lsblk", "--json", "--output", "NAME,TYPE,SIZE,ROTA", "--bytes"))
    result["montagens"] = mounts
    try:
        result["dispositivos"] = json.loads(raw)["blockdevices"] if raw else None
    except (KeyError, ValueError, TypeError):
        result["dispositivos"] = None
    return result
