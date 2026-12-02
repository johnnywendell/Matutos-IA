from argparse import Namespace
from array import array
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
import wave

from core.configuration import Configuration
from core.exceptions import AssistenteError
from core.inference import ChatResponse
from core.models import Models
from providers.registry import Providers
from core.installation import stage_config
from core.paths import RuntimePaths
from interfaces.voice_cli import VoiceCLI, review, status
from interfaces.entrypoint import parser_for
from main import build_cli
from voice.audio import Audio, RATE, capture, devices, read_wav, select_device
from voice.benchmark import record, score
from voice.interaction import listen, request_for
from voice.settings import VoiceSettings, save_model, select_model
from voice.stt import FasterWhisper, MODEL_FILES, Segment, Transcription, suspicious


def frame(amplitude, rate=RATE):
    return array("h", [amplitude] * (rate // 50)).tobytes()


class PortAudioFixture:
    class PortAudioError(Exception):
        pass

    def __init__(self, rate=RATE):
        self.default = SimpleNamespace(device=(0, -1))
        self.rate = rate
        self.query_hostapis = lambda: [{"name": "Fixture"}]
        self.query_devices = lambda: [{"name": "Mic", "hostapi": 0, "max_input_channels": 2,
                                       "default_samplerate": rate}]
        self.active = False
        self.blocks = iter(())
        self.fail = False
        self.fail_start = False
        self.closed = False
        self.burst = []

    def check_input_settings(self, *, samplerate, **kwargs):
        if samplerate != self.rate:
            raise self.PortAudioError()

    def RawInputStream(self, *, callback, samplerate, **kwargs):
        if self.fail:
            raise self.PortAudioError()
        self.callback = callback
        self.closed = False
        return self

    def start(self):
        if self.fail_start:
            raise self.PortAudioError()
        self.active = True
        for block in self.burst:
            self.callback(block, 0, None, None)

    def close(self):
        self.active = False
        self.closed = True


class CaptureTest(TestCase):
    config = VoiceSettings(start_timeout_s=1, max_duration_s=2, end_silence_ms=300, pre_roll_ms=100)

    def capture(self, sd, blocks, checkpoint=Mock()):
        events = []
        iterator = iter(blocks)

        def queue_get(queue, **kwargs):
            return next(iterator)

        with patch("voice.audio.Queue.get", queue_get):
            result = capture(self.config, checkpoint, lambda kind, state, **data: events.append(state), sd=sd)
        self.assertFalse(sd.active)
        return result, events

    def test_enumeration_selection_and_no_default(self):
        sd = PortAudioFixture()
        entries = devices(sd)
        self.assertEqual((entries[0].id, entries[0].name, entries[0].channels), (0, "Mic", 2))
        for value in ("default", 0, "Mic", "Fixture: Mic"):
            self.assertEqual(select_device(entries, value), entries[0])
        for value in ("removed", 4):
            with self.assertRaisesRegex(AssistenteError, "indisponível"):
                select_device(entries, value)
        sd.default.device = (-1, -1)
        with self.assertRaises(AssistenteError):
            select_device(devices(sd), "default")
        sd.query_devices = lambda: []
        self.assertEqual(devices(sd), ())

    def test_capture_natural_pause_prefix_tail_and_native_rate(self):
        rate = 48000
        sd = PortAudioFixture(rate)
        quiet, loud = frame(0, rate), frame(1200, rate)
        result, events = self.capture(sd, [quiet] * 8 + [loud] * 5 + [quiet] * 10 + [loud] * 8 + [quiet] * 15)
        self.assertEqual(result.rate, rate)
        self.assertEqual(result.pcm, b"".join([quiet] * 2 + [loud] * 5 + [quiet] * 10 + [loud] * 8 + [quiet] * 3))
        self.assertEqual(events, ["listening", "speech_detected", "ending_capture", "capture_ended"])

    def test_silence_duration_and_overflow(self):
        sd = PortAudioFixture()
        empty, events = self.capture(sd, [frame(0)] * 50)
        self.assertFalse(empty.pcm)
        self.assertNotIn("speech_detected", events)
        limited, _ = self.capture(sd, [frame(1300)] * 200)
        self.assertEqual(limited.seconds, 2)
        sd.burst = [frame(1300)] * 26
        with self.assertRaisesRegex(AssistenteError, "perdeu amostras"):
            capture(self.config, Mock(), Mock(), sd=sd)
        self.assertFalse(sd.active)

    def test_cancellation_and_open_failure_release_stream(self):
        sd = PortAudioFixture()
        with self.assertRaises(KeyboardInterrupt):
            self.capture(sd, [], Mock(side_effect=[None, None, KeyboardInterrupt()]))
        self.assertFalse(sd.active)
        self.assertTrue(sd.closed)
        sd.fail_start = True
        with self.assertRaisesRegex(AssistenteError, "Falha no microfone"):
            capture(self.config, Mock(), Mock(), sd=sd)
        self.assertTrue(sd.closed)
        self.assertFalse(sd.active)
        sd.fail = True
        with self.assertRaisesRegex(AssistenteError, "Falha no microfone"):
            capture(self.config, Mock(), Mock(), sd=sd)

    def test_regular_wav_and_limits(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "clip.wav"
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            stream.writeframes(frame(800) * 51)
        self.assertAlmostEqual(read_wav(path, 2).seconds, 1.02)
        with self.assertRaises(AssistenteError):
            read_wav(path, 1)
        path.write_bytes(b"unsupported")
        with self.assertRaises(AssistenteError):
            read_wav(path, 5)


def result(text):
    return Transcription(text, "pt", 0.02, 0.01, 0.01, "fixture", "small", (), "completed" if text else "empty")


class VoiceTest(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.paths = RuntimePaths.select("installed", Namespace(**{f"{key}_dir": str(root / key)
                                        for key in ("config", "state", "data", "cache")}))
        with stage_config(self.paths) as staged:
            staged.config.rename(self.paths.config)
        self.recognizer = Mock()
        self.recognizer.transcribe.return_value = result("Abra minha pasta Downloads.")
        self.record = Mock(return_value=Audio(frame(800), RATE))

    def test_invalid_optional_configuration_and_diagnostics(self):
        (self.paths.config / "voice.json").write_text('{"threads": true}')
        self.assertIsInstance(Configuration(self.paths), Configuration)
        with patch("interfaces.voice_cli.probe_devices", side_effect=AssistenteError("PortAudio ausente")):
            report = status(self.paths)
        self.assertFalse(report["portaudio"])
        self.assertEqual(report["configuracao"], "inválida")

    def test_local_model_required_and_missing_dependency(self):
        config = VoiceSettings()
        path = config.model_path(self.paths)
        engine = FasterWhisper(config, path)
        with self.assertRaisesRegex(AssistenteError, "local incompleto"):
            engine.prepare(Mock(), Mock())
        path.mkdir(parents=True)
        for name in (*MODEL_FILES, "vocabulary.txt"):
            (path / name).write_bytes(b"fixture")
        with patch.dict("sys.modules", {"faster_whisper": None}):
            with self.assertRaisesRegex(AssistenteError, "dependências padrão"):
                engine.prepare(Mock(), Mock())
        engine.close()

    def test_model_switch_is_lazy_and_preserves_preferences(self):
        settings = self.paths.config / "voice.json"
        settings.write_text('{"language": "multilingual", "hotwords": ["VRAM", "vram", "Python"], "threads": 6}')
        config = VoiceSettings.load(self.paths)
        self.assertEqual(config.hotwords, ("VRAM", "Python"))
        with self.assertRaisesRegex(AssistenteError, "incompleto"):
            select_model(config, self.paths, "medium")
        target = replace(config, model="medium").model_path(self.paths)
        target.mkdir(parents=True)
        for name in (*MODEL_FILES, "vocabulary.json"):
            (target / name).write_bytes(b"fixture")
        state = VoiceCLI(self.paths)
        state.recognizer = self.recognizer
        state.recognizer.config = config
        state.enabled = True
        with redirect_stdout(StringIO()):
            state.command("model medium", Mock())
        self.recognizer.close.assert_called_once()
        self.assertIsNone(state.recognizer)
        self.assertTrue(state.enabled)
        self.assertEqual(VoiceSettings.load(self.paths), config)
        backup = save_model(select_model(config, self.paths, "medium"), self.paths)
        self.assertTrue((backup / "voice.json").exists())
        self.assertEqual(VoiceSettings.load(self.paths), replace(config, model="medium"))

    def test_suspect_requires_review_even_if_regular_review_is_off(self):
        self.recognizer.transcribe.return_value = replace(result("trecho"), state="suspect", warnings=("sinal",))
        config = VoiceSettings(review_transcription=False)
        request = request_for(SimpleNamespace(sessions=None, identity="fixture"))
        self.assertEqual(listen(self.recognizer, config, request, record=self.record), (None, None))
        reviewer = Mock(return_value="")
        self.assertEqual(listen(self.recognizer, config, request, record=self.record, suspect_review=reviewer), (None, None))
        reviewer.assert_called_once()

    def test_benchmark_keeps_vram_and_codes_distinct(self):
        quality = score("Consulte VRAM com BETA-9531.", "Consulte RAM com BETA-9532!",
                        {"category": "mixed", "acronyms": ["VRAM"], "codes": ["BETA-9531"]})
        self.assertEqual(quality["word_errors"], 2)
        self.assertEqual(quality["acronyms"], {"VRAM": False})
        self.assertEqual(quality["codes"], {"BETA-9531": False})

    def test_combines_acoustic_and_decoder_evidence(self):
        noise = {"peak_dbfs": -34.0, "rms_dbfs": -38.8, "above_threshold_s": 4.0, "clipped_fraction": 0.0}
        weak = Segment(0, 2, "trecho", 0.01, -0.86, 1.0)
        past_clip = Segment(0, 29.9, "trecho", 0.78, -0.52, 1.0)
        self.assertTrue(suspicious((weak,), noise, 4, -40))
        self.assertTrue(suspicious((past_clip,), noise, 4, -40))
        self.assertTrue(suspicious((replace(past_clip, no_speech_prob=0.0),), noise, 4, -40))
        self.assertFalse(suspicious((replace(weak, avg_logprob=-0.2),), noise, 4, -40))

    def test_stt_model_options_do_not_select_a_conversation_model(self):
        parser = parser_for()
        audio = parser.parse_args(["voice", "transcribe", "test.wav", "--model", "medium"])
        bench = parser.parse_args(["voice", "benchmark", "manifest.json", "--model", "base", "--model", "small"])
        self.assertIsNone(audio.model)
        self.assertEqual(audio.stt_model, "medium")
        self.assertIsNone(bench.model)
        self.assertEqual(bench.stt_models, ["base", "small"])

    def test_backend_reuses_model_and_passes_decode_options(self):
        config = VoiceSettings(language="multilingual", hotwords=("VRAM",), initial_prompt="Consulte a GPU.",
                               stt_vad="silero", beam_size=3)
        path = config.model_path(self.paths)
        path.mkdir(parents=True)
        for name in (*MODEL_FILES, "vocabulary.txt"):
            (path / name).write_bytes(b"fixture")
        decoder = Mock(max_length=448)
        decoder.hf_tokenizer.encode.return_value.ids = [1]

        decoder.transcribe.return_value = ((item for item in ()), SimpleNamespace(language="pt", language_probability=0.8))
        factory = Mock(return_value=decoder)
        engine = FasterWhisper(config, path)
        metrics = {"peak_dbfs": -10.0}
        with patch.dict("sys.modules", {"faster_whisper": SimpleNamespace(WhisperModel=factory)}), \
                patch("voice.stt.samples_16k", return_value=SimpleNamespace(size=320)), \
                patch("voice.stt.diagnose", return_value=metrics):
            engine.prepare(Mock(), Mock())
            engine.prepare(Mock(), Mock())
            result = engine.transcribe(Audio(frame(800), RATE), Mock())
        factory.assert_called_once_with(str(path), device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
        self.assertEqual(result.state, "empty")
        self.assertEqual(decoder.transcribe.call_args.kwargs,
                         {"task": "transcribe", "language": None, "multilingual": True, "beam_size": 3,
                          "hotwords": "VRAM", "initial_prompt": "Consulte a GPU.", "vad_filter": True,
                          "condition_on_previous_text": False})
        engine.close()
        self.assertIsNone(engine.model)

    def test_explicit_corpus_storage_is_separate_and_exclusive(self):
        audio = Audio(frame(800), RATE)
        with patch("voice.benchmark.capture", return_value=audio) as microphone:
            saved = record(self.paths, VoiceSettings(), "vram", "Consulte VRAM.", "mixed", Mock())
            with self.assertRaisesRegex(AssistenteError, "Já existe"):
                record(self.paths, VoiceSettings(), "vram", "Outra frase.", "pt", Mock())
        microphone.assert_called_once()
        manifest = Path(saved["manifesto"])
        self.assertEqual(manifest.parent, self.paths.storage("voice/benchmark/vram"))
        self.assertIn("Consulte VRAM.", manifest.read_text())
        self.assertEqual(read_wav(manifest.parent / "audio.wav", 1), audio)

    def test_review_edit_rerecord_discard_and_cancellation(self):
        agent = SimpleNamespace(sessions=None, identity="fixture")
        request = request_for(agent)
        events = []
        with patch("builtins.input", side_effect=["r", "e", "  Texto corrigido. ", "s"]), redirect_stdout(StringIO()):
            submitted, _ = listen(self.recognizer, VoiceSettings(), request, events=events.append,
                                  review=review, record=self.record)
        self.assertEqual(submitted.text, "Texto corrigido.")
        self.assertEqual(self.record.call_count, 2)
        self.assertEqual(request.request_id, submitted.request_id)
        self.assertEqual(submitted.source, "voice")
        self.assertTrue(all("text" not in event.data for event in events))
        for answer in ("d", ""):
            with patch("builtins.input", return_value=answer), redirect_stdout(StringIO()):
                self.assertEqual(listen(self.recognizer, VoiceSettings(), request, review=review, record=self.record),
                                 (None, None))
        self.recognizer.transcribe.return_value = result("")
        self.assertEqual(listen(self.recognizer, VoiceSettings(), request, record=self.record), (None, None))
        self.recognizer.transcribe.return_value = result("trecho")
        with self.assertRaises(KeyboardInterrupt):
            listen(self.recognizer, VoiceSettings(), request, events=events.append, record=self.record,
                   review=Mock(side_effect=KeyboardInterrupt))
        self.assertTrue(request.cancellation.is_set())
        self.assertEqual(events[-1].kind, "voice_cancelled")

    def test_off_overrides_startup_preference_and_releases_model(self):
        (self.paths.config / "voice.json").write_text('{"enabled": true}')
        state = VoiceCLI(self.paths)
        state.recognizer = self.recognizer
        with redirect_stdout(StringIO()):
            state.command("off", Mock())
        self.recognizer.close.assert_called_once()
        with self.assertRaisesRegex(AssistenteError, "Ative"):
            state.command("listen", Mock())

    def test_same_session_runtime_and_text_permission_refusal(self):
        config = Configuration(self.paths)
        options = Namespace(temporary=False, read_memories=False, model=None, resume=None)
        # Provedor determinístico com ferramentas definidas pelo Harness de produção.
        config.providers = Providers({"default": "fixture", "providers": {
            "fixture": {"type": "ollama", "endpoint": "http://127.0.0.1:11434"}}})
        config.models = Models({"roles": {"default": "fixture/test"},
                                "profiles": {"fixture/test": {"capabilities": {"tools": True}}}}, config.providers)
        config.providers.observed["fixture/test"] = {}
        answer = ChatResponse({"role": "assistant", "content": "Fim"}, {})
        cli = build_cli(options, configuration=config)
        self.addCleanup(cli.web.browser.close)
        events = []
        first = cli.manager.active
        cli.confirmer = Mock(return_value=False)
        pending = ChatResponse({"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "salvar_memoria", "arguments": {"categoria": "preference", "chave": "editor", "conteudo": "Vim"}}}]}, {})
        with patch.object(config.providers, "chat", side_effect=[answer, pending, answer]) as chat, redirect_stdout(StringIO()):
            self.assertEqual(cli.response("O identificador é BETA-9531."), "Fim")
            request, observe = listen(self.recognizer, VoiceSettings(), request_for(cli.agent), events=events.append,
                                      review=lambda _: "Lembre que prefiro Vim como editor.", record=self.record)
            self.assertEqual(cli.response(request.text, request=request, observe=observe), "Execução recusada pela autorização.")
        self.assertEqual(cli.manager.active, first)
        self.assertEqual(request.session_id, first)
        cli.confirmer.assert_called_once()
        self.assertEqual(cli.memory.search("editor"), [])
        self.assertIn("BETA-9531", str(chat.call_args_list[1]))
        self.assertIn("awaiting_permission", [event.state for event in events])
        self.assertNotIn("tool_started", [event.kind for event in events])
        self.assertEqual([event.sequence for event in events], list(range(1, len(events) + 1)))
        self.assertTrue(all(event.request_id == request.request_id for event in events))

    def test_voice_commands_are_manual_and_reuse_recognizer(self):
        cli = Mock()
        cli.agent = SimpleNamespace(sessions=None, identity="fixture")
        cli.verbose = False
        cli.response.return_value = "Fim."
        self.recognizer.config = VoiceSettings()
        self.recognizer.path = self.recognizer.config.model_path(self.paths)
        voice = VoiceCLI(self.paths)
        with patch("interfaces.voice_cli.FasterWhisper", return_value=self.recognizer) as backend, \
                patch("interfaces.voice_cli.listen", side_effect=lambda *args, **kwargs:
                      listen(*args, **kwargs, record=self.record)), \
                patch("builtins.input", side_effect=["s", "d"]), redirect_stdout(StringIO()):
            voice.command("on", cli)
            backend.assert_not_called()
            self.record.assert_not_called()
            voice.command("listen", cli)
            voice.command("listen", cli)
            voice.command("off", cli)
        backend.assert_called_once()
        self.recognizer.close.assert_called_once()
        cli.response.assert_called_once()
        request = cli.response.call_args.kwargs["request"]
        self.assertEqual((request.text, request.source), ("Abra minha pasta Downloads.", "voice"))
