"""Ensaios locais com pares de áudio e referência fornecidos pelo operador."""
import json
import re
import sys
import unicodedata
import wave
from array import array
from dataclasses import asdict, replace
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from tempfile import TemporaryDirectory
from time import monotonic, process_time

from core.config_io import read_object
from core.exceptions import AssistenteError
from core.installation import rename, write_file
from .audio import capture, read_wav
from .settings import MODELS, select_model
from .stt import FasterWhisper, model_available

CATEGORIES = ("pt", "en", "mixed", "silence")
FIELDS = ("technical", "acronyms", "names", "codes")


def normalize(text):
    return re.findall(r"[^\W_]+(?:[-'’][^\W_]+)*", unicodedata.normalize("NFC", text).casefold())


def edits(expected, observed):
    row = list(range(len(observed) + 1))
    for index, left in enumerate(expected, 1):
        current = [index]
        for column, right in enumerate(observed, 1):
            current.append(min(row[column] + 1, current[-1] + 1, row[column - 1] + (left != right)))
        row = current
    return row[-1]


def score(reference, text, sample):
    expected, observed = normalize(reference), normalize(text)
    chars, decoded = " ".join(expected), " ".join(observed)
    report = {"word_errors": edits(expected, observed), "words": len(expected),
              "char_errors": edits(chars, decoded), "chars": len(chars), "exact": expected == observed,
              "empty": not observed, "hallucination": sample["category"] == "silence" and bool(observed)}
    for field in FIELDS:
        report[field] = {}
        for term in sample.get(field, []):
            tokens = normalize(term)
            report[field][term] = bool(tokens) and any(
                observed[i:i + len(tokens)] == tokens for i in range(len(observed)))
    return report


def summarize(rows):
    result = {}
    for category in ("all", *CATEGORIES):
        items = [row["quality"] for row in rows if category in ("all", row["category"])]
        if not items:
            continue
        # Clipes sem fala têm denominador próprio e não integram WER/CER.
        speech = [item for item in items if item["words"]]
        words = sum(item["words"] for item in speech)
        chars = sum(item["chars"] for item in speech)
        totals = {field: [matched for item in items for matched in item[field].values()] for field in FIELDS}
        result[category] = {"samples": len(items), "wer": sum(x["word_errors"] for x in speech) / words if words else None,
                            "cer": sum(x["char_errors"] for x in speech) / chars if chars else None,
                            **{key: sum(x[key] for x in items) for key in ("exact", "empty", "hallucination")},
                            **{key: {"correct": sum(values), "total": len(values)} for key, values in totals.items()}}
    return result


def rss():
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except OSError:
        return None


def load_samples(manifest):
    samples = read_object(manifest).get("samples")
    if not isinstance(samples, list) or not samples:
        raise AssistenteError("O manifesto deve conter uma lista samples com arquivos WAV e referências.")
    for sample in samples:
        if (not isinstance(sample, dict) or not isinstance(sample.get("wav"), str)
                or not isinstance(sample.get("reference"), str) or sample.get("category") not in CATEGORIES
                or bool(normalize(sample["reference"])) == (sample["category"] == "silence")
                or any(not isinstance(sample.get(key, []), list) or any(not isinstance(term, str)
                       for term in sample.get(key, [])) for key in FIELDS)):
            raise AssistenteError("Amostra inválida no manifesto de voz.")
    return samples


def configurations(config, variants):
    yield "configured", config
    if variants:
        baseline = replace(config, language="pt", hotwords=(), initial_prompt="", stt_vad="off")
        if baseline != config:
            yield "baseline", baseline
        for language in ("en", "auto", "multilingual"):
            yield language, replace(baseline, language=language)
        if config.hotwords:
            yield "hotwords", replace(baseline, hotwords=config.hotwords)
        if config.initial_prompt:
            yield "initial_prompt", replace(baseline, initial_prompt=config.initial_prompt)
        if config.hotwords and config.initial_prompt:
            yield "combined", replace(baseline, hotwords=config.hotwords, initial_prompt=config.initial_prompt)
        yield "silero", replace(baseline, stt_vad="silero")


