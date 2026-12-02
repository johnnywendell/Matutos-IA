import unittest
from array import array
from contextlib import contextmanager
from dataclasses import asdict, replace
from types import SimpleNamespace
from unittest.mock import Mock

from core.interaction import InteractionRequest
from voice.audio import FRAME_MS, RATE, Audio
from voice.interaction import listen
from voice.settings import VoiceSettings, WakeSettings
from voice.stt import Word
from voice.wake import wait_for_wake, wake_command


def frame(amplitude):
    return array("h", [amplitude] * (RATE * FRAME_MS // 1000)).tobytes()


class WakeTest(unittest.TestCase):
    def test_settings_defaults_roundtrip_and_validation(self):
        config = VoiceSettings.validate({})
        self.assertFalse(config.wake.enabled)
        self.assertEqual((config.wake.threshold, config.wake.consecutive), (0.975, 3))
        self.assertEqual(VoiceSettings.validate({**asdict(config), "hotwords": []}), config)
        for wake in ([], {"model": "../weights"}, {"threshold": float("nan")}, {"consecutive": True},
                     {"auto_submit": "true"}, {"unknown": 0}):
            with self.subTest(wake=wake), self.assertRaises(ValueError):
                VoiceSettings.validate({"wake": wake})

    def record(self, frames, scores, config=None):
        detector = Mock()
        detector.score.side_effect = scores
        events = []
        opened = []

        @contextmanager
        def microphone(config, checkpoint, *, require_16k):
            self.assertTrue(require_16k)
            opened.append("opened")
            try:
                yield iter(frames), RATE, "fixture"
            finally:
                opened.append("closed")

        audio = wait_for_wake(detector, config or VoiceSettings(), lambda: None,
                              lambda: events.append("waiting"), lambda: events.append("activation") or True,
                              lambda kind, state, **kwargs: events.append(state), open_input=microphone)
        self.assertEqual(opened, ["opened", "closed"])
        detector.reset.assert_called_once()
        return audio, detector, events

    def test_immediate_command_keeps_first_samples_and_suspends_inference(self):
        silence, wake, first, rest = map(frame, (0, 1400, 2500, 1500))
        frames = [silence] * 4 + [wake] * 10 + [first] * 2 + [rest] * 12 + [silence] * 50
        audio, detector, events = self.record(frames, [0.3, 0.975, 0.98, 0.99])
        self.assertEqual(detector.score.call_count, 4)
        self.assertTrue(all(len(call.args[0]) == 2560 for call in detector.score.call_args_list))
        self.assertIn(wake + first * 2 + rest, audio.pcm)
        self.assertEqual(events, ["waiting", "activation", "listening", "speech_detected",
                                  "ending_capture", "capture_ended"])

    def test_activation_context_survives_pause_before_command(self):
        silence, wake, command = map(frame, (0, 1400, 2500))
        frames = [wake] * 14 + [silence] * 92 + [command] * 8 + [silence] * 50
        audio, _, _ = self.record(frames, [0.2, 0.98, 0.98, 0.98])
        self.assertTrue(audio.pcm.startswith(wake))
        self.assertIn(command * 8, audio.pcm)

    def test_short_command_entirely_before_activation_not_lost(self):
        silence, wake, command = map(frame, (0, 1400, 2500))
        frames = [wake] * 12 + [command] * 2 + [silence] * 70
        config = replace(VoiceSettings(), wake=WakeSettings(start_timeout_s=1))
        audio, _, _ = self.record(frames, [0.2, 0.98, 0.98, 0.98], config)
        self.assertIn(wake + command * 2, audio.pcm)

    def test_nonconsecutive_scores_and_wake_with_no_energy_for_command(self):
        silence = frame(0)
        frames = [silence] * 85
        config = replace(VoiceSettings(), wake=WakeSettings(start_timeout_s=1))
        audio, detector, events = self.record(frames, [0.98, 0.1, 0.98, 0.98, 0.975], config)
        self.assertEqual(detector.score.call_count, 5)
        self.assertEqual(audio.pcm, b"")
        self.assertNotIn("speech_detected", events)

    def test_only_initial_wake_is_removed_and_invalid_text_is_discarded(self):
        for text, state, expected in (
            ("  MATUTO, Abra Matuto e copie a palavra Matuto.", "completed", "Abra Matuto e copie a palavra Matuto."),
            ("Matuto matuto", "completed", "matuto"),
            ("Matuto.", "completed", ""), ("", "empty", ""), ("Matuto, …", "completed", ""),
            ("Matuto abra", "suspect", ""), ("Matutoide abra", "completed", ""),
            ("Abra o Matuto", "completed", ""),
            ("Matuto, -1 mais 2", "completed", "-1 mais 2"),
        ):
            with self.subTest(text=text, state=state):
                audio = Audio(frame(1200) * 50, RATE)
                words = (Word(0, .2, " Matuto,"), Word(.2, .8, " comando"))
                result = SimpleNamespace(text=text, state=state, words=words)
                self.assertEqual(wake_command(result, audio, VoiceSettings()), expected)

    def test_transcribed_suffix_without_corresponding_speech_is_discarded(self):
        audio = Audio(frame(1200) * 10 + frame(0) * 40, RATE)
        result = SimpleNamespace(text="Matuto, comando inventado.", state="completed",
                                 words=(Word(0, .2, " Matuto,"), Word(.35, .8, " comando inventado.")))
        self.assertEqual(wake_command(result, audio, VoiceSettings()), "")

    def test_no_audio_bypasses_transcription(self):
        recognizer = Mock()
        request = InteractionRequest("", source="wake")
        self.assertEqual(listen(recognizer, VoiceSettings(), request, wake_audio=Audio(b"", RATE)), (None, None))
        recognizer.transcribe.assert_not_called()
