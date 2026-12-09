"""Localização de recursos editáveis e dados da execução."""
import os
from dataclasses import dataclass
from pathlib import Path

APP = "assistente-ia"
CODE = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class RuntimePaths:
    mode: str
    config: Path
    data: Path
    state: Path
    cache: Path
    root: Path = CODE
    voice_data: Path | None = None

    @classmethod
    def select(cls, mode, options=None, *, root=CODE):
        home = Path.home()
        defaults = {"config": home / ".config", "data": home / ".local/share",
                    "state": home / ".local/state", "cache": home / ".cache"}
        development = {"config": root / "config", "data": root / "data",
                       "state": root / "logs", "cache": root / "data"}
        result = {}
        for key, fallback in defaults.items():
            explicit = getattr(options, key + "_dir", None)
            xdg = Path(os.environ.get(f"XDG_{key.upper()}_HOME", ""))
            target = explicit or (development[key] if mode == "development" else
                                  (xdg if xdg.is_absolute() else fallback) / APP)
            path = Path(target).expanduser()
            if not path.is_absolute() or ".." in path.parts or path == Path(path.anchor):
                raise ValueError(f"Diretório inválido para {key}: informe um caminho absoluto dedicado.")
            if any(part.is_symlink() for part in (path, *path.parents)) or (path.exists() and not path.is_dir()):
                raise ValueError(f"Diretório inválido para {key}: {path}")
            result[key] = path
        if any(a.is_relative_to(b) for key, a in result.items() for other, b in result.items() if key != other
               and not (mode == "development" and {key, other} == {"cache", "data"} and a == b == development["data"])):
            raise ValueError("Use diretórios distintos para configuração, dados, estado e cache.")
        xdg_data = Path(os.environ.get("XDG_DATA_HOME", ""))
        voice_data = result["data"]
        if mode == "development" and not getattr(options, "data_dir", None):
            voice_data = (xdg_data if xdg_data.is_absolute() else defaults["data"]) / APP
        return cls(mode, **result, root=root, voice_data=voice_data)

    def voice_storage(self, value):
        path = self.storage(value)
        if path.is_relative_to(self.data) and not Path(value).expanduser().is_absolute():
            return (self.voice_data or self.data) / path.relative_to(self.data)
        return path

    @property
    def logs(self):
        return self.state if self.mode == "development" else self.state / "logs"

    def storage(self, value, area="data"):
        path = Path(value).expanduser()
        if not value or ".." in path.parts:
            raise ValueError("Caminho de armazenamento inválido.")
        if path.is_absolute():
            return path
        # Formatos relativos da configuração anterior começavam com data/.
        if path.parts[:1] == ("data",):
            path = Path(*path.parts[1:])
        return getattr(self, area) / path

    def database(self, settings):
        return self.storage(settings.get("database_path", "assistant.db"))

    def prompt(self, value):
        path = Path(value)
        if path.parts[:1] == ("config",):
            path = Path(*path.parts[1:])
        base = self.config
        if self.mode == "development" and path.parts[:1] == ("agents",):
            base, path = self.root / "agents", Path(*path.parts[1:])
        path = (base / path).resolve()
        if not path.is_relative_to(base.resolve()):
            raise ValueError("Caminho de instruções fora do diretório permitido.")
        return path
