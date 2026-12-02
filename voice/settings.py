"""Preferências da interface de voz e localização dos modelos locais."""
from dataclasses import dataclass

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

    @classmethod
    def load(cls, paths):
        path = paths.config / "voice.json"
        try:
            path.lstat()
        except FileNotFoundError:
            return cls()
        values = read_object(path)
        if values.keys() - cls.__dataclass_fields__.keys():
            raise ValueError("Campos desconhecidos em voice.json.")
        words = values.get("hotwords", [])
        if not isinstance(words, list) or len(words) > 64 or any(
                not isinstance(word, str) or not word.strip() or len(word) > 64 for word in words):
            raise ValueError("Hotwords devem ser uma lista de até 64 termos de até 64 caracteres.")
        values["hotwords"] = vocabulary(words)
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
    from core.installation import apply_config, fingerprint, stage_config, update_json, write_file

    original = fingerprint(paths.config)
    with stage_config(paths, paths.config) as staged:
        if fingerprint(staged.config) != original:
            raise AssistenteError("A configuração mudou durante a cópia. Tente novamente.")
        path = staged.config / "voice.json"
        if not path.exists():
            write_file(path, b"{}")
        values = read_object(path)
        values["model"] = config.model
        update_json(staged.config, "voice", values)
        VoiceSettings.load(staged)
        return apply_config(paths, staged, original)
