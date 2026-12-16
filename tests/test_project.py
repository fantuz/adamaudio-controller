"""Offline project integrity, comparisons and UI exercises. No microphone or speakers."""

import csv
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller.calibration import Calibration
from adamcontroller.cli import main
from adamcontroller.correction import apply_filters
from adamcontroller.project import (
    COMPARE,
    CUSTOM,
    Settings,
    analyze,
    band_changes,
    csv_text,
    example,
    project_text,
    read_project,
)
from adamcontroller.response import Curve, load_curves, rew_text


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "seat.adamproj"
        self.curves = example()

    def test_save_reopen_matches_recomputed_filter_preview(self):
        settings = Settings(target=CUSTOM, after=1, low=50, high=700, max_cut=4.5, max_filters=3)
        target = Curve("Downhill", [30, 1000, 20000], [1, 0, -2])
        a = analyze(self.curves, settings, target)
        payload = project_text(self.curves, settings, target)
        self.assertNotIn("filters", json.loads(payload))
        self.path.write_text(payload, encoding="utf8")
        curves, s, custom = read_project(self.path)
        self.assertEqual(custom.name, target.name)
        self.assertEqual(settings, s)
        self.assertTrue(curves[0].simulated)
        b = analyze(curves, s, custom)
        self.assertEqual(a.filters, b.filters)
        np.testing.assert_array_equal(a.predicted, b.predicted)
        self.assertLess(a.rms_after, a.rms_before)

    def test_reject_invalid_project_data(self):
        for path, value in [
            (("schema",), True),
            (("settings", "source"), -1),
            (("settings", "max_cut"), float("nan")),
            (("settings", "max_filters"), 7),
            (("settings", "mode"), "Execute"),
            (("settings", "target"), CUSTOM),
            (("curves", 0, "simulated"), "True"),
            (("curves", 0, "side"), "Other"),
            (("curves", 0, "db"), [2, 3]),
            (("curves", 1, "hz", 100), -1),
            (("curves", 0, "name"), "Multi\nline"),
            (("curves", 0, "warnings"), "bad"),
        ]:
            with self.subTest(key=path):
                data = json.loads(project_text(self.curves, Settings()))
                field = data
                for k in path[:-1]:
                    field = field[k]
                field[path[-1]] = value
                self.path.write_text(json.dumps(data), encoding="utf8")
                with self.assertRaises(ValueError):
                    read_project(self.path)

    def test_quality_gates(self):
        a, b = self.curves
        for c in (replace(a, side="Both"), replace(a, warnings=("clipping",))):
            with self.assertRaises(ValueError):
                analyze([c], Settings())
            self.assertTrue(analyze([c, b], Settings(mode=COMPARE, after=1)).rms)
        with self.assertRaisesRegex(ValueError, "simulation"):
            analyze([a, replace(b, simulated=False)], Settings(mode=COMPARE, after=1))
        with self.assertRaises(ValueError):
            analyze(self.curves, Settings(mode=COMPARE))
        with self.assertRaises(ValueError):
            analyze(self.curves, Settings(target=CUSTOM), replace(a, warnings=("Bad target",)))

    def test_combined_target_is_rejected_by_planner_and_saved_project_reader(self):
        a = self.curves[0]
        s = Settings(target=CUSTOM)
        with self.assertRaisesRegex(ValueError, "Both"):
            analyze(self.curves, s, replace(a, side="Both"))
        data = json.loads(project_text(self.curves, s, a))
        data["custom"]["side"] = "Both"
        self.path.write_text(json.dumps(data), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "Both"):
            read_project(self.path)

        # A combined take is still useful for comparison and can be stored as one.
        self.assertTrue(project_text([replace(a, side="Both"), a], Settings(mode=COMPARE, after=1)))

    def test_raw_deltas_and_display_offset_survive_csv_export(self):
        a = self.curves[0]
        b = replace(a, db=a.db - 0.5)
        for match in (True, False):
            s = Settings(mode=COMPARE, after=1, match=match)
            result = analyze([a, b], s)
            self.assertAlmostEqual(result.offset, 0.5 if match else 0)
            self.assertAlmostEqual(result.rms, 0 if match else 0.5)
            values = list(csv.DictReader(csv_text(result, s, True).splitlines()))
            self.assertEqual(len(values), len(result.hz))
            self.assertAlmostEqual(float(values[0]["after_minus_before_db"]), 0 if match else -0.5)
            for lo, hi, mean, peak in band_changes(result):
                self.assertGreater(hi, lo)
                self.assertAlmostEqual(mean, 0 if match else -0.5)
                self.assertAlmostEqual(peak, 0 if match else 0.5)


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.w = Calibration()
        self.t = self.w.studio
        self.addCleanup(self._close)
        self.w.show()
        self.app.processEvents()
        self.w.tabs.setCurrentIndex(2)

    def _close(self):
        self.t.dirty = False
        self.w.close()
        self.w.deleteLater()

    def _wait(self, widget):
        end = time.monotonic() + 10
        while widget.job is not None and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertIsNone(widget.job)
        self.app.processEvents()

    def test_silent_walkthrough_exports_and_no_stale_filters(self):
        t = self.t
        t.example_button.click()
        self.assertTrue(t.result.filters)
        self.assertIn("# Simulation", t.export_text("eq"))
        self.assertIn("predicted_db", t.export_text("csv"))
        self.assertIn("data:image/png", t.export_text("report"))
        self.assertIn("Simulated", t.export_text("rew"))
        self.assertIn("Target", t.export_text("target"))
        with (
            patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel),
            patch.object(QFileDialog, "getSaveFileName") as choose,
        ):
            t._save("eq")
            choose.assert_not_called()
        t.low.setValue(700)
        self.assertIsNone(t.result)
        self.assertFalse(t.plot.traces)
        self.assertFalse(t.export_actions["eq"].isEnabled())
        with self.assertRaises(ValueError):
            t.export_text("eq")
        t.high.setValue(2000)
        t.mode.setCurrentText(COMPARE)
        self.assertIsNotNone(t.result)
        self.assertIn("after_minus_before_db", t.export_text("csv"))
        self.assertFalse(t.export_actions["eq"].isEnabled())
        self.assertFalse(self.w.audio.stream.running)

    def test_atomic_save_and_restore_with_target(self):
        t = self.t
        t.example()
        target = self.path / "shape.txt"
        target.write_text("20 2\n900 0\n20000 -2\n")
        t.read(target, "target")
        self._wait(t)
        self.assertEqual(t.settings().target, CUSTOM)
        f = self.path / "project.adamproj"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(f), "")):
            t._save("project")
        self.assertFalse(t.dirty)
        expected = t.result.filters
        t._clear()
        t.read(f, "project")
        self._wait(t)
        self.assertEqual(t.result.filters, expected)
        self.assertEqual(t.settings().target, CUSTOM)
        t.read(target, "project")
        self._wait(t)
        self.assertIsNotNone(t.result)
        self.assertEqual(t.result.filters, expected)

    def test_rejected_target_preserves_prior_valid_selection(self):
        t = self.t
        t.example()
        path = self.path / "target.txt"
        single = replace(example()[0], name="Single", side="Right")
        for curve, reason in (
            (replace(single, side="Both"), "Both"),
            (replace(single, warnings=("Clipped",)), "flagged"),
        ):
            with self.subTest(reason=reason):
                path.write_text(rew_text(single), encoding="utf8")
                t.read(path, "target")
                self._wait(t)
                self.assertEqual(t.settings().target, CUSTOM)
                self.assertEqual(t.custom.side, "Right")
                t.dirty = False
                original, result = t.custom, t.result
                path.write_text(rew_text(curve), encoding="utf8")
                t.read(path, "target")
                self._wait(t)
                self.assertIn(reason, t.notice.text())
                self.assertIs(t.custom, original)
                self.assertIs(t.result, result)
                self.assertFalse(t.dirty)

    def test_e1_target_choices_match_cli_and_limited_cuts(self):
        t = self.t
        t.example()
        source = Path(__file__).resolve().parents[1] / "examples" / "response.txt"
        shape = self.path / "shape.txt"
        shape.write_text("40 2\n100 1\n500 0\n")
        for target in ("Flat", "Gentle tilt", "Bass lift", CUSTOM):
            with self.subTest(target=target):
                if target == CUSTOM:
                    t.read(shape, "target")
                    self._wait(t)
                    args = ["--custom-target", str(shape)]
                else:
                    t.target.setCurrentText(target)
                    args = ["--target", target]
                self.assertEqual(t.settings().target, target)
                with redirect_stdout(StringIO()) as output:
                    self.assertEqual(main(["plan", str(source), "--json", *args]), 0)
                cli = json.loads(output.getvalue())
                plan = t.result
                self.assertEqual(
                    cli["filters"],
                    [dict(frequency_hz=f.frequency, gain_db=f.gain, q=f.q) for f in plan.filters],
                )
                self.assertAlmostEqual(cli["rms_after_db"], plan.rms_after)
                if target == "Flat":
                    self.assertEqual(len(plan.filters), 3)
                    self.assertAlmostEqual(plan.rms_before, 3.61, delta=0.01)
                    self.assertAlmostEqual(plan.rms_after, 1.70, delta=0.01)
        t.target.setCurrentText("Flat")
        t.count.setValue(2)
        t.cut.setValue(2.5)
        self.assertTrue(0 < len(t.result.filters) <= 2)
        gains = apply_filters(np.geomspace(20, 20000, 10001), t.result.filters)
        self.assertLessEqual(gains.max(), 1e-10)
        self.assertGreaterEqual(gains.min(), -2.5 - 1e-10)

    def test_e2_bad_target_does_not_displace_accepted_curve(self):
        t = self.t
        t.example()
        path = self.path / "target.txt"
        path.write_text("20 1\n1000 0\n")
        t.read(path, "target")
        self._wait(t)
        previous, result = t.custom, t.result
        self.assertIsNotNone(previous)
        for data in ("500 1\n40 0", "40 1\n40 2", "40 nan\n500 0", "80 0\n500 0"):
            with self.subTest(data=data):
                path.write_text(data)
                t.read(path, "target")
                self._wait(t)
                self.assertIs(t.custom, previous)
                self.assertIs(t.result, result)
        t.high.setValue(1500)
        self.assertIsNone(t.result)
        self.assertFalse(t.export_actions["eq"].isEnabled())
        self.assertIn("cover", t.notice.text())

    def test_read_only_snapshot_survives_room_reset(self):
        self.w.tabs.setCurrentIndex(1)
        room = self.w.room
        room.measure.click()
        self._wait(room)
        self.w.tabs.setCurrentIndex(2)
        self.assertTrue(self.t.use_room.isEnabled())
        self.t.use_room.click()
        room.reset_source(48000, "other route", False)
        self.assertEqual(len(self.t.curves), 1)
        self.assertTrue(self.t.curves[0].simulated)
        self.assertIsNotNone(self.t.result)

    def test_import_export_escapes_markup_and_discard_prompt(self):
        t = self.t
        x = replace(example()[0], name="<script>alert(1)</script>", simulated=False)
        t.add_curves([x])
        self.assertNotIn("<script>", t.export_text("report"))
        self.assertIn("&lt;script&gt;", t.export_text("report"))
        f = self.path / "curve.txt"
        f.write_text(t.export_text("rew"), encoding="utf8")
        self.assertEqual(load_curves(f)[0].name, x.name)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
            self.w.accept()
            self.assertTrue(self.w.isVisible())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Discard):
            self.w.accept()
            self.assertFalse(self.w.isVisible())

    def test_simulated_target_also_marks_the_prediction(self):
        t = self.t
        real = replace(example()[0], simulated=False)
        target = Curve("Example target", [20, 20000], [0, 0], simulated=True)
        t._set([real], Settings(target=CUSTOM), target)
        self.assertIn("SIMULATION", t.badge.text())
        self.assertTrue(t.export_text("eq").startswith("# Simulation"))
        self.assertEqual(t.export_text("csv").splitlines()[1].split(",")[0], "True")

    def test_second_selection_for_after_and_round_trip(self):
        t = self.t
        t.read(Path(__file__).resolve().parents[1] / "examples" / "response.txt", "response")
        self._wait(t)
        self.assertTrue(t.result.filters)
        t.add_curves([example()[1]])
        self.assertEqual(t.settings().mode, COMPARE)
        self.assertIsNotNone(t.result)
        self.assertEqual(t.settings().source, 0)
        self.assertEqual(t.settings().after, 1)
        t.match.click()
        self.assertTrue(t.settings().match)
        t._remove()
        self.assertIsNone(t.result)