def benchmark(paths, config, manifest, names=None, threads=None, variants=False):
    samples = load_samples(manifest)
    if not names:
        names = [name for name in MODELS if model_available(replace(config, model=name).model_path(paths))]
    if not names:
        raise AssistenteError("Nenhum modelo STT local disponível.")
    for name in names:
        selected = select_model(config, paths, name)
        for count in threads or (config.threads,):
            selected = replace(selected, threads=count)
            engine = FasterWhisper(selected, selected.model_path(paths))
            before = rss()
            started, cpu = monotonic(), process_time()
            reports = []
            try:
                engine.prepare(lambda: None, lambda *args, **kwargs: None)
                load_time, load_cpu, loaded = monotonic() - started, process_time() - cpu, rss()
                for variant, settings in configurations(selected, variants):
                    engine.config = settings
                    rows = []
                    for sample in samples:
                        audio = read_wav(manifest.parent / sample["wav"], selected.max_duration_s)
                        result = engine.transcribe(audio, lambda: None)
                        rows.append({"wav": sample["wav"], "category": sample["category"], "reference": sample["reference"],
                                     **asdict(result), "rtf": result.processing_s / audio.seconds,
                                     "cpu_percent": 100 * result.cpu_s / max(result.processing_s, 1e-9),
                                     "quality": score(sample["reference"], result.text, sample)})
                    reports.append({"variant": variant, "language_mode": settings.language, "stt_vad": settings.stt_vad,
                                    "hotwords": bool(settings.hotwords), "initial_prompt": bool(settings.initial_prompt),
                                    "rows": rows, "quality": summarize(rows)})
                engine.config = selected
                warm = []
                for sample in samples:
                    audio = read_wav(manifest.parent / sample["wav"], selected.max_duration_s)
                    result = engine.transcribe(audio, lambda: None)
                    warm.append({"wav": sample["wav"], "processing_s": result.processing_s,
                                 "cpu_s": result.cpu_s, "rtf": result.processing_s / audio.seconds})
            finally:
                engine.close()
            yield {"model": name, "threads": count, "execution": selected.execution, "compute_type": selected.compute_type,
                   "load_s": load_time, "load_cpu_s": load_cpu, "rss_before_kib": before, "rss_loaded_kib": loaded,
                   "rss_after_close_kib": rss(), "process_peak_rss_kib": getrusage(RUSAGE_SELF).ru_maxrss,
                   "variants": reports, "warm": warm}


def record(paths, config, name, reference, category, observer):
    from core.interaction import InteractionRequest, TurnInteraction

    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name) or not normalize(reference) or category == "silence":
        raise AssistenteError("Use um nome simples e uma referência de fala. Importe clipes sem fala pelo manifesto.")
    folder = paths.storage("voice/benchmark")
    target = folder / name
    if target.exists():
        raise AssistenteError("Já existe uma amostra com esse nome.")
    turn = TurnInteraction(InteractionRequest("", source="voice"), None, observer, None)
    audio = capture(config, turn.checkpoint, turn.emit)
    turn.checkpoint()
    if not audio.pcm:
        raise AssistenteError("Nenhuma fala capturada para a amostra.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as temporary:
        stage = Path(temporary) / "sample"
        stage.mkdir(mode=0o700)
        pcm = audio.pcm
        if sys.byteorder != "little":
            buffer = array("h", pcm)
            buffer.byteswap()
            pcm = buffer.tobytes()
        with wave.open(str(stage / "audio.wav"), "wb") as wav:
            wav.setparams((1, 2, audio.rate, 0, "NONE", "not compressed"))
            wav.writeframes(pcm)
        entry = {"samples": [{"wav": "audio.wav", "reference": reference, "category": category}]}
        write_file(stage / "manifest.json", json.dumps(entry, ensure_ascii=False).encode())
        rename(stage, target)
    return {"manifesto": str(target / "manifest.json"), "duracao_s": audio.seconds}
