"""Inferência local e passagem contínua do microfone para a captura."""
from array import array
from collections import deque
from dataclasses import replace
from math import isfinite, pi, sin
from re import IGNORECASE, compile
from time import monotonic

from core.exceptions import AssistenteError

from .audio import FRAME_MS, RATE, Audio, microphone, portaudio, speech_window
from .errors import failure
from .wake_features import WakeFeatures

BLOCK_MS = 80
HISTORY_MS = 1600
FILES = ("matuto.onnx", "melspectrogram.onnx", "embedding_model.onnx")
LEADING_WAKE = compile(r"""^[\s"'“‘«¿¡]*matuto(?=$|[\s"'”’»,.:;!?…—–])["'”’»]?[,.:;!?…—–]*\s*""", IGNORECASE)


def wake_command(result, audio, config):
    if result.state != "completed":
        return ""
    match = LEADING_WAKE.match(result.text)
    if not match:
        return ""
    text = result.text[match.end():].strip()
    words = [word for word in result.words if any(char.isalnum() for char in word.text)]
    if not any(char.isalnum() for char in text) or len(words) < 2 or not LEADING_WAKE.fullmatch(words[0].text):
        return ""

    # Exija energia de fala no intervalo que o STT atribuiu ao comando.
    start, end = words[0].end_s, words[-1].end_s
    if not (isfinite(start) and isfinite(end) and 0 <= start < end and start < audio.seconds):
        return ""
    frame_bytes = 2 * (audio.rate * FRAME_MS // 1000)
    first = int(start * audio.rate) * 2
    last = min(int(end * audio.rate) * 2, len(audio.pcm))
    blocks = (audio.pcm[i:i + frame_bytes] for i in range(first, last - frame_bytes + 1, frame_bytes))
    voiced = speech_window(blocks, audio.rate, config, lambda *args, **kwargs: None)
    return text if voiced.pcm else ""


def model_available(folder):
    try:
        return all((folder / name).is_file() and (folder / name).stat().st_size > 0 for name in FILES)
    except OSError:
        return False


class Matuto:
    def __init__(self, folder):
        if not model_available(folder):
            raise AssistenteError(f"Modelo de ativação local incompleto em {folder}.")
        try:
            import numpy as np
            import onnxruntime as ort

            options = ort.SessionOptions()
            options.intra_op_num_threads = options.inter_op_num_threads = 1
            sessions = [ort.InferenceSession(str(folder / name), options, providers=["CPUExecutionProvider"])
                        for name in FILES]
            self.session, mel, embedding = sessions
            frames = self.session.get_inputs()[0].shape[1]
            self.features = WakeFeatures(np, mel, embedding, frames)
            self.np = np
        except Exception as exc:
            raise failure("Matuto", exc, "Confira os três arquivos ONNX e o ambiente opcional de ativação.") from exc

    def reset(self):
        self.features.reset()

    def score(self, block):
        features = self.features.update(self.np.frombuffer(block, dtype=self.np.int16))
        return float(self.session.run(["score"], {"features": features})[0].item())

    def close(self):
        self.features = self.session = None


def wait_for_wake(detector, config, checkpoint, waiting, activate, emit, *, open_input=microphone):
    settings = config.wake
    size = BLOCK_MS // FRAME_MS
    # A combinação do contexto do extrator com a confirmação pode atrasar o disparo.
    history = deque(maxlen=HISTORY_MS // FRAME_MS)
    batch = []
    consecutive = 0
    checkpoint()
    detector.reset()
    with open_input(config, checkpoint, require_16k=True) as (blocks, rate, device):
        waiting()
        for block in blocks:
            history.append(block)
            batch.append(block)
            if len(batch) != size:
                continue
            score = detector.score(b"".join(batch))
            batch.clear()
            consecutive = consecutive + 1 if score >= settings.threshold else 0
            if consecutive < settings.consecutive:
                continue
            checkpoint()
            if not activate():
                return None
            started = monotonic()
            emit("voice_listening", "listening", device=device, rate=rate, open_s=0)
            capture_config = replace(config, start_timeout_s=settings.start_timeout_s,
                                     max_duration_s=settings.max_duration_s, end_silence_ms=settings.end_silence_ms,
                                     pre_roll_ms=max(240, config.pre_roll_ms))
            audio = capture_after_wake(blocks, history, rate, capture_config, emit)
            break
        else:
            return None
    emit("voice_capture_ended", "capture_ended", audio_s=audio.seconds, capture_s=monotonic() - started)
    return audio


def capture_after_wake(blocks, history, rate, config, emit):
    # A janela da ativação fica congelada mesmo se houver uma pausa longa antes do comando.
    prefix = b"".join(history)
    bridge = []
    bridge_frames = config.pre_roll_ms // FRAME_MS

    def live():
        for block in blocks:
            if len(bridge) < bridge_frames:
                bridge.append(block)
            yield block

    audio = speech_window(live(), rate, config, emit)
    if audio.pcm:
        return Audio(prefix + audio.pcm, rate)

    # Um comando curto pode ter começado e terminado antes de o detector confirmar.
    # O STT verifica o prefixo e exige texto além da palavra de ativação.
    tail = tuple(history)[-bridge_frames:] + tuple(bridge)
    candidate = speech_window(tail, rate, config, emit)
    return Audio(prefix + b"".join(bridge), rate) if candidate.pcm else audio


def play_cues(settings, checkpoint):
    """Sinais com saída exclusiva durante o intervalo em que a entrada está fechada."""
    frequencies = ([880] if settings.activation_sound else []) + ([520] if settings.capture_sound else [])
    if not frequencies:
        return
    checkpoint()
    sd = portaudio()
    try:
        with sd.RawOutputStream(samplerate=RATE, channels=1, dtype="int16") as output:
            for frequency in frequencies:
                checkpoint()
                count = RATE * 60 // 1000
                tone = array("h", (round(2600 * sin(2 * pi * frequency * i / RATE) * sin(pi * i / count) ** 2)
                                   for i in range(count)))
                output.write(tone.tobytes() + bytes(2 * RATE * 80 // 1000))
    except sd.PortAudioError as exc:
        raise failure("Sinal sonoro", exc, "Confira a saída local de áudio.") from exc
