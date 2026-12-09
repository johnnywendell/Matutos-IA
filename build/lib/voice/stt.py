"""Contrato de transcrição e implementação Faster Whisper sem acesso à rede."""
from dataclasses import dataclass
from importlib import import_module
from collections import Counter
from time import monotonic, process_time
from typing import Protocol

from core.exceptions import AssistenteError

from .audio import Audio, RATE
from .errors import failure
from .model_catalog import CATALOG

STT_MODULES = ("numpy", "av", "ctranslate2", "onnxruntime", "faster_whisper")
MODEL_FILES = ("config.json", "model.bin", "tokenizer.json")


@dataclass(frozen=True)
class Segment:
    start_s: float
    end_s: float
    text: str
    no_speech_prob: float | None = None
    avg_logprob: float | None = None
    compression_ratio: float | None = None


@dataclass(frozen=True)
class Word:
    start_s: float
    end_s: float
    text: str


@dataclass(frozen=True)
class Transcription:
    text: str
    language: str
    audio_s: float
    processing_s: float
    cpu_s: float
    backend: str
    model: str
    segments: tuple[Segment, ...]
    state: str
    language_probability: float | None = None
    warnings: tuple[str, ...] = ()
    audio_metrics: dict | None = None
    words: tuple[Word, ...] = ()


class Recognizer(Protocol):
    def prepare(self, checkpoint, emit): ...
    def transcribe(self, audio: Audio, checkpoint, *, word_timestamps=False) -> Transcription: ...
    def close(self): ...


def model_available(path):
    def present(name):
        file = path / name
        try:
            return file.is_file() and file.stat().st_size > 0
        except OSError:
            return False

    return all(present(name) for name in MODEL_FILES) and any(
        present(name) for name in ("vocabulary.txt", "vocabulary.json"))


def installation_verified(path, name):
    _, revision, files = CATALOG[name]
    try:
        return ((path / ".verified").read_text().strip() == revision
                and all((path / file).is_file() and (path / file).stat().st_size == size
                        for file, (size, _) in files.items()))
    except (OSError, UnicodeError):
        return False


def usable_model(path, name):
    return installation_verified(path, name) if (path / ".verified").exists() else model_available(path)


def samples_16k(audio):
    import numpy as np

    samples = np.frombuffer(audio.pcm, dtype=np.int16)
    if audio.rate != RATE:
        from av import AudioFrame, AudioResampler

        frame = AudioFrame.from_ndarray(samples.reshape(1, -1), format="s16", layout="mono")
        frame.sample_rate = audio.rate
        converter = AudioResampler(format="s16", layout="mono", rate=RATE)
        frames = converter.resample(frame) + converter.resample(None)
        samples = np.concatenate([part.to_ndarray()[0] for part in frames]) if frames else samples[:0]
    return samples.astype(np.float32) / 32768


