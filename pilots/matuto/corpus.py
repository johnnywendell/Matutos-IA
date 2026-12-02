"""Plano, formato e persistência local da coleta Matuto."""
import json
import os
import wave
from pathlib import Path
from datetime import datetime, timezone

RATE = 16000
COMMANDS = ("que horas são?", "qual é a data de hoje?", "conte até cinco", "repita a última resposta",
            "explique o que é um eclipse", "resuma em uma frase", "qual é a capital da Bahia?",
            "quanto é sete vezes oito?", "conte uma curiosidade", "diga bom dia")
NEGATIVES = ("matu", "matou", "mato", "mutum", "tatu", "matuta", "maluco", "matutoide")


def plan(session):
    variants = [("o", "Matuto")] * 10 + [("u", "Matutu")] * 10 + [("natural", "Matuto")] * 10
    variants += [("comando", f"Matuto, {command}") for command in COMMANDS]
    for index, (variant, prompt) in enumerate(variants, 1):
        yield {"id": f"s{session}-p{index:02d}", "session": session, "label": 1, "variant": variant,
               "prompt": prompt, "split": "train" if session == 1 else "test",
               "seconds": 6 if variant == "comando" else 3, "speaker": "operador"}


def write_wav(path, pcm):
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, RATE, 0, "NONE", ""))
        output.writeframes(pcm)


def read_wav(path):
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, RATE):
            raise ValueError(f"Formato WAV incompatível: {path}")
        return source.readframes(source.getnframes())


def save(root, item, pcm):
    if not pcm or len(pcm) % 2:
        raise ValueError("Amostra PCM vazia ou incompleta.")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    stem = item["id"]
    audio, metadata = root / f"{stem}.wav", root / f"{stem}.json"
    if metadata.exists():
        raise FileExistsError(f"Amostra já aceita: {stem}")
    temp_audio, temp_metadata = audio.with_suffix(".wav.tmp"), metadata.with_suffix(".json.tmp")
    record = {**item, "audio": audio.name, "duration_s": len(pcm) / (2 * RATE),
              "recorded_at": datetime.now(timezone.utc).isoformat()}
    try:
        write_wav(temp_audio, pcm)
        temp_metadata.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp_audio.chmod(0o600)
        temp_metadata.chmod(0o600)
        os.replace(temp_audio, audio)
        os.replace(temp_metadata, metadata)
    finally:
        temp_audio.unlink(missing_ok=True)
        temp_metadata.unlink(missing_ok=True)
    return record


def collected(root):
    return [item for path in sorted(root.glob("*.json"))
            if (item := json.loads(path.read_text(encoding="utf-8"))).get("audio")
            and (root / item["audio"]).is_file()]
