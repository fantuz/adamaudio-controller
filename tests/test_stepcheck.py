"""Repeated relative-level screening from synthetic samples and local CSV only."""

import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.meterui import MeterTab
from adamcontroller.stepcheck import (
    FIELDS,
    LIMIT,
    PROFILES,
    Cycle,
    Series,
    assess,
    csv_text,
    load_cycles,
    simulate,
)
from adamcontroller.stepui import StepReview


def readings(*deltas, target=-0.5):
    return Series(target, tuple(Cycle(-30, -30 + d, -30) for d in deltas), "file")


class StepScreen(unittest.TestCase):
    def test_cycle_uses_both_endpoints(self):
        c = Cycle(-30, -30.4, -29.8)
        self.assertAlmostEqual(c.step, -0.5)
        self.assertAlmostEqual(c.drift, 0.2)
        self.assertAlmostEqual(Cycle(c.end, c.b, c.a).drift, -0.2)

    def test_confidence_describes_repeatability_independent_of_target(self):
        self.assertEqual(assess(readings(-0.5, -0.5)).confidence, "Low")
        self.assertEqual(assess(readings(-0.5, -0.5, -0.5)).confidence, "Moderate")
        reduced = assess(readings(*[-0.2] * 5))
        self.assertEqual((reduced.confidence, reduced.status), ("High", "Off target"))
        self.assertEqual(assess(readings(-0.5, -0.5, -0.5, -0.5, -0.8)).confidence, "Low")

    def test_both_signs_and_median_not_mean(self):
        for sign in (1, -1):
            s = readings(sign * 0.5, sign * 0.5, sign * 0.65, target=sign * 0.5)
            result = assess(s)
            self.assertEqual(result.status, "Consistent")
            self.assertAlmostEqual(result.median_db, s.target)
            self.assertAlmostEqual(result.error_db, 0)
            self.assertAlmostEqual(result.spread_db, 0.15)

    def test_even_number_median_and_signed_error(self):
        result = assess(readings(-0.5, -0.5, -0.45, -0.4))
        self.assertAlmostEqual(result.median_db, -0.475)
        self.assertAlmostEqual(result.error_db, 0.025)

    def test_inclusive_step_and_spread_thresholds(self):
        self.assertEqual(assess(readings(-0.6, -0.4, -0.4)).status, "Consistent")
        self.assertEqual(assess(readings(-0.601, -0.4, -0.4)).status, "Inconclusive")
        self.assertEqual(assess(readings(-0.6, -0.6, -0.6)).status, "Consistent")
        self.assertEqual(assess(readings(-0.601, -0.601, -0.601)).status, "Off target")

    def test_drift_includes_all_baselines_across_cycles(self):
        for delta, status in ((0.2, "Consistent"), (0.201, "Inconclusive")):
            rows = tuple(Cycle(x, x - 0.5, x) for x in (0, delta, 0))
            self.assertTrue(all(c.drift == 0 for c in rows))
            outcome = assess(Series(-0.5, rows, "meter"))
            self.assertAlmostEqual(outcome.drift_db, delta)
            self.assertEqual(outcome.status, status)

    def test_three_cycles_minimum(self):
        for n in (1, 2):
            result = assess(readings(*([-0.5] * n)))
            self.assertEqual(result.status, "Inconclusive")
            self.assertIn("three", " ".join(result.reasons))

    def test_clip_flag_overrides_otherwise_consistent_step(self):
        s = readings(-0.5, -0.5, -0.5)
        rows = (*s.cycles[:2], replace(s.cycles[2], clipped=True))
        result = assess(replace(s, cycles=rows))
        self.assertEqual(result.status, "Inconclusive")
        self.assertIn("Clipping", " ".join(result.reasons))

    def test_inconclusive_precedes_diagnosing_mismatch(self):
        result = assess(readings(0.1, 0.5, 0.5))
        self.assertEqual(result.status, "Inconclusive")
        self.assertNotIn("Opposite", " ".join(result.reasons))

    def test_off_target_directions(self):
        for delta, cue in ((-0.18, "Reduced"), (0.5, "Opposite"), (-1, "Larger")):
            with self.subTest(delta=delta):
                result = assess(readings(delta, delta, delta))
                self.assertEqual(result.status, "Off target")
                self.assertIn(cue, " ".join(result.reasons))

    def test_repeatable_profiles_with_both_directions(self):
        statuses = ("Consistent", "Consistent", "Off target", "Inconclusive", "Inconclusive")
        for profile, status in zip(PROFILES, statuses, strict=True):
            for target in (-0.5, 0.5):
                with self.subTest(profile=profile, target=target):
                    s = simulate(profile, target)
                    self.assertEqual(len(s.cycles), 10)
                    self.assertEqual(s, simulate(profile, target))
                    self.assertEqual(s.source, "simulation")
                    self.assertEqual(assess(s).status, status)
        with self.assertRaises(ValueError):
            simulate("Unrecognised")

    def test_finite_levels_and_boolean_clip_only(self):
        for value in (np.nan, np.inf, -np.inf, True, -240.1, 180.1, "-1"):
            for index in range(3):
                with self.subTest(value=value, index=index), self.assertRaises(ValueError):
                    values = [0, 0, 0]
                    values[index] = value
                    Cycle(*values)
        with self.assertRaises(ValueError):
            Cycle(-24, -24.5, -24, 1)

    def test_source_target_and_series_bounds(self):
        c = Cycle(-24, -24.5, -24)
        s = Series(0.5, (c,) * LIMIT, "file")
        for change in (
            dict(target=0),
            dict(source="unknown"),
            dict(cycles=()),
            dict(cycles=(c,) * (LIMIT + 1)),
            dict(cycles=(None,)),
        ):
            with self.assertRaises(ValueError):
                replace(s, **change)


