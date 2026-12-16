"""Numerical regression tests with generated samples only."""

import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from adamcontroller.meter import Meter, microphone_curve, weighting


class MeterTests(unittest.TestCase):
    def test_rms_leq_and_peak_are_chunk_independent(self):
        levels = np.r_[np.full(24_000, 0.1), np.full(24_000, -0.5)]
        meter = Meter(48_000)
        for chunk in np.array_split(levels, 31):
            meter.feed(chunk)
        self.assertEqual(meter.elapsed, 1)
        self.assertAlmostEqual(meter.peak, -6.0206, places=4)
        self.assertAlmostEqual(meter.rms, meter.peak)
        self.assertAlmostEqual(meter.leq, 10 * math.log10(0.13))
        self.assertEqual(meter.leq, meter.capture)
        with self.assertRaisesRegex(ValueError, "steady"):
            meter.reference_offset(94)
        meter.feed(levels[-4800:] * 0)
        self.assertIsNone(meter.capture)
        self.assertEqual(meter.rms, -math.inf)

    def test_input_guards_and_latched_clip_even_before_first_frame(self):
        meter = Meter(44_100, "A")
        for bad in ([np.nan], [-np.inf], [[0.1, 0.1]]):
            with self.assertRaises(ValueError):
                meter.feed(bad)
        self.assertTrue(meter.feed([-1]))
        self.assertTrue(meter.clipped)
        signal = np.sin(np.arange(44_100) * np.pi / 20) * 0.2
        meter.feed(signal[1:])
        self.assertIsNone(meter.capture)
        meter.feed(signal[:4410])
        self.assertIsNotNone(meter.capture)
        self.assertTrue(meter.clipped)
        with self.assertRaisesRegex(ValueError, "Select Z"):
            meter.reference_offset(94)

    def test_weighting_power_at_reference_and_low_frequencies(self):
        for kind, low in (("Z", 0), ("A", -19.14), ("C", -0.30)):
            gains = weighting([100, 1000], kind)
            self.assertAlmostEqual(gains[1], 1)
            self.assertAlmostEqual(10 * math.log10(gains[0]), low, delta=0.05)
            meter = Meter(48_000, kind)
            meter.feed(0.5 * np.sin(np.arange(48_000) * np.pi / 240))
            self.assertAlmostEqual(meter.leq, -9.0309 + low, delta=0.15)
            self.assertAlmostEqual(meter.peak, -6.0206, places=4)
        with self.assertRaises(ValueError):
            Meter(48_000, "B")

    def test_tone_in_fft_and_one_third_octave_band(self):
        for rate in (8_000, 44_100, 48_000, 96_000):
            with self.subTest(rate=rate):
                meter = Meter(rate)
                meter.feed(0.25 * np.sin(np.arange(rate) * 2 * np.pi * 1000 / rate))
                self.assertAlmostEqual(meter.rms, -15.0515, places=4)
                self.assertEqual(meter.frequencies[meter.spectrum.argmax()], 1000)
                self.assertEqual(meter.bands[meter.third_octaves.argmax()], 1000)
                self.assertAlmostEqual(meter.third_octaves.max(), 0.25**2 / 2)
                self.assertAlmostEqual(meter.reference_offset(94), 109.0515, places=4)

    def test_response_or_correction_sign_and_file_validation(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "mic.txt"
        path.write_text(
            '"Sens Factor = -0.5"\n# mic\nFrequency Hz, dB\n20\t3\n20000,3,90\n',
            encoding="utf-8-sig",
        )
        for response, db in ((True, -3), (False, 3)):
            curve = microphone_curve(path, response=response)
            self.assertFalse(curve[1].flags.writeable)
            meter = Meter(48_000, curve=curve)
            meter.feed(np.full(48_000, 0.1))
            self.assertAlmostEqual(meter.leq, -20 + db)
            self.assertAlmostEqual(meter.peak, -20)
        for invalid in (
            "",
            "10 1",
            "10 1\n10 2",
            "10 nan\n20 3",
            "20 0\n10 3",
            "10 2\n20 90",
            "0 1\n10 2",
            "10 2\njunk\n20 3",
            "0" * 1_048_577,
        ):
            path.write_text(invalid)
            with self.assertRaises(ValueError):
                microphone_curve(path)
