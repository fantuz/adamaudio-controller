"""Synthetic holdouts, independent direct-form biquad response and report safety."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from adamcontroller import eqvalidation, multieq
from adamcontroller.project import Settings


def independent_gain(hz, filters):
    """Evaluate the 48 kHz peaking biquads directly on the unit circle."""
    delay = np.exp(-2j * np.pi * hz / 48000)
    transfer = np.ones_like(delay)
    for cut in filters:
        omega = 2 * np.pi * cut.frequency / 48000
        alpha = np.sin(omega) / (2 * cut.q)
        a = 10 ** (cut.gain / 40)
        passband = 1 - 2 * np.cos(omega) * delay + delay**2
        shift = alpha * (1 - delay**2)
        transfer *= (passband + a * shift) / (passband + shift / a)
    return 20 * np.log10(abs(transfer))


class ValidationTests(unittest.TestCase):
    def test_five_rotations_recompute_without_hidden_position(self):
        for conflict in (False, True):
            curves = multieq.example(conflict, five=True)
            result = eqvalidation.assess(curves)
            self.assertEqual(len(result.strategies), 2)
            for strategy in result.strategies:
                self.assertEqual(strategy.confidence, "Conflict" if conflict else "Consistent")
                self.assertEqual(len(strategy.predictions), 5)
                for i, p in enumerate(strategy.predictions):
                    fit = multieq.optimize(curves[:i] + curves[i + 1 :], profile=strategy.profile)
                    self.assertEqual(p.filters, fit.filters)
                    self.assertEqual(p.position, curves[i].position)
                    self.assertEqual(p.outcome == "Worse", i == 2 and conflict)
                    grid = fit.average.hz
                    # Synthetic peaks are silent in the midrange reference band.
                    before = np.interp(np.log(grid), np.log(curves[i].hz), curves[i].db)
                    predicted = before + independent_gain(grid, p.filters)
                    self.assertAlmostEqual(p.before, np.sqrt(np.mean(before**2)), delta=0.01)
                    self.assertAlmostEqual(p.predicted, np.sqrt(np.mean(predicted**2)), delta=0.01)
                self.assertGreater(len(strategy.bands), 5)
                self.assertTrue(all(b.improved + b.worse <= 5 for b in strategy.bands))
                self.assertTrue(
                    any(b.worse for b in strategy.bands)
                    if conflict
                    else any(b.improved == 5 for b in strategy.bands)
                )

    def test_shared_coverage_uses_same_reference_and_limits(self):
        curves = multieq.example(five=True)
        c = curves[1]
        curves[1] = replace(c, hz=c.hz[99:], db=c.db[99:])
        settings = Settings(target="Gentle tilt", max_filters=1, max_cut=1.5)
        report = eqvalidation.assess(curves, settings)
        self.assertGreater(report.low, 40)
        self.assertIn("Restricted to shared coverage.", report.warnings)
        for s in report.strategies:
            for row in s.predictions:
                self.assertLessEqual(len(row.filters), 1)
                self.assertTrue(all(-1.5 <= f.gain < 0 for f in row.filters))

    def test_flat_data_no_cut_and_group_checks(self):
        curves = [replace(c, db=np.zeros_like(c.db)) for c in multieq.example()]
        self.assertFalse(eqvalidation.assess(curves).warnings)
        bound = [replace(curves[0], position=str(i)) for i in range(eqvalidation.MAX_POSITIONS)]
        self.assertEqual(len(eqvalidation.assess(bound).strategies[0].predictions), len(bound))
        for strategy in eqvalidation.assess(curves).strategies:
            self.assertEqual(strategy.confidence, "No benefit")
            self.assertTrue(all(not p.filters and p.benefit == 0 for p in strategy.predictions))
        for bad in (
            curves[:2],
            [*bound, curves[0]],
            [*curves, curves[0]],
            [*curves[:2], replace(curves[2], side="Right")],
        ):
            with self.assertRaises(ValueError):
                eqvalidation.assess(bad)

    def test_relabelled_nonflat_response_warns_in_both_previews_and_print(self):
        curves = multieq.example()
        curves[2] = replace(curves[1], position=curves[2].position, db=curves[1].db.copy())
        result = eqvalidation.assess(curves)
        self.assertIn("Identical responses", " ".join(multieq.optimize(curves).warnings))
        self.assertIn("Identical responses", eqvalidation.report(result))
        self.assertEqual({s.confidence for s in result.strategies}, {"Repeated input"})
        curves[2] = replace(curves[0], position=curves[2].position, db=curves[0].db.copy())
        conflict = eqvalidation.assess(curves)
        self.assertIn("Identical responses", eqvalidation.report(conflict))
        self.assertEqual({s.confidence for s in conflict.strategies}, {"Conflict"})

    def test_report_escapes_labels_and_preserves_files(self):
        curves = multieq.example(conflict=True)
        curves[0] = replace(curves[0], position="<b>Seat</b>")
        report = eqvalidation.assess(curves)
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "report.html"
        eqvalidation.save(path, report)
        html = path.read_text(encoding="utf-8")
        for keyword in (
            "&lt;b&gt;Seat",
            "Simulated",
            "Conflict",
            "Frequency consistency",
            "Standard",
            "Conservative",
        ):
            self.assertIn(keyword, html)
        self.assertNotIn("<b>Seat", html)
        with self.assertRaises(ValueError):
            eqvalidation.save(path, report)
        self.assertEqual(path.read_text(encoding="utf-8"), html)
