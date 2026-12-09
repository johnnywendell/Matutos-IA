"""Catálogo XDG e resolução de lançadores do operador."""

import configparser
import os
import re
import shutil
from functools import lru_cache
from pathlib import Path

from core.exceptions import ToolError
from core.process import SYSTEM_PATH

ROLES = {
    "file_manager": ("inode/directory", "FileManager"),
    "terminal": (None, "TerminalEmulator"),
    "text_editor": ("text/plain", "TextEditor"),
    "browser": ("x-scheme-handler/https", "WebBrowser"),
    "calculator": (None, "Calculator"),
    "image_viewer": ("image/png", "ImageViewer"),
    "pdf_viewer": ("application/pdf", "Viewer"),
}
IDENTIFIER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]{0,127}")


def system_config(raw, legacy=None):
    defaults = {"hardware": True, "desktop": True, "applications": True, "package_managers": True, "audio": True,
                "cache_seconds": 300, "command_timeout_seconds": 2}
    if set(raw) - {"detection", "applications"}:
        raise ValueError("Campos desconhecidos em system.json.")
    detection, apps = raw.get("detection", {}), raw.get("applications", {})
    if not isinstance(detection, dict) or set(detection) - defaults.keys():
        raise ValueError("Opções de detecção inválidas em system.json.")
    for key, value in detection.items():
        maximum = {"cache_seconds": 3600, "command_timeout_seconds": 10}.get(key)
        if (maximum and (type(value) is not int or not 1 <= value <= maximum)) or (not maximum and type(value) is not bool):
            raise ValueError(f"Detecção inválida em system.json: {key}.")
    if not isinstance(apps, dict) or legacy is not None and not isinstance(legacy, dict):
        raise ValueError("Mapa de aplicativos inválido.")
    apps = {**(legacy or {}), **apps}
    for key, value in apps.items():
        if not IDENTIFIER.fullmatch(key) or not isinstance(value, str) or not (
            IDENTIFIER.fullmatch(value) or Path(value).is_absolute() and not any(ord(c) < 32 for c in value)
        ):
            raise ValueError(f"Referência de aplicativo inválida: {key}.")
    return {"detection": defaults | detection, "applications": apps}


class Applications:
    def __init__(self, settings, command):
        self.settings = settings
        self.command = command
        self.catalog = lru_cache(maxsize=1)(self._catalog)
        self.resolve = lru_cache(maxsize=128)(self._resolve)
        self.opener = lru_cache(maxsize=1)(self._opener)

    def refresh(self):
        self.catalog.cache_clear()
        self.resolve.cache_clear()
        self.opener.cache_clear()

    @staticmethod
    def _opener():
        if path := shutil.which("xdg-open", path=SYSTEM_PATH):
            return (path,)
        if path := shutil.which("gio", path=SYSTEM_PATH):
            return (path, "open")
        return ()

    def _catalog(self):
        dirs = [os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share"),
                *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
        records, seen = {}, set()
        desktop = set(os.environ.get("XDG_CURRENT_DESKTOP", "").split(":"))
        for home in dirs:
            if not Path(home).is_absolute():
                continue
            directory = Path(home) / "applications"
            for path in sorted(directory.rglob("*.desktop")):
                key = str(path.relative_to(directory)).replace("/", "-")
                if key in seen:
                    continue
                seen.add(key)
                parser = configparser.ConfigParser(interpolation=None, strict=False)
                try:
                    with path.open(encoding="utf-8") as stream:
                        parser.read_string(stream.read(65537))
                    entry = parser["Desktop Entry"]
                except (OSError, UnicodeError, KeyError, configparser.Error):
                    continue
                attempt = entry.get("TryExec")
                if (entry.get("Type") != "Application" or entry.get("Hidden", "").lower() == "true"
                    or not (entry.get("Exec") or entry.get("DBusActivatable", "").lower() == "true")
                    or attempt and not shutil.which(attempt)):
                    continue
                only = entry.get("OnlyShowIn", "").strip(";")
                excluded = set(entry.get("NotShowIn", "").split(";")) - {""}
                visible = (entry.get("NoDisplay", "").lower() != "true" and not desktop & excluded
                           and (not only or bool(desktop & set(only.split(";")))))
                records[key] = {"nome": entry.get("Name", key), "arquivo": path, "visivel": visible,
                                "categorias": entry.get("Categories", "").split(";"),
                                "mime": entry.get("MimeType", "").split(";")}
        return records

    def _desktop(self, identifier):
        record = self.catalog().get(identifier)
        gio = shutil.which("gio", path=SYSTEM_PATH)
        return (gio, "launch", str(record["arquivo"])) if record and gio else ()

    def _resolve(self, key):
        choice = self.settings.get(key, "auto")
        if choice == "disabled":
            return (), "desabilitado"
        if choice != "auto":
            argv = (self._desktop(choice) if choice.endswith(".desktop") and not Path(choice).is_absolute()
                    else (path,) if (path := shutil.which(choice)) else ())
            return argv, "preferência explícita" if argv else "preferência explícita indisponível"
        if key not in ROLES:
            return (), "aplicativo fora das finalidades e preferências configuradas"
        mime, category = ROLES[key]
        if key == "terminal" and (terminal := shutil.which("xdg-terminal-exec", path=SYSTEM_PATH)):
            return (terminal,), "terminal padrão XDG"
        if mime:
            default = (self.command(("xdg-mime", "query", "default", mime), session=True) or "").strip()
            if argv := self._desktop(default):
                return argv, "associação padrão"
        if key == "browser":
            default = (self.command(("xdg-settings", "get", "default-web-browser"), session=True) or "").strip()
            if argv := self._desktop(default):
                return argv, "navegador padrão do sistema"
        for identifier, entry in self.catalog().items():
            if entry["visivel"] and category in entry["categorias"] and (key != "pdf_viewer" or mime in entry["mime"]):
                if argv := self._desktop(identifier):
                    return argv, "aplicativo detectado"
        if key in {"file_manager", "browser"} and self.opener():
            return self.opener(), "encaminhamento para associação do sistema"
        return (), "aplicativo compatível indisponível"

    def defaults(self):
        return {key: {"disponivel": bool(argv), "origem": reason,
                      "aplicativo": Path(argv[-1]).name if argv else None}
                for key in sorted(ROLES.keys() | self.settings.keys()) for argv, reason in [self.resolve(key)]}

    def prepare(self, key):
        argv, reason = self.resolve(key)
        if not argv:
            raise ToolError(f"Aplicativo {key}: {reason}.")
        return argv
