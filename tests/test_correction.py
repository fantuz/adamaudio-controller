"""Correction suggestions and comparison are pure DSP. No drivers or devices."""

import re
import unittest

import numpy as np

from adamcontroller.correction import TARGETS, Filter, apply_filters, compare, eq_text, plan


def peak(hz, center, height=5, width=0.25):
    return height * np.exp(-0.5 * (np.log2(hz / center) / width) ** 2)


class CorrectionTests(unittest.TestCase):
    hz = np.geomspace(20, 20000, 241)

    def test_peaking_response_matches_independent_complex_biquad(self):
        # Use direct z-transform coefficients rather than the engine's
        # real-valued magnitude formula. Include frequencies near Nyquist.
        hz = np.array([0, 20, 50, 800, 3000, 11000, 15000, 20000, 24000])
        z = np.exp(-2j * np.pi * hz / 48000)
        filters = (Filter(50, -4.5, 2.1), Filter(15000, -2.5, 0.8))
        expected = np.ones_like(z)
        for band in filters:
            a = 10 ** (band.gain / 40)
            omega = 2 * np.pi * band.frequency / 48000
            alpha = np.sin(omega) / (2 * band.q)
            b1 = -2 * np.cos(omega)
            numerator = 1 + alpha * a + b1 * z + (1 - alpha * a) * z**2
            denominator = 1 + alpha / a + b1 * z + (1 - alpha / a) * z**2
            expected *= numerator / denominator
            self.assertAlmostEqual(apply_filters([band.frequency], [band])[0], band.gain)
        np.testing.assert_allclose(
            apply_filters(hz, filters), 20 * np.log10(abs(expected)), atol=1e-8
        )
        np.testing.assert_array_equal(apply_filters(hz, []), np.zeros_like(hz))
        for bad in (Filter(80, 3, 1), Filter(24000, -2, 1), Filter(100, -2, 0)):
            with self.assertRaises(ValueError):
                apply_filters(hz, [bad])

    def test_broad_peak_prediction_and_export(self):
        db = 76 + peak(self.hz, 100)
        p = plan(self.hz, db)
        np.testing.assert_array_equal(p.hz, self.hz)
        np.testing.assert_array_equal(p.before, db)
        np.testing.assert_allclose(p.target, 76, atol=1e-5)
        self.assertEqual(len(p.filters), 1)
        self.assertAlmostEqual(p.filters[0].frequency, 100, delta=3)
        self.assertLess(p.rms_after, p.rms_before / 2)
        self.assertTrue(np.all(p.predicted <= p.before))
        self.assertLess(p.predicted[-1], p.before[-1])  # No artificial band-edge truncation.
        text = eq_text(p)
        pattern = r"Filter (\d+): ON PK Fc ([\d.]+) Hz Gain (-[\d.]+) dB Q ([\d.]+)"
        parsed = []
        for i, line in enumerate(text.splitlines(), start=1):
            match = re.fullmatch(pattern, line)
            self.assertIsNotNone(match)
            self.assertEqual(int(match[1]), i)
            parsed.append(Filter(*map(float, match.groups()[1:])))
        self.assertEqual(tuple(parsed), p.filters)
        np.testing.assert_allclose(p.before + apply_filters(p.hz, parsed), p.predicted)

    def test_overlaps_respect_total_cut_across_entire_spectrum(self):
        db = peak(self.hz, 100, 9) + peak(self.hz, 160, 8, 0.22) + peak(self.hz, 8000, 9)
        dense = np.geomspace(1, 24000, 100001)
        for limit in (1, 3.5, 6):
            p = plan(self.hz, db, low=55, high=260, max_cut=limit, max_filters=3)
            self.assertTrue(1 <= len(p.filters) <= 3)
            self.assertTrue(all(55 <= f.frequency <= 260 and 0 < f.q <= 4 for f in p.filters))
            combined = apply_filters(dense, p.filters)
            self.assertGreaterEqual(combined.min(), -limit - 1e-8)
            self.assertLessEqual(combined.max(), 1e-8)
            self.assertLess(p.rms_after, p.rms_before)
        self.assertGreater(len(p.filters), 1)
        self.assertGreater(sum(-f.gain for f in p.filters), limit)
        self.assertEqual(len(plan(self.hz, db, max_filters=1).filters), 1)

    def test_flat_null_narrow_spike_and_monotone_slope_stay_untouched(self):
        for n in (31, 61, 241, 4001):
            hz = np.geomspace(20, 20000, n)
            spike = np.zeros_like(hz)
            spike[np.argmin(abs(hz - 100))] = 24
            for data in (spike, -peak(hz, 100, 18), np.zeros_like(hz), -2 * np.log2(hz)):
                p = plan(hz, data)
                self.assertFalse(p.filters)
                self.assertEqual(eq_text(p), "")
                np.testing.assert_array_equal(p.predicted, data)
            self.assertTrue(plan(hz, peak(hz, 100)).filters)

    def test_equal_log_weighting_despite_irregular_rew_bins(self):
        # A dense patch of midrange bins must not determine the target level.
        def curve(hz):
            return 73 + peak(hz, 90) + peak(hz, 850, 8, 0.05)

        base = np.geomspace(20, 20000, 1201)
        irregular = np.unique(np.r_[base, np.linspace(847, 853, 10000)])
        a = plan(base, curve(base))
        b = plan(irregular, curve(irregular))
        self.assertAlmostEqual(b.target[0], 73, places=4)
        self.assertEqual(a.filters, b.filters)
        self.assertAlmostEqual(a.rms_before, b.rms_before)
        c = plan(irregular, curve(irregular) - 105)
        self.assertEqual(c.filters, b.filters)
        np.testing.assert_allclose(c.predicted, b.predicted - 105)

    def test_presets_and_custom_targets_are_shifted_without_extrapolation(self):
        flat = self.hz * 0 + 72
        self.assertIn("Flat", TARGETS)
        tilt = plan(self.hz, flat, target="Gentle tilt")
        self.assertAlmostEqual(tilt.target[-1] - tilt.target[0], -0.5 * np.log2(1000))
        lift = plan(self.hz, flat, target="Bass lift")
        self.assertAlmostEqual(lift.target[0] - lift.target[-1], 3)
        custom = ([40, 200, 500], [3, 0, 0])
        p = plan(self.hz, flat, target=custom)
        self.assertTrue(np.all((p.hz >= 40) & (p.hz <= 500)))
        self.assertIn("midrange", " ".join(p.warnings))
        self.assertGreater(p.target[0], p.target[-1])
        shifted = plan(self.hz, flat, target=(custom[0], [83, 80, 80]))
        np.testing.assert_allclose(shifted.target, p.target)
        with self.assertRaisesRegex(ValueError, "cover"):
            plan(self.hz, flat, target=([60, 500], [0, 0]))

    def test_compare_common_band_and_reference_offset(self):
        a = np.geomspace(20, 5000, 300)
        b = np.geomspace(55, 2000, 1001)
        before = 74 - np.log2(a / 1000)
        after = 77 - np.log2(b / 1000) - peak(b, 100, 4)
        result = compare(a, before, b, after, low=40, high=250)
        self.assertAlmostEqual(result.offset, -3, places=4)
        self.assertAlmostEqual(result.hz[0], 55)
        self.assertAlmostEqual(result.hz[-1], 250)
        self.assertAlmostEqual(result.peak, 4, delta=0.01)
        np.testing.assert_array_equal(result.delta, result.after - result.before)
        self.assertAlmostEqual(result.rms, np.sqrt(np.mean(result.delta**2)))
        raw = compare(a, before, b, after, low=40, high=250, match=False)
        self.assertEqual(raw.offset, 0)
        np.testing.assert_allclose(raw.after - result.after, 3, atol=1e-5)
        fallback = compare([20, 200], [2, 2], [60, 300], [5, 5], low=20, high=500)
        self.assertEqual(fallback.offset, -3)
        self.assertEqual(fallback.rms, 0)

    def test_invalid_curves_settings_and_empty_overlap(self):
        with self.assertRaises(ValueError):
            compare([20, 50], [1, 0], [100, 200], [1, 0], low=20, high=500)
        for hz, db in (
            ([], []),
            ([20], [3]),
            ([0, 30], [1, 0]),
            ([40, 40], [1, 0]),
            ([20, 30], [1]),
            ([20, 30], [1, np.nan]),
            ([20, np.inf], [1, 0]),
            ([[20, 30]], [[1, 0]]),
        ):
            with self.assertRaises(ValueError):
                plan(hz, db)
        for kwargs in (
            dict(low=500),
            dict(high=50000),
            dict(max_filters=0),
            dict(max_filters=7),
            dict(max_filters=1.5),
            dict(max_cut=7),
            dict(max_cut=float("nan")),
            dict(target="Unknown"),
            dict(target=([10, 40], [0])),
        ):
            with self.assertRaises(ValueError):
                plan(self.hz, peak(self.hz, 100), **kwargs)
