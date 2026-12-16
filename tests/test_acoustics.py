"""Offline room analysis using digital loopback and known synthetic acoustic paths."""

import unittest

import numpy as np

from adamcontroller.acoustics import analyze, average_response, simulate, stimulus

RATE = 48000


class AcousticsTests(unittest.TestCase):
    def test_routing_fades_and_level_cap(self):
        left, right, both = (stimulus(side=side) for side in ("Left", "Right", "Both"))
        self.assertEqual(left.shape, (211200, 2))
        self.assertEqual(left.dtype, np.float32)
        self.assertLessEqual(abs(both).max(), 10 ** (-36 / 20) + 1e-8)
        np.testing.assert_array_equal(both[:, 0], left[:, 0])
        np.testing.assert_array_equal(both[:, 1], right[:, 1])
        self.assertFalse(left[:, 1].any())
        self.assertTrue(right[: RATE // 2, 0].any())
        self.assertTrue(right[4 * RATE :, 0].any())
        self.assertFalse(right[RATE : 3 * RATE, 0].any())
        self.assertFalse(right[: RATE // 2, 1].any())
        self.assertFalse(right[4 * RATE :, 1].any())
        for at in (0.4, 0.78, 4.13):
            start = round(at * RATE)
            self.assertEqual(left[start, 0], 0)
            self.assertLess(abs(left[start + 1, 0]), 1e-5)
        for kwargs in (dict(side="Mono"), dict(rate=8000), dict(level_dbfs=0)):
            with self.assertRaises(ValueError):
                stimulus(**kwargs)

    def test_loopback_gain_phase_and_band_edges(self):
        for rate in (44100, RATE):
            result = analyze(0.5 * stimulus(rate)[:, 0], rate)
            self.assertEqual(result.delay_ms, 0)
            self.assertEqual(result.polarity, 1)
            self.assertEqual(result.noise_dbfs, -180)
            self.assertAlmostEqual(result.peak_dbfs, -42.02, places=2)
            self.assertAlmostEqual(result.level_dbfs, -45.04, places=2)
            self.assertEqual(result.warnings, ())
            self.assertEqual(result.reflections, ())
            np.testing.assert_array_equal(result.frequency_hz[[0, -1]], [20, 20000])
            np.testing.assert_allclose(result.response_db, 20 * np.log10(0.5), atol=0.04)
            np.testing.assert_allclose(result.phase_deg, 0, atol=0.3)
            self.assertTrue(np.isfinite(result.waterfall_db).all())

    def test_arrival_relative_to_left_and_echo(self):
        reference, sweep = stimulus(side="Right").T
        y = reference - 0.5 * np.roll(sweep, 240) + 0.125 * np.roll(sweep, 432)
        # Test 150 ms of pre-roll and a separate take with 2.5 s pre-roll.
        for capture in (y[RATE // 4 :], np.pad(y, (int(2.1 * RATE), RATE))):
            result = analyze(capture, side="Right")
            self.assertEqual(result.delay_ms, 5)
            self.assertEqual(result.polarity, -1)
            self.assertEqual(result.impulse_ms[np.argmin(result.impulse)], 0)
            self.assertAlmostEqual(result.reflections[0][0], 4)
            self.assertAlmostEqual(result.reflections[0][1], -12.04, delta=0.15)
        early = analyze(reference + np.roll(sweep, -120), side="Right")
        self.assertEqual(early.delay_ms, -2.5)

    def test_different_clocks(self):
        reference, sweep = stimulus(side="Right").T.astype(float)
        y = reference + np.roll(sweep, 144)
        # Downsample a synthesized take to model a mic clock ~350 ppm slower.
        n = round(len(y) * (1 - 350e-6))
        drifted = np.fft.irfft(np.fft.rfft(y), n) * n / len(y)
        result = analyze(drifted, side="Right")
        self.assertAlmostEqual(result.clock_ppm, -350, delta=10)
        self.assertAlmostEqual(result.delay_ms, 3, delta=0.03)
        np.testing.assert_allclose(result.response_db, 0, atol=0.05)

    def test_dropouts_detected_before_clock_correction(self):
        for rate in (44100, RATE):
            y = stimulus(rate)[:, 0].astype(float)
            for ppm in (100, -150):
                with self.subTest(rate=rate, ppm=ppm):
                    n = round(len(y) * (1 + ppm / 1e6))
                    drifted = np.fft.irfft(np.fft.rfft(y), n) * n / len(y)
                    clean = analyze(drifted, rate)
                    self.assertFalse(clean.warnings)
                    np.testing.assert_allclose(clean.response_db, 0, atol=0.05)
                    drifted[rate : rate + 1500] = 0
                    with self.assertRaisesRegex(ValueError, "Dropout"):
                        analyze(drifted, rate)

    def test_unaligned_dropout_and_short_quantized_plateaus(self):
        for rate in (44100, RATE):
            # A valid quantized capture can contain repeated samples. Only a
            # continuous 10 ms run reaches the dropout threshold.
            y = np.round(stimulus(rate)[:, 0].astype(float) * 32768) / 32768
            self.assertFalse(analyze(y, rate).warnings)
            first = rate + 101
            stop = first + rate // 100
            y[first : stop - 1] = 0
            self.assertFalse(analyze(y, rate).warnings)
            y[stop - 1] = 0
            with self.assertRaisesRegex(ValueError, "Dropout"):
                analyze(y, rate)
            # A zero-filled buffer is still silent on a DC-biased input.
            y += 0.03
            y[first:stop] = 0
            with self.assertRaisesRegex(ValueError, "Dropout"):
                analyze(y, rate)

    def test_corrections_apply_only_to_magnitude(self):
        y = stimulus()[:, 0]
        raw = analyze(y)
        corrected = analyze(y, correction=([20, 20000], [-3, 3]))
        np.testing.assert_allclose(
            corrected.response_db - raw.response_db,
            np.linspace(-3, 3, len(raw.frequency_hz)),
            atol=1e-8,
        )
        self.assertEqual(corrected.level_dbfs, raw.level_dbfs)
        np.testing.assert_array_equal(corrected.impulse, raw.impulse)
        np.testing.assert_array_equal(corrected.phase_deg, raw.phase_deg)
        for bad in (([20, 20], [0, 0]), ([50], [0]), ([20, 100], [np.inf, 0])):
            with self.assertRaises(ValueError):
                analyze(y, correction=bad)

    def test_distinct_repeatable_room_paths_and_decay(self):
        left, right, both = (simulate(side=side) for side in ("Left", "Right", "Both"))
        np.testing.assert_array_equal(left, simulate())
        # Left carries both reference chirps. In the sweep interval both
        # playback paths sum coherently, with one shared mic noise floor.
        np.testing.assert_allclose(left[: RATE // 2], both[: RATE // 2], atol=1e-12)
        sweep = slice(RATE, 3 * RATE)
        np.testing.assert_allclose((left + right)[sweep], both[sweep], atol=6e-5)
        a, b, c = (
            analyze(y, side=s) for y, s in zip((left, right, both), ("Left", "Right", "Both"))
        )
        self.assertEqual(c.polarity, 0)
        self.assertIsNone(c.delay_ms)
        self.assertGreater(a.level_dbfs, b.level_dbfs)
        self.assertAlmostEqual(b.delay_ms - a.delay_ms, 0.75, places=2)
        for result in (a, b, c):
            self.assertFalse(result.warnings)
            self.assertGreaterEqual(len(result.reflections), 2)
            self.assertEqual(result.decay_db[0], 0)
            self.assertTrue(np.all(np.diff(result.decay_db) <= 0))
            self.assertLess(result.decay_db[-1], -40)
            self.assertEqual(result.waterfall_db.shape, (16, len(result.frequency_hz)))
            self.assertLess(np.median(result.waterfall_db[-1]), -40)
            self.assertAlmostEqual(result.waterfall_db[0].max(), 0)

    def test_spatial_power_average(self):
        a, b = (analyze(simulate(position=p)) for p in (0, 4))
        self.assertFalse(np.array_equal(a.response_db, b.response_db))
        hz, db = average_response([a, b])
        np.testing.assert_array_equal(hz, a.frequency_hz)
        power = (10 ** (a.response_db / 10) + 10 ** (b.response_db / 10)) / 2
        np.testing.assert_allclose(10 ** (db / 10), power)
        with self.assertRaises(ValueError):
            average_response([])
        with self.assertRaises(ValueError):
            average_response([a, analyze(simulate(side="Right"), side="Right")])

    def test_missing_references_invalid_and_short_signals_rejected(self):
        cues, sweep = stimulus(side="Right").T
        complete = cues + sweep
        for invalid in (
            complete[:RATE],
            complete[: -RATE // 4],
            complete[RATE:],
            np.zeros_like(complete),
            complete * np.nan,
            complete * 100,
            stimulus(),
            cues,
            sweep,
        ):
            with self.assertRaises(ValueError):
                analyze(invalid)
        lost = complete.copy()
        lost[RATE : RATE + 1500] = 0
        with self.assertRaisesRegex(ValueError, "Dropout"):
            analyze(lost)

    def test_clipping_noise_and_gain_warnings(self):
        y = stimulus()[:, 0].astype(float)
        clipped = analyze(np.clip(y * 100, -1, 1))
        self.assertIn("clipping", " ".join(clipped.warnings))
        noisy = analyze(y + np.random.default_rng(3).normal(0, 0.004, len(y)))
        self.assertAlmostEqual(noisy.snr_db, 9.5, delta=1)
        self.assertIn("noise", " ".join(noisy.warnings))
        y[4 * RATE :] *= 2
        self.assertIn("gain", " ".join(analyze(y).warnings))
