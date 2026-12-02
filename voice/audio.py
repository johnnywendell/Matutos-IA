"""Captura PortAudio limitada em memória e delimitação de fala."""
import json
import math
import os
import stat
import sys
import wave
from array import array
from collections import deque
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event
from time import monotonic

from core.exceptions import AssistenteError
from core.process import run_command

from .errors import failure

RATE = 16000
FRAME_MS = 20
MAX_WAV_BYTES = 25 * 1024 * 1024


@dataclass(frozen=True)
class Audio:
    pcm: bytes
    rate: int

    @property
    def seconds(self):
        return len(self.pcm) / (2 * self.rate)


@dataclass(frozen=True)
class InputDevice:
    id: int
    name: str
    backend: str
    channels: int
    rate: int
    default: bool


def portaudio():
    try:
        import sounddevice
    except Exception as exc:
        raise failure("SoundDevice/PortAudio", exc, "Confira o componente e a biblioteca nativa do ambiente virtual.") from exc
    return sounddevice


def devices(sd=None):
    sd = sd or portaudio()
    try:
        default = sd.default.device[0]
        hosts = sd.query_hostapis()
        return tuple(InputDevice(index, item["name"], hosts[item["hostapi"]]["name"],
                                 item["max_input_channels"], round(item["default_samplerate"]), index == default)
                     for index, item in enumerate(sd.query_devices()) if item["max_input_channels"] > 0)
    except sd.PortAudioError as exc:
        raise failure("PortAudio", exc, "Confira o acesso aos dispositivos de entrada.") from exc


def probe_devices():
    # Alguns backends nativos bloqueiam durante a inicialização sem uma sessão de áudio acessível.
    code = """import json
from dataclasses import asdict
from core.exceptions import AssistenteError
from voice.audio import devices
try:
    print(json.dumps({"inputs": [asdict(device) for device in devices()]}))
except AssistenteError as exc:
    print(json.dumps({"error": str(exc)}))
"""
    result = run_command([sys.executable, "-c", code], str(Path(__file__).resolve().parents[1]),
                         4, 65536, env=os.environ.copy())
    if result["timeout"]:
        raise AssistenteError("PortAudio excedeu o tempo limite de enumeração. Confira o acesso à sessão de áudio e aos dispositivos de entrada.")
    try:
        response = json.loads(result["stdout"])
        if result["ok"] and not result["truncated"]:
            if "error" in response:
                raise AssistenteError(response["error"])
            return tuple(InputDevice(**item) for item in response["inputs"])
    except (ValueError, KeyError, TypeError):
        pass
    raise AssistenteError("Falha ao consultar dispositivos PortAudio.")


def select_device(inputs, selector):
    matches = [item for item in inputs if (item.default if selector == "default" else
                                          selector in (item.id, item.name, f"{item.backend}: {item.name}"))]
    if len(matches) != 1:
        raise AssistenteError("Entrada de áudio indisponível ou ambígua. Consulte a lista de dispositivos.")
    return matches[0]


