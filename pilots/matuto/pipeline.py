"""Geração, treino, exportação, avaliação e microfone do piloto Matuto."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import queue
import select
import sys
import time

import numpy as np

from corpus import NEGATIVES, RATE, collected, read_wav, save

BASE = Path(__file__).resolve().parent
CHUNK = 1280
PERIOD = CHUNK / RATE


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def generate(root, config):
    from piper import PiperVoice, SynthesisConfig
    from scipy.signal import resample_poly

    dest = root / "synthetic"
    if dest.exists():
        raise FileExistsError("Use um diretório de trabalho novo para regenerar o corpus.")
    voice = PiperVoice.load(root / "assets" / "faber.onnx", use_cuda=False)
    rng = np.random.default_rng(config["seed"])
    variants = {"o": "[[mˌatˈuto]]", "u": "[[mˌatˈutu]]", "intermediaria": "[[mˌatˈutʊ]]"}
    pronunciation = {name: voice.phonemize(text) for name, text in variants.items()}
    if len({repr(value) for value in pronunciation.values()}) != len(variants):
        raise ValueError("O sintetizador não distinguiu as três variantes.")
    dest.mkdir(parents=True)
    write_json(dest / "phonemes.json", pronunciation)
    phrases = (*NEGATIVES, "quero uma fruta madura", "vamos comprar tomate", "o mato está alto", "bom dia, tudo bem?",
               "a reunião acabou agora", "o rádio está ligado", "tem muita chuva hoje", "o gato pulou o muro")
    for label, count in ((1, config["positive_bases"]), (0, config["negative_bases"])):
        for index in range(count):
            fold = index % 10
            split = "train" if fold < 6 else "calibration" if fold < 8 else "test"
            variant = tuple(variants)[(index // 10) % len(variants)] if label else "semelhante"
            phrase = variants[variant] if label else phrases[(index // 10 + fold) % len(phrases)]
            settings = SynthesisConfig(length_scale=float(rng.uniform(.84, 1.18)),
                                       noise_scale=float(rng.uniform(.35, .72)), noise_w_scale=float(rng.uniform(.24, .49)))
            chunks = list(voice.synthesize(phrase, syn_config=settings))
            signal = np.concatenate([chunk.audio_float_array for chunk in chunks])
            signal = resample_poly(signal, 320, 441)
            voiced = np.flatnonzero(np.abs(signal) > 0.015)
            signal = signal[max(0, voiced[0] - 160):voiced[-1] + 161]
            item = {"id": f"synthetic-{label}-{index:05}", "label": label, "variant": variant, "prompt": phrase,
                    "split": split, "source": "faber", "word_end_s": len(signal) / RATE if label else None}
            save(dest, item, pcm(signal))
            if index % 100 == 0:
                print(f"Geração · classe {label} · {index}/{count}", flush=True)


def pcm(signal):
    return np.round(np.clip(signal, -1, 32767 / 32768) * 32768).astype("<i2").tobytes()


def augment(signal, rng):
    from scipy.signal import resample
    from scipy.ndimage import shift

    speed = rng.uniform(.85, 1.18)
    signal = resample(signal, max(CHUNK, round(len(signal) / speed)))
    # Translação moderada dos bins da STFT para variar a altura sem alterar novamente a duração.
    from scipy.signal import stft, istft
    _, _, spectrum = stft(signal, RATE, nperseg=512)
    spectrum = shift(spectrum, (float(rng.uniform(-1.5, 1.5)), 0), order=1, mode="constant")
    _, signal = istft(spectrum, RATE, nperseg=512)
    delay = int(rng.integers(160, 900))
    signal = signal + np.pad(signal[:-delay], (delay, 0)) * rng.uniform(0, .14)
    return signal * rng.uniform(.35, .92)


def samples(folder, item, rng=None):
    raw = read_wav(folder / item["audio"])
    if item.get("source") != "faber":
        return np.frombuffer(raw, dtype="<i2"), item.get("word_end_s")
    signal = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    if rng is not None:
        signal = augment(signal, rng)
    signal = np.pad(signal, (RATE, RATE))
    if rng is not None:
        signal += rng.standard_normal(len(signal)) * rng.uniform(0, .008)
    return np.frombuffer(pcm(signal), dtype="<i2"), (len(signal) - RATE) / RATE if item["label"] else None


def extractor(root):
    from openwakeword.utils import AudioFeatures

    assets = root / "assets"
    return AudioFeatures(str(assets / "melspectrogram.onnx"), str(assets / "embedding_model.onnx"),
                         inference_framework="onnx", device="cpu", ncpu=1)


def blocks(signal):
    for offset in range(0, len(signal), CHUNK):
        frame = signal[offset:offset + CHUNK]
        yield np.pad(frame, (0, CHUNK - len(frame))) if len(frame) < CHUNK else frame


def feature_stream(engine, signal, frames):
    engine.reset()
    for index, block in enumerate(blocks(signal), 1):
        engine(block)
        yield index * PERIOD, engine.get_features(frames)


def entries(root, split, source=None):
    for folder in (root / "synthetic", root / "operator"):
        for item in collected(folder):
            if item["split"] == split and (source is None or folder.name == source):
                yield folder, item


def train(root, config):
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    from sklearn.linear_model import LogisticRegression
    from threadpoolctl import threadpool_limits

    dest = root / "models" / config["model_version"]
    if dest.exists():
        raise FileExistsError("A versão de modelo já existe. Use outra versão no arquivo de configuração.")
    rng = np.random.default_rng(config["seed"])
    engine, frames = extractor(root), config["feature_frames"]
    features, labels = [], []
    for index, (folder, item) in enumerate(entries(root, "train")):
        if item["label"] and item.get("source") != "faber" and item.get("word_end_s") is None:
            continue
        for replica in range(config["augmentations"] + 1 if item.get("source") == "faber" else 1):
            signal, end = samples(folder, item, rng if replica else None)
            for step, (audio_time, feature) in enumerate(feature_stream(engine, signal, frames)):
                if item["label"]:
                    if not end - .08 <= audio_time <= end + .24:
                        continue
                elif step % 3 or audio_time < .4:
                    continue
                features.append(feature.flatten())
                labels.append(item["label"])
        if index % 100 == 0:
            print(f"Treino · {index} gravações processadas", flush=True)
    if len(set(labels)) != 2:
        raise ValueError("O conjunto de treino precisa de positivos com marcação e negativos.")
    with threadpool_limits(limits=1):
        model = LogisticRegression(class_weight="balanced", max_iter=300, random_state=config["seed"])
        model.fit(np.asarray(features), labels)
    graph = helper.make_graph(
        [helper.make_node("Flatten", ["features"], ["flat"], axis=1),
         helper.make_node("Gemm", ["flat", "weights", "bias"], ["logit"]),
         helper.make_node("Sigmoid", ["logit"], ["score"])], "matuto",
        [helper.make_tensor_value_info("features", TensorProto.FLOAT, [1, frames, 96])],
        [helper.make_tensor_value_info("score", TensorProto.FLOAT, [1, 1])],
        [numpy_helper.from_array(model.coef_.T.astype(np.float32), "weights"),
         numpy_helper.from_array(model.intercept_.astype(np.float32), "bias")])
    exported = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)], ir_version=8)
    onnx.checker.check_model(exported)
    dest.mkdir(parents=True)
    model_path = dest / "matuto.onnx"
    onnx.save(exported, model_path)
    paths = [model_path, *(root.joinpath("assets", name) for name in
                          ("melspectrogram.onnx", "embedding_model.onnx", "faber.onnx", "faber.onnx.json"))]
    write_json(dest / "manifest.json", {"config": config, "train_windows": len(labels), "positive_windows": sum(labels),
                                        "assets_sha256": {path.name: digest(path) for path in paths}})
    print(model_path)


class Detector:
    def __init__(self, root, config):
        import onnxruntime as ort

        model_path = root / "models" / config["model_version"] / "matuto.onnx"
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        self.engine = extractor(root)
        self.frames = self.session.get_inputs()[0].shape[1]

    def run(self, feature):
        return float(self.session.run(["score"], {"features": feature})[0].item())

    def scores(self, signal):
        return [(stamp, self.run(feature)) for stamp, feature in feature_stream(self.engine, signal, self.frames)]


class Activation:
    def __init__(self, threshold, cooldown, consecutive=1):
        self.threshold = threshold
        self.cooldown = cooldown
        self.consecutive = consecutive
        self.run = 0
        self.last = -float("inf")

    def update(self, stamp, score):
        self.run = self.run + 1 if score >= self.threshold else 0
        if self.run == self.consecutive and stamp - self.last >= self.cooldown:
            self.last = stamp
            return True
        return False


def triggers(scores, threshold, cooldown, consecutive=1):
    activation = Activation(threshold, cooldown, consecutive)
    for stamp, score in scores:
        if activation.update(stamp, score):
            yield stamp


def rss():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024
    return 0


def metrics(rows, threshold, cooldown, consecutive=1):
    variants = defaultdict(lambda: {"valid": 0, "recognized": 0})
    false, negative_s, latencies, positive_extra = 0, 0, [], 0
    false_by_prompt = defaultdict(int)
    for item, end, scores, duration in rows:
        fired = list(triggers(scores, threshold, cooldown, consecutive))
        if item["label"]:
            counts = variants[item["variant"]]
            counts["valid"] += 1
            if end is None:
                hit = fired[0] if fired else None
            else:
                hit = next((stamp for stamp in fired if end - .2 <= stamp <= end + 1), None)
            positive_extra += len(fired) - (hit is not None)
            if hit is not None:
                counts["recognized"] += 1
                if end is not None:
                    latencies.append((hit - end) * 1000)
        else:
            false += len(fired)
            if fired and item.get("source") == "faber":
                false_by_prompt[item["prompt"]] += len(fired)
            negative_s += duration
    total = sum(entry["valid"] for entry in variants.values())
    recognized = sum(entry["recognized"] for entry in variants.values())
    return {"threshold": threshold, "positives": total, "recognized": recognized, "missed": total - recognized,
            "recall": recognized / total if total else None, "variants": dict(variants),
            "negative_seconds": negative_s, "false_activations": false, "extra_events_in_positive_clips": positive_extra,
            "false_per_hour": false * 3600 / negative_s if negative_s else None,
            "synthetic_false_by_prompt": dict(false_by_prompt),
            "zero_events_upper_95_per_hour": -np.log(.05) * 3600 / negative_s if not false and negative_s else None,
            "latency_count": len(latencies),
            "latency_p50_ms": float(np.percentile(latencies, 50)) if latencies else None,
            "latency_p95_ms": float(np.percentile(latencies, 95)) if latencies else None}


def evaluate(root, config, calibrate, source, stress=False):
    folder = root / "models" / config["model_version"]
    frozen = folder / "threshold.json"
    if calibrate and frozen.exists():
        raise FileExistsError("O limiar já foi congelado nesta versão.")
    if calibrate and source != "synthetic":
        raise ValueError("A coleta do operador não tem partição de calibração.")
    before = rss()
    detector = Detector(root, config)
    split = "calibration" if calibrate else "test"
    rows = []
    rng = np.random.default_rng(config["seed"] + 1) if stress else None
    for directory, item in entries(root, split, source):
        signal, end = samples(directory, item, rng)
        if source == "operator" and item["label"] and end is None:
            raise ValueError(f"Marque o fim da ativação em {item['id']} antes de avaliar.")
        rows.append((item, end, detector.scores(signal), len(signal) / RATE))
    if not rows:
        raise ValueError(f"Nenhum WAV disponível em {split}/{source}.")
    if calibrate:
        candidates = [metrics(rows, threshold, config["cooldown_s"]) for threshold in np.linspace(.05, .99, 95)]
        result = min(candidates, key=lambda row: (row["false_activations"], row["missed"], row["threshold"]))
        write_json(frozen, {"threshold": float(result["threshold"]), "model_sha256": digest(folder / "matuto.onnx"),
                            "source": source, "selection": "menos falsos disparos, depois menos perdas, depois menor limiar"})
    else:
        result = metrics(rows, frozen_threshold(folder), config["cooldown_s"],
                         json.loads(frozen.read_text()).get("consecutive", 1))
    result.update(split=split, source=source, stress=stress, clips=len(rows), total_audio_s=sum(row[3] for row in rows),
                  rss_increment_mb=rss() - before, execution_provider=detector.session.get_providers())
    suffix = "-stress" if stress else ""
    write_json(folder / f"{split}-{source}{suffix}.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def frozen_threshold(folder):
    frozen = json.loads((folder / "threshold.json").read_text())
    if frozen["model_sha256"] != digest(folder / "matuto.onnx"):
        raise ValueError("O limiar foi calibrado para outro modelo.")
    return frozen["threshold"]


def live(root, config, threshold, device, seconds, silence):
    before = rss()
    detector = Detector(root, config)
    detector.engine.reset()
    started, cpu = time.monotonic(), time.process_time()
    events, count = 0, 0
    frozen = threshold is None
    folder = root / "models" / config["model_version"]
    threshold = frozen_threshold(folder) if frozen else threshold
    parameters = folder / "threshold.json"
    consecutive = json.loads(parameters.read_text()).get("consecutive", 1) if parameters.exists() else 1
    activation = Activation(threshold, config["cooldown_s"], consecutive)
    if not silence:
        import sounddevice as sd

        incoming = queue.Queue(maxsize=16)
        errors = queue.SimpleQueue()

        def callback(data, frames, timing, status):
            try:
                if status:
                    errors.put(str(status))
                incoming.put_nowait((bytes(data), time.monotonic(),
                                     max(0, timing.currentTime - timing.inputBufferAdcTime - PERIOD)))
            except queue.Full:
                errors.put("Entrada perdeu blocos.")

        stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=CHUNK,
                                   device=device, callback=callback)
        if frozen:
            print("Limiar congelado. Pressione Ctrl+C para sair.")
        else:
            print("Calibração interativa. Digite um limiar e pressione Enter. Ctrl+C encerra.")
    else:
        from contextlib import nullcontext
        stream = nullcontext()
    try:
        with stream:
            while not seconds or time.monotonic() - started < seconds:
                if silence:
                    time.sleep(max(0, started + (count + 1) * PERIOD - time.monotonic()))
                    data, received, delay = bytes(2 * CHUNK), time.monotonic(), 0
                else:
                    if not errors.empty():
                        raise RuntimeError(errors.get())
                    data, received, delay = incoming.get(timeout=2)
                    if not frozen and select.select([sys.stdin], [], [], 0)[0]:
                        line = sys.stdin.readline().strip()
                        try:
                            new_threshold = float(line)
                            if 0 < new_threshold <= 1:
                                threshold = activation.threshold = new_threshold
                                activation.run = 0
                        except ValueError:
                            pass
                detector.engine(np.frombuffer(data, dtype="<i2"))
                score = detector.run(detector.engine.get_features(detector.frames))
                count += 1
                elapsed = time.monotonic() - started
                triggered = activation.update(count * PERIOD, score)
                if triggered:
                    events += 1
                if not silence and (triggered or count % 4 == 0):
                    print(f"{elapsed:7.2f} s · escore {score:.3f} · limiar {threshold:.3f} · "
                          f"ativações {events} · CPU {(time.process_time()-cpu)/elapsed:.1%} · RAM {rss()-before:.1f} MiB · "
                          f"entrada+inferência {(time.monotonic()-received+delay)*1000:.1f} ms"
                          + (" · >>> MATUTO <<<" if triggered else ""), flush=True)
    except KeyboardInterrupt:
        pass
    elapsed = time.monotonic() - started
    summary = {"seconds": elapsed, "blocks": count, "events": events, "threshold": threshold,
               "model_version": config["model_version"], "consecutive": consecutive,
               "cpu_one_core_percent": 100 * (time.process_time() - cpu) / elapsed, "rss_increment_mb": rss() - before,
               "provider": detector.session.get_providers(), "input": "synthetic_silence" if silence else "microphone"}
    print(json.dumps(summary, indent=2))
    if silence:
        write_json(root / "models" / config["model_version"] / "standby.json", summary)


def annotate(root, identifier, end):
    if Path(identifier).name != identifier:
        raise ValueError("Informe apenas o ID da amostra.")
    path = root / "operator" / f"{identifier}.json"
    item = json.loads(path.read_text())
    if not item["label"] or not 0 < end < item["duration_s"]:
        raise ValueError("Marque o fim da ativação em uma amostra positiva, dentro do WAV.")
    temporary = path.with_suffix(".json.tmp")
    write_json(temporary, {**item, "word_end_s": end})
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=BASE / "work" / "phonetic")
    parser.add_argument("--model", help="Seleciona a versão do modelo.")
    parser.add_argument("--config", type=Path, default=BASE / "pilot.json")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("generate")
    sub.add_parser("train")
    sub.add_parser("calibrate")
    test = sub.add_parser("evaluate")
    test.add_argument("--source", choices=("synthetic", "operator"), default="synthetic")
    test.add_argument("--stress", action="store_true", help="Aplica variações ao conjunto sintético reservado.")
    mark = sub.add_parser("annotate")
    mark.add_argument("id")
    mark.add_argument("end_seconds", type=float)
    for kind in ("microphone", "standby"):
        command = sub.add_parser(kind)
        command.add_argument("--seconds", type=float, default=30 if kind == "standby" else 0)
        command.add_argument("--threshold", type=float)
        command.add_argument("--device", type=int)
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    if args.model:
        config["model_version"] = args.model
    if args.action == "generate":
        generate(args.work, config)
    elif args.action == "train":
        train(args.work, config)
    elif args.action in ("calibrate", "evaluate"):
        source, stress = getattr(args, "source", "synthetic"), getattr(args, "stress", False)
        if stress and source != "synthetic":
            parser.error("--stress é aplicável ao corpus sintético.")
        evaluate(args.work, config, args.action == "calibrate", source, stress)
    elif args.action == "annotate":
        annotate(args.work, args.id, args.end_seconds)
    else:
        if args.seconds < 0 or args.threshold is not None and not 0 < args.threshold <= 1:
            parser.error("Duração deve ser não negativa e o limiar deve estar em (0, 1].")
        live(args.work, config, args.threshold, args.device, args.seconds, args.action == "standby")


if __name__ == "__main__":
    main()
