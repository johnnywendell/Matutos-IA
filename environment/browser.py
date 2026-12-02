"""Disponibilidade local do navegador configurado, sem iniciar processos."""

import json
import os
from importlib.util import find_spec
from pathlib import Path

from .hardware import read


def browser_availability(browser, headless):
    package = find_spec("playwright")
    if package is None:
        return False, "Playwright ausente. Instale o extra browser no ambiente do Harness."
    if browser.channel == "chrome":
        binary = Path("/opt/google/chrome/chrome")
        return (True, "canal instalado") if os.access(binary, os.X_OK) else (False, "canal Chrome ausente")
    component = ("chromium-headless-shell" if browser.engine == "chromium" and headless and not browser.channel
                 else browser.engine)
    registry = Path(package.origin).parent / "driver/package/browsers.json"
    try:
        builds = json.loads(read(registry))["browsers"]
        entry = next(item for item in builds if item["name"] == component)
    except (KeyError, ValueError, StopIteration, TypeError):
        return None, "manifesto do navegador indisponível"
    revisions = {entry["revision"], *entry.get("revisionOverrides", {}).values()}
    name = component.replace("-", "_")
    executables = {"chromium": "chrome", "chromium-headless-shell": "chrome-headless-shell", "firefox": "firefox"}
    executable = executables.get(component)
    if executable is None:
        return None, "detecção de binário indisponível para o motor"
    for revision in revisions:
        directory = browser.binaries / f"{name}-{revision}"
        if any(os.access(path, os.X_OK) and path.is_file() for path in directory.glob(f"*/{executable}")):
            return True, "binário gerenciado localizado"
    return False, f"binário Playwright de {component} ausente. Instale o motor no cache configurado (docs/INSTALLATION.md)."