@contextmanager
def input_stream(sd, device, rate, callback):
    try:
        stream = sd.RawInputStream(device=device.id, channels=1, dtype="int16", samplerate=rate,
                                   blocksize=rate * FRAME_MS // 1000, callback=callback)
        with closing(stream):
            stream.start()
            yield stream
    except sd.PortAudioError as exc:
        raise failure("Falha no microfone PortAudio", exc, "Confira conexão, seleção e acesso.") from exc


@contextmanager
def microphone(config, checkpoint, *, sd=None, require_16k=False):
    checkpoint()
    if sd is None:
        select_device(probe_devices(), config.device)
        sd = portaudio()
    device = select_device(devices(sd), config.device)
    try:
        sd.check_input_settings(device=device.id, channels=1, dtype="int16", samplerate=RATE)
        rate = RATE
    except sd.PortAudioError as exc:
        if require_16k:
            raise failure("Microfone para Matuto", exc, "Selecione uma entrada com PCM mono a 16 kHz.") from exc
        rate = device.rate
        if not 8000 <= rate <= 192000:
            raise AssistenteError("Taxa de entrada fora dos limites suportados.")
    queue = Queue(maxsize=25)
    dropped = Event()

    def enqueue(data, frames, timing, status):
        if status or len(data) != 2 * (rate * FRAME_MS // 1000):
            dropped.set()
            return
        try:
            queue.put_nowait(bytes(data))
        except Full:
            dropped.set()

    checkpoint()
    with input_stream(sd, device, rate, enqueue) as stream:
        def blocks():
            last_block = monotonic()
            while True:
                checkpoint()
                if dropped.is_set():
                    raise AssistenteError("O fluxo de áudio perdeu amostras.")
                if not stream.active:
                    raise AssistenteError("Microfone desconectado ou fluxo interrompido.")
                try:
                    block = queue.get(timeout=0.05)
                except Empty:
                    if monotonic() - last_block > 1:
                        raise AssistenteError("O microfone deixou de fornecer amostras.")
                else:
                    checkpoint()
                    yield block
                    last_block = monotonic()

        yield blocks(), rate, device.name


def capture(config, checkpoint, emit, *, sd=None):
    start = monotonic()
    opened = None
    try:
        with microphone(config, checkpoint, sd=sd) as (blocks, rate, device):
            opened = monotonic()
            emit("voice_listening", "listening", device=device, rate=rate, open_s=opened - start)
            deadline = opened + config.start_timeout_s + config.max_duration_s + 1

            def bounded():
                for block in blocks:
                    if monotonic() >= deadline:
                        raise AssistenteError("Tempo limite do fluxo de áudio.")
                    yield block

            audio = speech_window(bounded(), rate, config, emit)
    except (KeyboardInterrupt, AssistenteError):
        if opened is not None:
            emit("voice_input_released", "input_released")
        raise
    emit("voice_capture_ended", "capture_ended", audio_s=audio.seconds, capture_s=monotonic() - opened)
    return audio


def speech_window(blocks, rate, config, emit):
    """Emissão após três quadros ativos e finalização por silêncio contínuo."""
    prefix = deque(maxlen=max(3, math.ceil(config.pre_roll_ms / FRAME_MS)))
    threshold = (32768 * 10 ** (config.threshold_dbfs / 20)) ** 2
    size = rate * FRAME_MS // 1000
    wait = config.start_timeout_s * 1000 // FRAME_MS
    limit = config.max_duration_s * 1000 // FRAME_MS
    end = math.ceil(config.end_silence_ms / FRAME_MS)
    recorded = []
    onset = silence = 0
    for index, block in enumerate(blocks, 1):
        samples = array("h", block)
        energy = sum(value * value for value in samples) / size
        active = energy >= threshold
        if not recorded:
            prefix.append(block)
            onset = onset + 1 if active else 0
            if onset >= 3:
                recorded.extend(prefix)
                emit("voice_speech_detected", "speech_detected")
            elif index >= wait:
                return Audio(b"", rate)
        else:
            recorded.append(block)
            silence = 0 if active else silence + 1
            if silence >= end:
                # Preserve a pequena cauda imediatamente após a fala.
                del recorded[-silence + 3:]
                emit("voice_end_silence", "ending_capture", end_silence_s=silence * FRAME_MS / 1000)
                break
        if len(recorded) >= limit:
            break
    return Audio(b"".join(recorded[:limit]), rate)


def read_wav(path, max_seconds):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_WAV_BYTES:
                raise AssistenteError("Informe um arquivo WAV regular de até 25 MiB.")
            return decode_wav(file, max_seconds)
    except (OSError, EOFError, wave.Error) as exc:
        raise AssistenteError("WAV inválido ou inacessível.") from exc


def decode_wav(file, max_seconds):
    with wave.open(file, "rb") as wav:
        rate, count = wav.getframerate(), wav.getnframes()
        if (wav.getnchannels() != 1 or wav.getsampwidth() != 2 or
                not 8000 <= rate <= 192000 or not 0 < count <= max_seconds * rate):
            raise AssistenteError(f"Informe WAV PCM mono de 16 bits, 8–192 kHz e até {max_seconds} s.")
        pcm = wav.readframes(count)
        if len(pcm) != 2 * count:
            raise AssistenteError("O WAV está incompleto.")
        if sys.byteorder != "little":
            samples = array("h", pcm)
            samples.byteswap()
            pcm = samples.tobytes()
        return Audio(pcm, rate)
