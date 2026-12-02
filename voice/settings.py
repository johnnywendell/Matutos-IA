"""Preferências da interface de voz e localização dos modelos locais."""
from dataclasses import dataclass, field
from pathlib import Path

from core.config_io import read_object
from core.exceptions import AssistenteError

MODELS = {
    "base": "Systran/faster-whisper-base", "small": "Systran/faster-whisper-small",
    "medium": "Systran/faster-whisper-medium", "large-v3-turbo": "dropbox-dash/faster-whisper-large-v3-turbo",
    "large-v3": "Systran/faster-whisper-large-v3",
}


def vocabulary(*groups):
    terms = {}
    for group in groups:
        for term in group:
            term = term.strip()
            if term and term.casefold() not in terms:
                terms[term.casefold()] = term
            if len(terms) == 64:
                return tuple(terms.values())
    return tuple(terms.values())


@dataclass(frozen=True)
class WakeSettings:
    enabled: bool = False
    model: str = "models/wake/matuto-0.3.0"
    threshold: float = 0.975
    consecutive: int = 3
    end_silence_ms: int = 900
    start_timeout_s: int = 5
    max_duration_s: int = 30
    activation_sound: bool = False
    capture_sound: bool = False
    auto_submit: bool = True

    @classmethod
    def validate(cls, values):
        if not isinstance(values, dict) or values.keys() - cls.__dataclass_fields__.keys():
            raise ValueError("Configuração de ativação por voz inválida.")
        config = cls(**values)
        for key in ("enabled", "activation_sound", "capture_sound", "auto_submit"):
            if type(getattr(config, key)) is not bool:
                raise ValueError(f"Opção de ativação inválida: {key}.")
        if (not isinstance(config.model, str) or not config.model.strip()
                or "\x00" in config.model or ".." in Path(config.model).parts):
            raise ValueError("Informe o diretório local do modelo de ativação.")
        if type(config.threshold) not in (int, float) or not 0.001 <= config.threshold <= 1:
            raise ValueError("O limiar de ativação deve estar entre 0,001 e 1.")
        limits = {"consecutive": (1, 10), "start_timeout_s": (1, 30), "max_duration_s": (1, 60),
                  "end_silence_ms": (300, 3000)}
        for key, (low, high) in limits.items():
            value = getattr(config, key)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"Opção de ativação inválida: {key}.")
        return config


@dataclass(frozen=True)
class VoiceSettings:
    enabled: bool = False
    device: str | int = "default"
    start_timeout_s: int = 5
    max_duration_s: int = 30
    end_silence_ms: int = 900
    pre_roll_ms: int = 240
    threshold_dbfs: int = -40
    model: str = "small"
    language: str = "pt"
    execution: str = "cpu"
    compute_type: str = "int8"
    threads: int = 4
    review_transcription: bool = True
    beam_size: int = 5
    hotwords: tuple[str, ...] = ()
    initial_prompt: str = ""
    stt_vad: str = "off"
    wake: WakeSettings = field(default_factory=WakeSettings)

    @classmethod
    def load(cls, paths):
        path = paths.config / "voice.json"
        try:
            path.lstat()
        except FileNotFoundError:
            return cls()
        return cls.validate(read_object(path))

    @classmethod
    def validate(cls, values):
        values = dict(values)
        if values.keys() - cls.__dataclass_fields__.keys():
            raise ValueError("Campos desconhecidos em voice.json.")
        words = values.get("hotwords", [])
        if not isinstance(words, list) or len(words) > 64 or any(
                not isinstance(word, str) or not word.strip() or len(word) > 64 for word in words):
            raise ValueError("Hotwords devem ser uma lista de até 64 termos de até 64 caracteres.")
        values["hotwords"] = vocabulary(words)
        values["wake"] = WakeSettings.validate(values.get("wake", {}))
        config = cls(**values)
        if not isinstance(config.initial_prompt, str) or len(config.initial_prompt) > 512:
            raise ValueError("initial_prompt deve conter até 512 caracteres.")
        for key in ("enabled", "review_transcription"):
            if type(getattr(config, key)) is not bool:
                raise ValueError(f"Opção inválida em voice.json: {key}.")
        limits = {"start_timeout_s": (1, 30), "max_duration_s": (1, 60), "end_silence_ms": (300, 3000),
                  "pre_roll_ms": (60, 1000), "threshold_dbfs": (-75, -10), "threads": (1, 64), "beam_size": (1, 10)}
        for key, (low, high) in limits.items():
            value = getattr(config, key)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"Opção inválida em voice.json: {key}.")
        choices = {"model": tuple(MODELS), "language": ("pt", "en", "auto", "multilingual"),
                   "execution": ("cpu", "cuda"), "stt_vad": ("off", "silero")}
        choices["compute_type"] = (("int8", "float32") if config.execution == "cpu" else
                                   ("int8", "int8_float16", "float16", "float32"))
        for key, options in choices.items():
            if getattr(config, key) not in options:
                raise ValueError(f"Opção inválida em voice.json: {key}.")
        device = config.device
        if not (type(device) is int and device >= 0 or isinstance(device, str) and device.strip()):
            raise ValueError("Dispositivo inválido em voice.json.")
        return config

    def model_path(self, paths):
        return paths.storage(f"models/stt/faster-whisper-{self.model}")


def select_model(config, paths, name):
    from dataclasses import replace
    from .stt import model_available

    if name not in MODELS:
        raise AssistenteError(f"Modelo STT desconhecido: {name}.")
    selected = replace(config, model=name)
    if not model_available(selected.model_path(paths)):
        raise AssistenteError(f"Modelo STT local incompleto em {selected.model_path(paths)}.")
    return selected


def save_model(config, paths):
    from core.config_management import publish
    from core.installation import fingerprint

    original = fingerprint(paths.config)
    path = paths.config / "voice.json"
    values = read_object(path) if path.exists() else {}
    values["model"] = config.model
    return publish(paths, original, {"voice": values})[1]
