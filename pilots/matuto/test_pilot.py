"""Testes locais do piloto com Qt offscreen e streams simulados."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from collect import Collector
from corpus import RATE, collected, plan, read_wav
from pipeline import metrics, triggers


class Stream:
    def __init__(self, **options):
        self.callback = options["callback"]
        self.active = False

    def start(self):
        self.active = True

    def close(self):
        self.active = False


class Audio:
    RawInputStream = RawOutputStream = Stream

    class CallbackStop(Exception):
        pass


class CollectorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_review_save_resume_negative_and_close(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            window = Collector(root, Audio)
            window.show()
            self.app.processEvents()
            self.assertTrue(window.isVisible())
            window.start()
            recording = window.recording
            audio = b"\x01\x00" * (3 * RATE)
            recording.callback(audio, 3 * RATE, None, None)
            window.tick()
            self.assertFalse(recording.active)
            self.assertEqual(collected(root), [])
            window.listen()
            output = window.playback
            data = bytearray(len(audio))
            with self.assertRaises(Audio.CallbackStop):
                output.callback(data, 3 * RATE, None, None)
            self.assertEqual(data, audio)
            output.active = False
            window.tick()
            window.clear()
            window.start()
            window.recording.callback(audio, 3 * RATE, None, None)
            window.finish()
            window.commit()
            item, = collected(root)
            self.assertEqual(item["split"], "train")
            self.assertEqual(read_wav(root / item["audio"]), audio)
            window.close()

            resumed = Collector(root, Audio)
            self.assertEqual(resumed.progress.value(), 1)
            self.assertEqual(resumed.item["id"], "s1-p02")
            resumed.session.setCurrentIndex(1)
            resumed.mode.setCurrentIndex(2)
            resumed.start()
            resumed.recording.callback(audio, 3 * RATE, None, None)
            resumed.finish()
            resumed.commit()
            self.assertEqual({row["split"] for row in collected(root)}, {"train", "test"})
            self.assertEqual({row["label"] for row in collected(root)}, {0, 1})
            resumed.start()
            recording = resumed.recording
            resumed.close()
            self.assertFalse(recording.active)

    def test_short_and_interrupted_capture_are_discarded(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            window = Collector(root, Audio)
            window.start()
            window.recording.callback(bytes(RATE), RATE // 2, None, None)
            window.finish()
            self.assertIsNone(window.pcm)
            window.start()
            window.recording.active = False
            window.tick()
            self.assertIsNone(window.pcm)
            self.assertEqual(collected(root), [])
            window.close()

    def test_planned_variants(self):
        for session in (1, 2):
            items = list(plan(session))
            self.assertEqual(len(items), 40)
            self.assertEqual({key: sum(item["variant"] == key for item in items)
                              for key in ("o", "u", "natural", "comando")},
                             {"o": 10, "u": 10, "natural": 10, "comando": 10})


class MetricsTest(unittest.TestCase):
    def test_consecutive_confirms_once_and_restarts_after_low_score(self):
        scores = [(.08, .9), (.16, .1), (.24, .9), (.32, .9), (.40, .9), (.48, .1), (1.36, .9), (1.44, .9)]
        self.assertEqual(list(triggers(scores, .5, 1, 2)), [.32, 1.44])
        self.assertEqual(list(triggers(scores, .5, 1, 3)), [.40])

    def test_threshold_cooldown_and_metrics(self):
        scores = [(0.08, .9), (.16, .9), (.24, .1), (.32, .9), (.40, .1), (1.12, .9)]
        self.assertEqual(list(triggers(scores, .5, 1)), [.08, 1.12])
        rows = [({"label": 1, "variant": "o"}, 1.0, scores, 2), ({"label": 0}, None, scores, 3600)]
        result = metrics(rows, .5, 1)
        self.assertEqual(result["recall"], 1)
        self.assertEqual(result["false_per_hour"], 2)
        self.assertAlmostEqual(result["latency_p95_ms"], 120)


if __name__ == "__main__":
    unittest.main()