def diagnose(samples, threshold_dbfs):
    import numpy as np

    if not samples.size:
        return {"peak_dbfs": None, "rms_dbfs": None, "clipped_fraction": 0.0, "above_threshold_s": 0.0}
    peak = float(np.max(np.abs(samples)))
    rms = float(np.sqrt(np.mean(samples ** 2)))
    threshold = 10 ** (threshold_dbfs / 20)
    frame = RATE // 50
    blocks = samples[:samples.size // frame * frame].reshape(-1, frame)
    return {"peak_dbfs": float(20 * np.log10(peak)) if peak else None,
            "rms_dbfs": float(20 * np.log10(rms)) if rms else None,
            "clipped_fraction": float(np.mean(np.abs(samples) >= 32767 / 32768)),
            "above_threshold_s": float(np.count_nonzero(np.mean(blocks ** 2, axis=1) >= threshold ** 2) / 50)}


def suspicious(segments, metrics, duration, threshold_dbfs):
    warnings = []
    weak = any(s.no_speech_prob > 0.6 and s.avg_logprob < -0.8 for s in segments)
    compressed = any(s.compression_ratio > 2.4 and s.avg_logprob < -0.8 for s in segments)
    overrun = any(s.end_s > duration + max(0.5, 0.1 * duration) for s in segments)
    steady_low = (metrics["rms_dbfs"] <= threshold_dbfs + 3
                  and metrics["peak_dbfs"] - metrics["rms_dbfs"] < 7
                  and metrics["above_threshold_s"] >= 0.9 * duration
                  and any(s.avg_logprob < -0.8 for s in segments))
    repeats = Counter(s.text.casefold() for s in segments if s.text)
    if weak or steady_low or metrics["above_threshold_s"] < min(0.06, duration / 2):
        warnings.append("Pouca evidência acústica de fala.")
    if overrun:
        warnings.append("Segmento ultrapassa a duração do áudio.")
    if compressed or max(repeats.values(), default=0) >= 3:
        warnings.append("Padrão de repetição ou decodificação atípico.")
    if metrics["clipped_fraction"] >= 0.01:
        warnings.append("Áudio com sinais de saturação.")
    return tuple(warnings)


class FasterWhisper:
    def __init__(self, config, path):
        self.config, self.path = config, path
        self.model = None
        self.weights = None

    def prepare(self, checkpoint, emit):
        checkpoint()
        if not usable_model(self.path, self.config.model):
            self.close()
            raise AssistenteError(f"Modelo STT local incompleto ({self.config.model}). Confira os pesos na central de voz.")
        stat = self.path.stat()
        weights = (stat.st_dev, stat.st_ino)
        if self.weights != weights:
            self.close()
        if self.model is None:
            for component in STT_MODULES:
                try:
                    backend = import_module(component)
                except Exception as exc:
                    raise failure(component, exc, "Verifique este componente das dependências padrão no Python do Harness.") from exc
            start = monotonic()
            emit("voice_model_loading", "loading_model")
            try:
                model = backend.WhisperModel(str(self.path), device=self.config.execution, compute_type=self.config.compute_type,
                                     cpu_threads=self.config.threads, local_files_only=True)
            except (AttributeError, ValueError, RuntimeError, OSError) as exc:
                raise failure("CTranslate2", exc, "Confira os pesos locais, dispositivo e compute type.") from exc
            if not model.model.is_multilingual:
                raise AssistenteError("A voz exige um modelo Whisper multilíngue.")
            self.model, self.weights = model, weights
            checkpoint()
            emit("voice_model_ready", "model_ready", load_s=monotonic() - start)
        else:
            emit("voice_model_ready", "model_ready", load_s=0.0)

    def transcribe(self, audio, checkpoint, *, word_timestamps=False):
        checkpoint()
        start, cpu = monotonic(), process_time()
        try:
            samples = samples_16k(audio)
            metrics = diagnose(samples, self.config.threshold_dbfs)
            if not samples.size or metrics["peak_dbfs"] is None:
                return Transcription("", "", audio.seconds, monotonic() - start, process_time() - cpu,
                                     "faster_whisper", self.config.model, (), "empty", audio_metrics=metrics)
            language = self.config.language
            hotwords = ", ".join(self.config.hotwords)
            prompt = self.config.initial_prompt.strip()
            tokens = sum(len(self.model.hf_tokenizer.encode(" " + value, add_special_tokens=False).ids)
                         for value in (hotwords, prompt) if value)
            if tokens >= self.model.max_length // 2:
                raise AssistenteError("Reduza hotwords e initial_prompt. O vocabulário excede a janela de contexto do STT.")
            stream, info = self.model.transcribe(
                samples, task="transcribe", language=language if language in {"pt", "en"} else None,
                multilingual=language == "multilingual", beam_size=self.config.beam_size,
                hotwords=hotwords or None, initial_prompt=prompt or None,
                vad_filter=self.config.stt_vad == "silero", condition_on_previous_text=False,
                **({"word_timestamps": True} if word_timestamps else {}))
            segments, words = [], []
            try:
                for item in stream:
                    checkpoint()
                    segments.append(Segment(item.start, item.end, item.text.strip(), item.no_speech_prob,
                                            item.avg_logprob, item.compression_ratio))
                    if word_timestamps:
                        words.extend(Word(word.start, word.end, word.word) for word in item.words or ())
            finally:
                stream.close()
            checkpoint()
        except (ValueError, RuntimeError, ImportError, OSError) as exc:
            raise failure("Transcrição local", exc, "Confira o backend e o formato do áudio.") from exc
        text = " ".join(segment.text for segment in segments if segment.text)
        warnings = suspicious(segments, metrics, audio.seconds, self.config.threshold_dbfs) if text else ()
        state = "suspect" if warnings else "completed" if text else "empty"
        return Transcription(text, info.language, audio.seconds, monotonic() - start, process_time() - cpu, "faster_whisper",
                             self.config.model, tuple(segments), state, info.language_probability, warnings, metrics, tuple(words))

    def close(self):
        self.model = self.weights = None
