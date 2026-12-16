"""Silent microphone correction, confidence and room-to-EQ handoff."""

import csv
import json
import os
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller.calibration import Calibration
from adamcontroller.meter import microphone_curve
from adamcontroller.project import COMPARE, PLAN, read_project
from adamcontroller.response import Curve, corrected_copy, from_takes, load_curves
from adamcontroller.roominsights import confidence


class MicFiles(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "mic.cal"

    def test_sign_headers_decimal_comma_and_quoted_data(self):
        for text in (
            '"Sens Factor = -0.3 dB"\n"Hz","dB"\n"20","2.5"\n"20000","-1.5"',
            "Frequency;dB;Phase\n20;2,5;0\n20000;-1,5;120",
            "20\t2,5\n20000\t-1,5",
        ):
            self.path.write_text(text, encoding="utf-8-sig")
            np.testing.assert_array_equal(microphone_curve(self.path)[1], [-2.5, 1.5])
            np.testing.assert_array_equal(
                microphone_curve(self.path, response=False)[1], [2.5, -1.5]
            )

    def test_invalid_rows_are_never_silently_skipped(self):
        for row in (
            "30,,5",
            '"30","broken"',
            "30,0,nan",
            '30,"2',
            "30,1_2",
            "30\x00 1",
            "\t30\t1",
            ";30;1",
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.path.write_text("20 0\n" + row + "\n20000 0")
                microphone_curve(self.path)
        for raw in (b"\xff\n20 0\n20000 0", b"1 0\n15 2", b"* ADAM Controller: {}\n20 0\n20000 0"):
            with self.assertRaises(ValueError):
                self.path.write_bytes(raw)
                microphone_curve(self.path)

    def test_offline_copy_preserves_quality_and_only_corrects_overlap(self):
        original = Curve(
            "Capture",
            [20, 100, 1000, 10000, 20000],
            [0] * 5,
            [0, 1, 2, 3, 4],
            simulated=True,
            warnings=("Clipping",),
            clear_takes=1,
        )
        copied = corrected_copy(original, ([100, 10000], [-3, 1]))
        np.testing.assert_allclose(copied.db, [-3, -1, 1])
        np.testing.assert_array_equal(copied.phase, [1, 2, 3])
        self.assertEqual(copied.clear_takes, 1)
        self.assertTrue(copied.simulated and copied.corrected)
        self.assertFalse(original.corrected)
        np.testing.assert_array_equal(original.db, [0] * 5)
        with self.assertRaisesRegex(ValueError, "flagged"):
            copied.require_eq_input()
        with self.assertRaisesRegex(ValueError, "already"):
            corrected_copy(copied, ([100, 10000], [-3, 1]))
        with self.assertRaisesRegex(ValueError, "cover"):
            corrected_copy(original, ([50, 200], [-3, 1]))

    def test_confidence_is_based_on_evidence(self):
        for args, title in (
            ((False, False, False, 0), "Unknown"),
            ((False, False, True, 1), "Single"),
            ((False, False, False, 2), "Limited"),
            ((False, False, True, 2), "Repeatable"),
            ((True, False, True, 2), "Demo"),
            ((False, True, True, 3), "Check"),
        ):
            self.assertEqual(confidence(*args)[0], title)


class DemoHandoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module in ("audioio", "audioui"):
            spy = self.enterContext(
                patch("adamcontroller." + module + ".audio_api", side_effect=AssertionError)
            )
            self.addCleanup(spy.assert_not_called)
        self.window = Calibration()
        self.addCleanup(self.window.deleteLater)
        self.room, self.studio = self.window.room, self.window.studio
        self.window.tabs.setCurrentIndex(1)

    def simulate(self, side="Left"):
        room = self.room
        room.side.setCurrentText(side)
        room.measure.click()
        self.assertFalse(room.review_eq.isEnabled())
        until = time.monotonic() + 10
        while room.job is not None and time.monotonic() < until:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertIsNone(room.job)
        return room.history[-1]

    def test_save_and_export_preserve_warning_without_leaking_filename(self):
        studio = self.studio
        studio.example()
        studio.curves[0] = replace(studio.curves[0], corrected=True)
        studio.curves[1] = replace(studio.curves[1], warnings=("Clipping",), position="Desk")
        studio.mode.setCurrentText(COMPARE)
        warning = "Mixed mic correction"
        self.assertIn(warning, studio.notice.text())
        self.assertIn("Flagged recording", studio.notice.text())
        self.assertIn("Different speakers or positions", studio.notice.text())
        private = "private-session-" + "x" * 92
        for kind, suffix in (("project", "adamproj"), ("report", "html"), ("csv", "csv")):
            dest = self.folder / f"{private}.{suffix}"
            action = studio.save_project if kind == "project" else studio.export_actions[kind]
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(dest), "")):
                action.trigger()
            self.assertTrue(dest.is_file())
            self.assertFalse(studio.dirty)
            self.assertEqual(studio.notice.text().count(warning), 1)
            self.assertIn(f"Saved {kind} to {dest.name}", studio.notice.text())
        report = (self.folder / f"{private}.html").read_text(encoding="utf-8")
        self.assertIn(warning, report)
        self.assertNotIn("private-session", report)
        studio.mode.setCurrentText(PLAN)
        self.assertNotIn(warning, studio.notice.text())
        self.assertNotIn(warning, studio.export_text("report"))

    def test_demo_to_conservative_preview_to_corrected_project(self):
        room, studio = self.room, self.studio
        self.simulate()
        self.simulate()
        self.assertIn("Demo", room.confidence.text())
        room.repeat.setCurrentIndex(1)
        self.assertFalse(room.review_eq.isEnabled())
        room.repeat.setCurrentIndex(0)
        room.review_eq.click()
        self.assertEqual(self.window.tabs.currentIndex(), 2)
        self.assertEqual(studio.settings().mode, PLAN)
        self.assertEqual(studio.settings().max_cut, 3)
        self.assertEqual(studio.settings().max_filters, 1)
        self.assertEqual(len(studio.result.filters), 1)
        self.assertEqual(studio.metric_value.text(), "2.805 → 2.796 dB")
        self.assertIn("0.009 dB", studio.side_note.text())
        self.assertIn("Skip EQ", studio.side_note.text())
        self.assertIn("Simulation only", studio.side_note.text())
        before = studio.curves[0]
        self.assertEqual(before.clear_takes, 2)
        self.assertTrue(studio.export_text("eq").startswith("# Simulation"))
        path = self.folder / "private-mic-serial.cal"
        path.write_text("20 2\n20000 2")
        with (
            patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")),
            patch.object(
                QMessageBox, "question", side_effect=[QMessageBox.Cancel, QMessageBox.Yes]
            ),
        ):
            action = studio.mic_file.menu().actions()[0]
            action.trigger()
            self.assertEqual(len(studio.curves), 1)
            action.trigger()
            self.assertEqual(len(studio.curves), 2)
            action.trigger()
        self.assertIs(studio.curves[0], before)
        self.assertFalse(studio.mic_file.isEnabled())
        np.testing.assert_allclose(studio.curves[1].db, before.db - 2)
        self.assertIn("Demo", studio.confidence.text())
        studio.mode.setCurrentText(COMPARE)
        self.assertAlmostEqual(studio.result.rms, 2)
        self.assertIn("Mixed mic correction", studio.notice.text())
        self.assertIn("Mixed mic correction", studio.export_text("report"))
        row = next(csv.DictReader(studio.export_text("csv").splitlines()))
        self.assertEqual(row["before_mic_corrected"], "True")
        self.assertEqual(row["after_mic_corrected"], "False")
        raw = studio.export_text("project")
        self.assertNotIn(path.name, raw)
        project = self.folder / "demo.adamproj"
        project.write_text(raw)
        curves, _, _ = read_project(project)
        self.assertEqual(curves[1].clear_takes, 2)
        self.assertTrue(curves[1].corrected and curves[1].simulated)
        project.write_text(json.dumps(dict(json.loads(raw), clear_takes=[True, 2])))
        with self.assertRaises(ValueError):
            read_project(project)

    def test_unstable_and_combined_excluded_from_plans(self):
        room = self.room
        a = self.simulate()
        b = self.simulate()
        room.history[0] = replace(
            a, reading=replace(a.reading, level_dbfs=a.reading.level_dbfs + 2)
        )
        room._refresh()
        self.assertFalse(room.review_eq.isEnabled())
        self.assertIn("Check", room.confidence.text())
        other = replace(b, position="20 cm back")
        copies = from_takes([b, other], True, history=[*room.history, other])
        self.assertEqual(len(copies), 2)
        self.assertTrue(copies[0].warnings)
        self.assertFalse(b.reading.warnings)
        for ext in ("json", "csv"):
            path = self.folder / ("room." + ext)
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                room._save(ext)
            self.assertTrue(load_curves(path)[0].warnings)
        self.simulate("Both")
        self.assertFalse(room.review_eq.isEnabled())
        self.window.tabs.setCurrentIndex(2)
        self.studio.use_room.click()
        self.assertIsNone(self.studio.result)
        self.assertFalse(self.studio.export_actions["eq"].isEnabled())

    def test_large_compensation_needs_consent_and_keeps_prior_curve_on_cancel(self):
        meter = self.window.meter
        meter.reset_source(48000, "offline fixture", False)
        path = self.folder / "mic.csv"
        path.write_text("20 2\n20000 -2")
        with (
            patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")),
            patch.object(
                QMessageBox, "question", side_effect=[QMessageBox.Cancel, QMessageBox.Yes]
            ),
        ):
            meter._import(False)
            original = meter.correction
            self.assertIn("2 points", meter.file.toolTip())
            path.write_text("100 13\n1000 -13")
            meter._import(True)
            self.assertIs(meter.correction, original)
            meter._import(True)
            np.testing.assert_array_equal(meter.correction[1], [-13, 13])
            self.assertIn("end values", meter.guidance.text())

    def test_preview_one_cut_recalculates_and_invalid_mic_file_keeps_result(self):
        self.window.tabs.setCurrentIndex(2)
        studio = self.studio
        studio.example_button.click()
        self.assertGreater(len(studio.result.filters), 1)
        self.assertFalse(studio.single_cut.isHidden())
        studio.single_cut.click()
        self.assertEqual(len(studio.result.filters), 1)
        self.assertLess(studio.result.rms_after, studio.result.rms_before)
        result = studio.result
        path = self.folder / "broken.cal"
        path.write_text("20 1\n20 nan")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            studio.mic_file.menu().actions()[1].trigger()
        self.assertIs(studio.result, result)
        self.assertIn("line 2", studio.notice.text())
