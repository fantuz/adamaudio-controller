"""Deterministic alignment and digital level measurements. No audio devices."""

import math
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from adamcontroller.audio_analysis import analyze_wav, delay_targets, match_levels
from adamcontroller.calibration import Calibration


def recording(path, pairs, width=2, channels=2):
    def encode(n):
        if width == 1:
            return bytes((n + 128,))
        return n.to_bytes(width, "little", signed=True)

    with wave.open(str(path), "wb") as writer:
        writer.setparams((channels, width, 48000, 0, "NONE", ""))
        writer.writeframes(b"".join(encode(n) for pair in pairs for n in pair))


class CalibrationTests(unittest.TestCase):
    def test_alignment_attenuates_louder_delays_nearer(self):
        self.assertEqual(match_levels(80.2, 78.1), (-2, 0))
        self.assertEqual(match_levels(75.5, 76.9), (0, -1.5))
        self.assertEqual(match_levels(70.1, 70.0), (0, 0))
        self.assertEqual(delay_targets(1.0, 1.343), (1, 0))
        self.assertEqual(delay_targets(2.372, 1.0), (0, 4))
        self.assertEqual(delay_targets(1.0, 1.0), (0, 0))
        self.assertEqual(delay_targets(1, 4.43), (10, 0))
        for invalid in (4.45, 0, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                delay_targets(1, invalid)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "stereo.wav"

    def test_sample_peak_rms_and_silence_for_all_widths(self):
        for width in range(1, 5):
            with self.subTest(width=width):
                scale = 1 << (width * 8 - 1)
                recording(self.path, [(scale // 2, 0), (0, 0), (-scale // 2, 0), (0, 0)], width)
                report = analyze_wav(self.path)
                self.assertEqual(report.frames, 4)
                left, right = report.channels
                self.assertAlmostEqual(left.peak, 20 * math.log10(0.5))
                self.assertAlmostEqual(left.rms, 10 * math.log10(0.125))
                self.assertEqual(left.full_scale_samples, 0)
                self.assertIsNone(right.peak)
                self.assertIsNone(right.rms)
                recording(self.path, [(scale - 1, -scale), (-scale, 0)], width)
                left, right = analyze_wav(self.path).channels
                self.assertEqual(left.full_scale_samples, 2)
                self.assertEqual(right.full_scale_samples, 1)
                self.assertEqual(right.peak, 0)

    def test_partial_cancelled_and_damaged_recording(self):
        recording(self.path, [(1, 1)] * 8195)
        with patch("adamcontroller.audio_analysis.MAX_FRAMES", 8193):
            report = analyze_wav(self.path)
            self.assertEqual(report.frames, 8193)
            self.assertTrue(report.partial)
        cancel = Event()
        cancel.set()
        self.assertIsNone(analyze_wav(self.path, cancel))
        self.path.write_bytes(self.path.read_bytes()[:-10])
        with self.assertRaisesRegex(ValueError, "Truncated"):
            analyze_wav(self.path)
        recording(self.path, [], channels=2)
        with self.assertRaisesRegex(ValueError, "No audio"):
            analyze_wav(self.path)
        recording(self.path, [(1,)], channels=1)
        with self.assertRaisesRegex(ValueError, "stereo"):
            analyze_wav(self.path)

    def test_dialog_suggestions_and_background_analysis(self):
        app = QApplication.instance() or QApplication([])
        dialog = Calibration()
        self.addCleanup(dialog.close)
        dialog.levels[0].setValue(74.0)
        self.assertEqual(dialog.gains[0].text(), "—")
        dialog.levels[1].setValue(72.0)
        self.assertEqual(dialog.gains[0].text(), "-2.0 dB")
        dialog.levels[1].setValue(50.0)
        self.assertEqual(dialog.gains[0].text(), "—")
        self.assertIn("6 dB", dialog.guidance.text())
        dialog.distances[0].setValue(0.8)
        dialog.distances[1].setValue(1.14)
        self.assertEqual(dialog.delays[0].text(), "1.0 ms")

        def load():
            with patch(
                "adamcontroller.calibration.QFileDialog.getOpenFileName",
                return_value=(str(self.path), ""),
            ):
                dialog.choose()
            deadline = time.monotonic() + 4
            while dialog.job is not None and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)
            self.assertIsNone(dialog.job)
            self.assertTrue(dialog.open_file.isEnabled())

        recording(self.path, [(1100, -1000), (-1100, 1000)])
        load()
        self.assertIn("dBFS", dialog.peak[0].text())
        self.assertIn("-1.0 dB", dialog.result.text())
        recording(self.path, [(32767, 30000)])
        load()
        self.assertIn("clipping", dialog.result.text())
        self.path.write_bytes(b"")
        load()
        self.assertEqual(dialog.peak[0].text(), "—")
        self.assertIn("Could not", dialog.source.text())
