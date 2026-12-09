"""Preferências gráficas validadas e gravadas pela infraestrutura de configuração."""
from dataclasses import asdict, dataclass

from core.config_io import read_object
from core.config_management import publish
from core.installation import fingerprint, safe_path


@dataclass(frozen=True)
class Preferences:
    theme: str = "dark"
    width: int = 1080
    height: int = 730
    sidebar: int = 255
    font_size: int = 11

    def __post_init__(self):
        if self.theme not in ("dark", "system"):
            raise ValueError("Tema inválido em gui.json.")
        for key, minimum, maximum in (("width", 480, 16384), ("height", 400, 16384),
                                      ("sidebar", 120, 4096), ("font_size", 8, 32)):
            value = getattr(self, key)
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError(f"Valor inválido em gui.json: {key}.")

    @classmethod
    def load(cls, folder):
        path = safe_path(folder / "gui.json")
        values = read_object(path) if path.exists() else {}
        if values.keys() - cls.__dataclass_fields__.keys():
            raise ValueError("Campos desconhecidos em gui.json.")
        return cls(**values)

    def save(self, paths, previous):
        if self == previous:
            return
        original = fingerprint(paths.config)
        if self.load(paths.config) != previous:
            raise ValueError("As preferências gráficas mudaram em outra instância.")
        publish(paths, original, {"gui": asdict(self)})
