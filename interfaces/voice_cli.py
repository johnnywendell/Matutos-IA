"""Apresentação e revisão de voz no terminal, além dos diagnósticos locais."""
from dataclasses import asdict, replace
from importlib.util import find_spec
import json
import sys
from pathlib import Path
from subprocess import TimeoutExpired, run
from time import monotonic
from resource import RUSAGE_SELF, getrusage

from core.exceptions import AssistenteError
from core.interaction import InteractionRequest, TurnInteraction
from voice.audio import probe_devices, read_wav, select_device
from voice.interaction import listen, request_for, transcribe
from voice.settings import MODELS, VoiceSettings, save_model, select_model
from voice.stt import FasterWhisper, model_available
from voice.wake import model_available as wake_available

from .cli import safe_text
from .session_cli import display


def input_report(config):
    try:
        entries = probe_devices()
    except AssistenteError as exc:
        return {"portaudio": False, "entradas": [], "selecionado": None, "motivo": str(exc)}
    selected, error = None, None
    if config:
        try:
            selected = asdict(select_device(entries, config.device))
        except AssistenteError as exc:
            error = str(exc)
    return {"portaudio": True, "entradas": [asdict(item) for item in entries], "selecionado": selected, "motivo": error}


def onnx_status(installed):
    if not installed:
        return {"estado": "opcional ausente", "orientacao": "Instale o extra voice."}
    code = ("import json, onnxruntime as ort; "
            "print(json.dumps({'versao': ort.__version__, 'provedores': ort.get_available_providers()}))")
    try:
        result = run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                     capture_output=True, text=True, timeout=4, check=False)
        if result.returncode == 0:
            return {"estado": "carregável", **json.loads(result.stdout)}
    except (OSError, TimeoutExpired, ValueError):
        pass
    return {"estado": "indisponível", "orientacao": "Verifique o wheel CPU do ONNX Runtime e as bibliotecas nativas."}


def status(paths):
    modules = {name: find_spec(name) is not None for name in ("sounddevice", "faster_whisper", "ctranslate2", "av", "numpy", "onnxruntime")}
    onnx = onnx_status(modules["onnxruntime"])
    try:
        config = VoiceSettings.load(paths)
    except (AssistenteError, ValueError, OSError) as exc:
        return {"configuracao": "inválida", "erro": str(exc), "modulos": modules, "onnx": onnx, **input_report(None)}
    inputs = input_report(config)
    path = config.model_path(paths)
    available = model_available(path)
    stt = all(value for key, value in modules.items() if key != "sounddevice") and available and onnx["estado"] == "carregável"
    wake_path = paths.storage(config.wake.model)
    wake = {"interface": "GUI", "escuta_neste_terminal": False, "modelo_local": str(wake_path),
            "arquivos_presentes": wake_available(wake_path), "runtime_onnx_disponivel": "CPUExecutionProvider" in onnx.get("provedores", ()),
            "orientacao": "Use o extra voice e forneça o classificador e os extratores ONNX autorizados."}
    return {**inputs, "configuracao": "válida", "ativacao_por_voz": wake, "habilitada": config.enabled, "preferencias": asdict(config),
            "modulos": modules, "onnx": onnx, "backend": "faster_whisper", "modelo_local": str(path),
            "arquivos_do_modelo": "presentes" if available else "ausentes ou incompletos",
            "pre_requisitos_stt": stt, "pre_requisitos_microfone": bool(stt and inputs["selecionado"])}


def models(paths, config, *, current=None, loaded=None, name=None):
    if name is not None and name not in MODELS:
        raise AssistenteError(f"Modelo STT desconhecido: {name}.")
    entries = []
    for model in (name,) if name else MODELS:
        path = replace(config, model=model).model_path(paths)
        entries.append({"modelo": model, "origem": f"https://huggingface.co/{MODELS[model]}", "licenca": "MIT",
                        "caminho": str(path), "conhecido": True, "instalado": path.is_dir(),
                        "disponivel_localmente": model_available(path), "selecionado": model == (current or config.model),
                        "configurado": model == config.model, "carregado": model == loaded})
    return entries[0] if name else entries


def progress(event):
    labels = {"loading_model": "Carregando modelo STT local…",
              "opening_input": "Abrindo a entrada de áudio…", "listening": "Microfone ativo",
              "speech_detected": "Fala detectada.", "capture_ended": "Microfone liberado.",
              "transcribing": "Transcrevendo localmente…", "transcription_available": "Transcrição concluída.",
              "input_released": "Microfone liberado.",
              "idle": "Nenhuma fala ou transcrição disponível.", "cancelled": "Solicitação de voz descartada."}
    label = labels.get(event.state)
    if label:
        detail = f" · {safe_text(event.data['device'])}. Fale agora." if event.state == "listening" else ""
        print(f"[Voz] {label}{detail}", flush=True)


