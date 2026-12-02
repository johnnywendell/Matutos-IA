"""Segundo experimento local do piloto Matuto."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import time

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np

from pipeline import (BASE, RATE, Detector, digest, entries, feature_stream, metrics,
                      rss, samples, triggers, write_json)


def real_signal(signal, end, rng):
    if rng is None:
        return signal, end
    from scipy.signal import resample_poly

    rate = int(rng.integers(90, 111))
    audio = resample_poly(signal.astype(np.float32), 100, rate)
    audio = audio * rng.uniform(.65, 1.6) + rng.normal(0, rng.uniform(10, 65), len(audio))
    return np.clip(audio, -32768, 32767).astype("<i2"), end * 100 / rate if end else None


def operator_rows(root, split, marks):
    for folder, item in entries(root, split, "operator"):
        annotation = marks.get(item["id"], {})
        signal, _ = samples(folder, item)
        end = annotation.get("end")
        if item["label"] and end is None and split == "train":
            raise ValueError(f"Falta estimativa para {item['id']}")
        if annotation.get("tail"):
            yield {**item, "label": 1, "variant": "comando"}, signal, end
            yield {**item, "id": item["id"] + "-tail"}, signal[round(annotation["tail"] * RATE):], None
        else:
            yield item, signal, end


def train(root, config, marks):
    import onnx
    from onnx import TensorProto, helper as h, numpy_helper as nh
    from sklearn.neural_network import MLPClassifier
    from threadpoolctl import threadpool_limits

    dest = root / "models" / config["model_version"]
    if dest.exists():
        raise FileExistsError(dest)
    rng = np.random.default_rng(config["seed"])
    baseline = Detector(root, {"model_version": "0.2.0"})
    features, labels, harder = [], [], []
    prompts, sources = Counter(), Counter()

    def collect(item, signal, end, source):
        windows = [(stamp, feature.reshape(-1).copy()) for stamp, feature in
                   feature_stream(baseline.engine, signal, config["feature_frames"])]
        sources[source] += 1
        if item["label"]:
            weight = config["real_positive_weight"] if source == "operator" else 1
            for stamp, feature in windows:
                if end - .14 <= stamp <= end + .20:
                    features.extend([feature] * weight)
                    labels.extend([1] * weight)
            return
        eligible = [(stamp, feature) for stamp, feature in windows if stamp >= .32]
        for _, feature in eligible[::4]:
            features.append(feature)
            labels.append(0)
        ranked = sorted(((baseline.run(feature.reshape(1, baseline.frames, 96)), stamp, feature)
                         for stamp, feature in eligible), key=lambda row: -row[0])
        selected = []
        for score, stamp, feature in ranked:
            if score < .35 or len(selected) >= config["hard_windows_per_clip"]:
                break
            if any(abs(stamp - previous) < .15 for previous in selected):
                continue
            selected.append(stamp)
            harder.append(feature)
            prompts[item["prompt"] if source == "synthetic" else "operator_tail"] += 1

    for folder, item in entries(root, "train", "synthetic"):
        for replica in range(config["augmentations"] + 1):
            collect(item, *samples(folder, item, rng if replica else None), "synthetic")
    for item, signal, end in operator_rows(root, "train", marks):
        for replica in range(config["augmentations"] + 1):
            collect(item, *real_signal(signal, end, rng if replica else None), "operator")
    positive = [feature for feature, label in zip(features, labels) if label]
    features += harder * 3
    labels += [0] * (len(harder) * 3)
    deficit = labels.count(0) - len(positive)
    if deficit > 0:
        features.extend(positive[index] for index in rng.integers(len(positive), size=deficit))
        labels.extend([1] * deficit)
    with threadpool_limits(limits=1):
        model = MLPClassifier(hidden_layer_sizes=(48,), max_iter=70, random_state=config["seed"])
        model.fit(np.asarray(features), labels)
    frames = config["feature_frames"]
    nodes = [h.make_node("Flatten", ["features"], ["flat"], axis=1),
             h.make_node("Gemm", ["flat", "w0", "b0"], ["hidden"]),
             h.make_node("Relu", ["hidden"], ["relu"]),
             h.make_node("Gemm", ["relu", "w1", "b1"], ["logit"]),
             h.make_node("Sigmoid", ["logit"], ["score"])]
    weights = [nh.from_array(array.astype(np.float32), f"{name}{index}")
               for name, arrays in (("w", model.coefs_), ("b", model.intercepts_))
               for index, array in enumerate(arrays)]
    graph = h.make_graph(nodes, "matuto", [h.make_tensor_value_info("features", TensorProto.FLOAT, [1, frames, 96])],
                         [h.make_tensor_value_info("score", TensorProto.FLOAT, [1, 1])], weights)
    artifact = h.make_model(graph, opset_imports=[h.make_opsetid("", 13)], ir_version=8, producer_name="Matuto")
    h.set_model_props(artifact, {"model_version": config["model_version"], "runtime": "CPUExecutionProvider"})
    onnx.checker.check_model(artifact)
    dest.mkdir(parents=True)
    onnx.save(artifact, dest / "matuto.onnx")
    write_json(dest / "manifest.json", {
        "config": config, "classifier": "MLP 48 ReLU", "iterations": model.n_iter_,
        "train_windows": len(labels), "positive_windows": sum(labels), "training_replicas": dict(sources),
        "hard_windows_by_prompt": dict(prompts), "operator_annotations": marks,
        "sha256": {name: digest(path) for name, path in {
            "matuto.onnx": dest / "matuto.onnx",
            **{name: root / "assets" / name for name in ("melspectrogram.onnx", "embedding_model.onnx")}
        }.items()}
    })


def read_rows(root, cfg, split, source, stress, marks):
    before = rss()
    detector = Detector(root, cfg)
    cpu = time.process_time()
    if source == "operator":
        rows = operator_rows(root, split, marks)
    else:
        rng = np.random.default_rng(cfg["seed"] + 1) if stress else None
        rows = ((item, *samples(folder, item, rng)) for folder, item in entries(root, split, "synthetic"))
    scored = [(item, end, detector.scores(signal), len(signal) / RATE) for item, signal, end in rows]
    seconds = sum(row[3] for row in scored)
    return scored, {"total_audio_s": seconds, "clips": len(scored),
                    "cpu_percent_realtime": 100 * (time.process_time() - cpu) / seconds,
                    "rss_increment_mib": rss() - before, "provider": detector.session.get_providers()}


def calibrate(root, cfg):
    dest = root / "models" / cfg["model_version"]
    if (dest / "threshold.json").exists():
        raise FileExistsError("Parâmetros já congelados.")
    clean, _ = read_rows(root, cfg, "calibration", "synthetic", False, {})
    stressed, _ = read_rows(root, cfg, "calibration", "synthetic", True, {})
    candidates = []
    for consecutive in (1, 2, 3):
        for threshold in np.r_[np.arange(.10, 1, .025), .98, .99, .995, .999]:
            scores = [metrics(rows, float(threshold), cfg["cooldown_s"], consecutive) for rows in (clean, stressed)]
            candidates.append({"threshold": float(threshold), "consecutive": consecutive,
                               "recall_min": min(score["recall"] for score in scores),
                               "false_activations": sum(score["false_activations"] for score in scores),
                               "missed": sum(score["missed"] for score in scores),
                               "latency_p50_ms": [score["latency_p50_ms"] for score in scores],
                               "latency_p95_ms": [score["latency_p95_ms"] for score in scores]})
    eligible = [row for row in candidates if row["recall_min"] >= cfg["min_calibration_recall"]]
    if not eligible:
        raise RuntimeError("Nenhum candidato atingiu o recall mínimo na calibração.")
    chosen = min(eligible, key=lambda row: (row["false_activations"], row["missed"],
                                           row["consecutive"], row["threshold"]))
    write_json(dest / "calibration-v2.json", {"candidates": candidates, "chosen": chosen})
    write_json(dest / "threshold.json", {"threshold": chosen["threshold"], "consecutive": chosen["consecutive"],
                                       "model_sha256": digest(dest / "matuto.onnx"), "source": "synthetic calibration"})


def evaluate(root, cfg, source, stress, marks, split):
    from pipeline import frozen_threshold

    dest = root / "models" / cfg["model_version"]
    threshold = frozen_threshold(dest)
    consecutive = json.loads((dest / "threshold.json").read_text()).get("consecutive", 1)
    rows, stats = read_rows(root, cfg, split, source, stress, marks)
    result = metrics(rows, threshold, cfg["cooldown_s"], consecutive)
    result.update(stats, consecutive=consecutive, source=source, stress=stress, split=split)
    if source == "operator":
        result["events_by_clip"] = {
            item["id"]: list(triggers(scores, threshold, cfg["cooldown_s"], consecutive))
            for item, _, scores, _ in rows
        }
    suffix = "-stress" if stress else ""
    prefix = "comparison" if split == "test" else "development"
    write_json(dest / f"{prefix}-{source}{suffix}.json", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("train", "calibrate", "evaluate"))
    parser.add_argument("--work", type=Path, default=BASE / "work" / "phonetic")
    parser.add_argument("--marks", type=Path)
    parser.add_argument("--version", default="0.3.0")
    parser.add_argument("--source", choices=("synthetic", "operator"), default="synthetic")
    parser.add_argument("--stress", action="store_true")
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    if args.stress and args.source != "synthetic":
        parser.error("--stress requer áudio sintético.")
    if args.development and (args.source != "operator" or not args.marks):
        parser.error("--development requer --source operator e --marks.")
    cfg = json.loads((BASE / "pilot-v2.json").read_text())
    cfg["model_version"] = args.version
    if args.action == "train":
        if not args.marks:
            parser.error("Informe --marks com as marcações locais de treino.")
        train(args.work, cfg, json.loads(args.marks.read_text()))
    elif args.action == "calibrate":
        calibrate(args.work, cfg)
    else:
        marks = json.loads(args.marks.read_text()) if args.marks else {}
        evaluate(args.work, cfg, args.source, args.stress, marks, "train" if args.development else "test")


if __name__ == "__main__":
    main()