class StepExchange(unittest.TestCase):
    def setUp(self):
        self.file = Path(self.enterContext(tempfile.TemporaryDirectory())) / "checks.csv"
        self.header = ",".join(FIELDS) + "\n"
        self.row = "file,-0.5,-21,-21.5,-21,0\n"

    def test_export_preserves_target_source_and_flags(self):
        for source in ("file", "meter", "simulation"):
            s = Series(0.5, (Cycle(-25, -24.5, -25, True), Cycle(-24, -23.4, -24.1)), source)
            self.file.write_bytes(csv_text(s).encode("utf-8-sig"))
            self.assertEqual(load_cycles(self.file), s)
            self.assertEqual(csv_text(s).splitlines()[0], ",".join(FIELDS))

    def test_bad_input_headers_rows_clip_and_encoding(self):
        for raw in (
            b"",
            self.header.encode(),
            b"\xff",
            b"x,y,z\n1,2,3",
            (self.header + "file,-0.5,-21,-21.5,-21,True").encode(),
            (self.header + "file,-0.5,-21,-21.5,-21").encode(),
            (self.header + 'file,"-0.5,-21,-21.5,-21,0').encode(),
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.file.write_bytes(raw)
                load_cycles(self.file)

    def test_mixed_sources_and_targets_rejected(self):
        for change in (self.row.replace("file", "meter"), self.row.replace("-0.5", "+0.5")):
            with self.assertRaises(ValueError):
                self.file.write_text(self.header + self.row + change)
                load_cycles(self.file)

    def test_nonfinite_level_or_target_in_file(self):
        for token in ("nan", "inf", "-inf", ""):
            for field in ("-0.5", "-21.5"):
                self.file.write_text(self.header + self.row.replace(field, token))
                with self.assertRaises(ValueError):
                    load_cycles(self.file)

    def test_cap_file_size_and_number_of_rows(self):
        self.file.write_bytes(b"x" * 32769)
        with self.assertRaisesRegex(ValueError, "32 KiB"):
            load_cycles(self.file)
        self.file.write_text(self.header + self.row * (LIMIT + 1))
        with self.assertRaises(ValueError):
            load_cycles(self.file)


class StepWidgets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "socket.socket",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.audioui.audio_api",
        ):
            spy = self.enterContext(patch(name, side_effect=AssertionError))
            self.addCleanup(spy.assert_not_called)
        self.tab = MeterTab()
        self.addCleanup(self.tab.deleteLater)
        self.wave = 0.1 * np.sin(np.arange(48000) * np.pi / 24)
        self.tab.reset_source(48000, "demo", True)

    def capture(self, db=0):
        self.tab.feed(self.wave * 10 ** (db / 20))
        self.assertTrue(self.tab.record.isEnabled())
        self.tab.record.click()

    def cycle(self, db=-0.5):
        self.capture()
        self.capture(db)
        self.capture()

    def dialog(self, **kwargs):
        d = StepReview(**kwargs)
        self.addCleanup(d.deleteLater)
        self.addCleanup(d.hide)
        d.show()
        self.app.processEvents()
        return d

    def test_requires_fresh_one_second_between_readings(self):
        t = self.tab
        self.assertFalse(t.record.isEnabled())
        self.capture()
        self.assertEqual(t.record.text(), "Record B")
        t.record.click()
        self.assertEqual(len(t.partial), 1)
        t.feed(self.wave[:43200])
        self.assertFalse(t.record.isEnabled())
        t.feed(self.wave[43200:])
        self.assertTrue(t.record.isEnabled())
        t.record.click()
        self.assertEqual(t.record.text(), "Return A")
        self.assertFalse(t.cycles)
        self.capture()
        self.assertEqual(t.record.text(), "Record A")
        self.assertIn("1", t.repeats.text())

    def test_record_both_directions_separate_from_saved_pair(self):
        t = self.tab
        for i, target in enumerate((-0.5, 0.5)):
            t.target.setCurrentIndex(i)
            for _ in range(3):
                self.cycle(target)
            self.assertEqual(len(t.cycles), 3)
            self.assertAlmostEqual(t.cycles[-1].step, target)
            self.assertFalse(t.captures)
            self.assertEqual(
                assess(Series(target, tuple(t.cycles), "simulation")).status, "Consistent"
            )

    def test_silence_clip_and_out_of_range_never_enter_cycle(self):
        t = self.tab
        self.capture()
        for samples in (np.zeros_like(self.wave), self.wave * 20, self.wave * 1e-13):
            t.feed(samples)
            self.assertFalse(t.record.isEnabled())
            t.record.click()
            self.assertEqual(len(t.partial), 1)
        self.capture(-0.5)
        self.capture()
        self.assertAlmostEqual(t.cycles[0].step, -0.5)

    def test_new_source_weighting_or_target_invalidates_prior_series(self):
        t = self.tab
        for change in (
            lambda: t.reset_source(48000, "another", False),
            lambda: t.weight.setCurrentText("A"),
            lambda: t.target.setCurrentIndex(1),
        ):
            self.cycle()
            self.capture()
            change()
            self.assertFalse(t.cycles)
            self.assertFalse(t.partial)
            self.assertEqual(t.record.text(), "Record A")

    def test_stop_keeps_finished_cycles_only_for_review(self):
        t = self.tab
        self.cycle()
        self.capture()
        t.stop()
        self.assertFalse(t.partial)
        self.assertFalse(t.record.isEnabled())
        self.assertEqual(len(t.cycles), 1)
        with patch("adamcontroller.stepui.StepReview") as review:
            t.repeats.click()
            review.assert_called_once_with(t, Series(-0.5, tuple(t.cycles), "simulation"), -0.5)
            review.return_value.exec.assert_called_once()
        t.reset_source(48000, "demo", True)
        self.assertFalse(t.cycles)

    def test_reset_while_stopped_clears_completed_cycles(self):
        self.cycle()
        self.tab.stop()
        self.assertTrue(self.tab.cycles)
        self.tab._restart()
        self.assertFalse(self.tab.cycles)
        self.assertIsNone(self.tab.meter)
        self.assertIn("(0)", self.tab.repeats.text())

    def test_meter_handoff_preserves_origin_and_target(self):
        t = self.tab
        t.reset_source(48000, "synthetic fixture", False)
        t.target.setCurrentIndex(1)
        self.cycle(0.5)
        with patch("adamcontroller.stepui.StepReview") as review:
            t.repeats.click()
            review.assert_called_once_with(t, Series(0.5, tuple(t.cycles), "meter"), 0.5)

    def test_empty_review_opens_simulation_even_with_no_source(self):
        empty = MeterTab()
        self.addCleanup(empty.deleteLater)
        with patch("adamcontroller.stepui.StepReview") as review:
            empty.repeats.click()
            review.assert_called_once_with(empty, None, -0.5)
        d = self.dialog(target=0.5)
        self.assertIn("SIMULATION", d.source.text())
        self.assertIn("+0.5", d.source.text())
        self.assertEqual(d.grid.rowCount(), 10)
        self.assertIn("Consistent", d.title.text())

    def test_meter_series_limit_disables_record(self):
        t = self.tab
        t.cycles = [Cycle(-24, -24.5, -24)] * LIMIT
        t.feed(self.wave)
        self.assertFalse(t.record.isEnabled())
        t.record.click()
        self.assertEqual(len(t.cycles), LIMIT)

    def test_step_review_simulates_only_on_request(self):
        d = self.dialog(recorded=readings(-0.5, -0.5, -0.5))
        self.assertIn("FILE", d.source.text())
        self.assertEqual(d.grid.rowCount(), 3)
        d.profile.setCurrentIndex(2)
        self.assertEqual(d.series.source, "file")
        d.example.click()
        self.assertIn("SIMULATION", d.source.text())
        self.assertIn("Off target", d.title.text())
        self.assertEqual(d.grid.rowCount(), 10)

    def test_csv_open_error_preserves_visible_review(self):
        d = self.dialog()
        original = d.series
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "invalid.csv"
        path.write_text("invalid")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            d.open_file.click()
        self.assertTrue(d.note.text())
        self.assertIs(d.series, original)
        self.assertEqual(d.grid.rowCount(), len(original.cycles))

    def test_csv_save_reload_with_clip_flag(self):
        c = Cycle(-24, -23.5, -24, True)
        recorded = Series(0.5, (c,) * 3, "meter")
        d = self.dialog(recorded=recorded, target=0.5)
        self.assertIn("clip", d.grid.item(0, 0).text())
        self.assertIn("Inconclusive", d.title.text())
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "cycles.csv"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            d.save.click()
        self.assertEqual(load_cycles(path), recorded)
        d.example.click()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            d.open_file.click()
        self.assertEqual(d.series, recorded)
        self.assertIn("CSV", d.source.text())
        self.assertIn("METER", d.source.text())
        self.assertIn("+0.5", d.source.text())
        self.assertEqual(d.grid.rowCount(), 3)