def review(result):
    for warning in result.warnings:
        print("[Voz]", warning)
    print("Transcrição ›", safe_text(result.text))
    while True:
        answer = input("Enviar? [s] Sim  [e] Editar  [d] Descartar  [r] Regravar › ").strip().casefold()
        if answer == "s":
            return result.text
        if answer == "e":
            edited = input("Texto corrigido (vazio descarta) › ").strip()
            if not edited:
                return ""
            print("Texto corrigido ›", safe_text(edited))
            return edited if input("Enviar texto corrigido? [s/N] ").strip().casefold() == "s" else ""
        if answer in {"", "d"}:
            return ""
        if answer == "r":
            return None


class VoiceCLI:
    def __init__(self, paths):
        self.paths = paths
        self.recognizer = None
        self.enabled = None
        self.selected = None

    def close(self):
        self.unload()
        self.enabled = False

    def unload(self):
        if self.recognizer:
            self.recognizer.close()
            self.recognizer = None

    def command(self, action, cli):
        if action in {"", "status"}:
            report = status(self.paths)
            display({**report, "ativacao_na_sessao": self.enabled,
                     "modelo_na_sessao": self.selected or report.get("preferencias", {}).get("model"),
                     "modelo_carregado": self.recognizer.config.model if self.recognizer and self.recognizer.model else None})
        elif action == "models":
            loaded = self.recognizer.config.model if self.recognizer and self.recognizer.model else None
            display(models(self.paths, VoiceSettings.load(self.paths), current=self.selected, loaded=loaded))
        elif action.startswith("model "):
            config = VoiceSettings.load(self.paths)
            name = action.removeprefix("model ").strip()
            selected = config.model if name == "default" else select_model(config, self.paths, name).model
            if self.recognizer and self.recognizer.config.model != selected:
                self.unload()
            self.selected = None if name == "default" else selected
            display({"modelo_na_sessao": selected})
        elif action == "devices":
            display(input_report(VoiceSettings.load(self.paths)))
        elif action == "on":
            VoiceSettings.load(self.paths)
            self.enabled = True
            print("Voz pronta para ativação manual. Use /voice listen.")
        elif action == "off":
            self.close()
            print("Modo de voz encerrado.")
        elif action == "listen":
            config = VoiceSettings.load(self.paths)
            if self.selected:
                config = replace(config, model=self.selected)
            active = config.enabled if self.enabled is None else self.enabled
            if not active:
                raise AssistenteError("Ative a voz com /voice on ou --voice.")
            if not self.recognizer or self.recognizer.config != config:
                self.unload()
                self.recognizer = FasterWhisper(config, config.model_path(self.paths))
            def observer(event):
                progress(event)
                if cli.verbose:
                    display({"evento": event.kind, "etapa": event.state,
                             "tempos": {key: value for key, value in event.data.items() if key.endswith("_s")},
                             **({"audio": event.data["audio_metrics"], "estado": event.data["result_state"]}
                                if event.kind == "voice_transcription_available" else {})})
            request, events = listen(self.recognizer, config, request_for(cli.agent), events=observer,
                                     review=review if config.review_transcription else None, suspect_review=review)
            if request:
                if not config.review_transcription:
                    print("Transcrição ›", safe_text(request.text))
                started = monotonic()
                print("Assistente ›", safe_text(cli.response(request.text, request=request, observe=events)))
                if cli.verbose:
                    print(f"[Voz] Turno do Harness em {monotonic() - started:.3f} s.")
        else:
            raise AssistenteError("Use /voice on|off|listen|status|devices|models|model NOME.")


def administrative(paths, options):
    action = options.action
    if action == "status":
        display(status(paths))
        return 0
    config = VoiceSettings.load(paths)
    if action == "devices":
        display(input_report(config))
        return 0
    if action == "models" or action == "model" and options.operation == "info":
        display(models(paths, config, name=getattr(options, "name", None)))
        return 0
    if action == "model":
        selected = select_model(config, paths, options.name)
        if selected != config:
            backup = save_model(selected, paths)
            display({"modelo": selected.model, "backup": str(backup)})
        else:
            display({"modelo": config.model})
        return 0
    if action == "benchmark":
        from voice.benchmark import benchmark

        display(list(benchmark(paths, config, options.manifest, options.stt_models, options.threads, options.variants)))
        return 0
    if action == "record":
        from voice.benchmark import record

        display(record(paths, config, options.name, options.reference, options.category, progress))
        return 0
    if options.stt_model:
        config = select_model(config, paths, options.stt_model)
    audio = read_wav(options.audio, config.max_duration_s)
    engine = FasterWhisper(config, config.model_path(paths))
    request = InteractionRequest("", source="voice")
    turn = TurnInteraction(request, None, None, None)
    timings = {}

    def timing(kind, state, **data):
        timings.update(data)

    try:
        started = monotonic()
        engine.prepare(turn.checkpoint, timing)
        result = transcribe(engine, audio, turn)
        display({**asdict(result), **timings, "total_stt_s": monotonic() - started,
                 "fator_tempo_real": result.processing_s / result.audio_s,
                 "pico_rss_kib": getrusage(RUSAGE_SELF).ru_maxrss})
    finally:
        engine.close()
    return 0
