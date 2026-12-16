"""Offline room workflow. No audio devices or network access."""

import csv
import io
import json
import os
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtWidgets import QApplication

from adamcontroller.acoustics import analyze, simulate
from adamcontroller.roomreport import (
    Take,
    averages,
    csv_report,
    json_report,
    placement_advice,
    stereo_advice,
)
from adamcontroller.roomui import VIEWS, RoomTab


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.left = Take("Seat", "UNR", -36, False, analyze(simulate()))
        cls.right = replace(cls.left, reading=analyze(simulate(side="Right"), side="Right"))

    def test_position_averages_are_power_means_isolated_by_setup(self):
        a = self.left
        b = replace(
            a,
            position="20 cm back",
            reading=replace(a.reading, response_db=a.reading.response_db + 6),
        )
        flagged = replace(
            a, position="20 cm forward", reading=replace(a.reading, warnings=("Clipping",))
        )
        other = replace(a, position="20 cm left")
        takes = [
            a,
            a,
            b,
            flagged,
            self.right,
            replace(other, sweep_dbfs=-40),
            replace(other, corrected=True),
            replace(other, tag="Pure"),
            replace(other, reading=replace(a.reading, rate=44100)),
        ]
        [curve] = list(averages(takes))
        self.assertEqual(curve["positions"], [a.position, b.position])
        self.assertEqual(curve["side"], "Left")
        np.testing.assert_allclose(
            curve["response_db"], a.reading.response_db + 10 * np.log10((1 + 10**0.6) / 2)
        )

    def test_alignment_is_conservative_and_checks_quality_first(self):
        a, b = self.left, self.right
        advice = stereo_advice(a, b)
        self.assertIn("reducing Left by 2.0 dB", advice)
        self.assertIn("0.75 ms earlier", advice)
        self.assertIn("same sweep", stereo_advice(a, replace(b, corrected=True)))
        self.assertIn(
            "centre seat",
            stereo_advice(replace(a, position="20 cm left"), replace(b, position="20 cm left")),
        )
        for changes, expected in (
            (dict(warnings=("Possible clipping.",)), "flagged"),
            (dict(level_dbfs=a.reading.level_dbfs + 8), "exceeds 6"),
            (dict(polarity=-a.reading.polarity), "polarities"),
            (dict(delay_ms=12.5), "exceeds 10"),
        ):
            result = stereo_advice(a, replace(b, reading=replace(b.reading, **changes)))
            self.assertIn(expected, result)
            self.assertNotIn("reducing", result)
        m = a.reading
        dip = np.where((m.frequency_hz > 70) & (m.frequency_hz < 90), -14.0, 0.0)
        self.assertIn("80 Hz", placement_advice(replace(m, response_db=dip)))
        self.assertIn("Peak", placement_advice(replace(m, response_db=-dip)))

    def test_json_and_csv_include_averages_and_flagged_results(self):
        bad = replace(self.right, reading=replace(self.right.reading, warnings=("Clipping",)))
        takes = [self.left, replace(self.left, position="20 cm right"), bad]
        doc = json.loads(json_report(iter(takes), True))
        self.assertTrue(doc["simulated"])
        self.assertEqual(len(doc["averages"]), 1)
        self.assertEqual(doc["measurements"][-1]["warnings"], ["Clipping"])
        self.assertEqual(
            doc["measurements"][0]["waterfall_db"], self.left.reading.waterfall_db.tolist()
        )
        rows = list(csv.DictReader(io.StringIO(csv_report(iter(takes), True))))
        self.assertEqual(len(rows), len(self.left.reading.frequency_hz) * 4)
        self.assertEqual(rows[-1]["position"], "Average")
        self.assertEqual(rows[-1]["phase_deg"], "")
        self.assertEqual(next(row for row in rows if row["side"] == "Right")["quality"], "check")


class RoomUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.room = RoomTab()
        self.addCleanup(self.room.close)
        self.addCleanup(self.room.stop)
        self.busy, self.requests = [], []
        self.room.busy_changed.connect(self.busy.append)
        self.room.requested.connect(self.requests.append)
        self.room.resize(900, 510)
        self.room.show()
        self.app.processEvents()

    def finish(self):
        deadline = time.monotonic() + 5
        while self.room.job is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.002)
        self.assertIsNone(self.room.job)
        self.assertTrue(self.room.measure.isEnabled())
        self.assertEqual(self.busy[-2:], [True, False])

    def test_silent_guided_session_and_all_charts(self):
        w = self.room
        self.assertFalse(w.csv.isEnabled())
        for side, pos in (("Left", 1), ("Left", 0), ("Right", 0), ("Both", 0)):
            w.position.setCurrentIndex(pos)
            w.side.setCurrentText(side)
            w.measure.click()
            self.assertFalse(w.measure.isEnabled())
            self.finish()
        self.assertFalse(self.requests)
        self.assertEqual(len(w.takes), 4)
        self.assertEqual(len(w.plot.traces), 4)
        self.assertIn("0.75 ms", w.guidance.text())
        self.assertEqual(w.fields["Arrival"].text(), "—")
        self.assertIn("dBFS", w.fields["Noise"].text())
        for view in VIEWS:
            w.view.setCurrentText(view)
            self.app.processEvents()
            w.plot.hover = w.plot.rect().center()
            self.assertFalse(w.grab().isNull())
            self.assertEqual(w.plot.heat is not None, view == "Waterfall")
        w.view.setCurrentText("Response")
        w.tag.setCurrentText("Pure")
        self.assertFalse(w.plot.traces)
        w.measure.click()
        self.finish()
        w.overlay.setCurrentText("Untagged")
        self.assertEqual(len(w.plot.traces), 2)
        self.assertIn("Untagged", w.axis.text())
        w.measure.click()
        self.finish()
        self.assertEqual(len(w.takes), 5)

    def test_live_request_needs_parent_capture_and_exports_only_derivatives(self):
        w = self.room
        w.reset_source(48000, "device-secret", False)
        w.side.setCurrentText("Right")
        w.measure.click()
        self.assertEqual(self.requests, ["Right"])
        self.assertIsNone(w.job)
        w.set_busy(True)
        self.assertFalse(w.tag.isEnabled())
        w.set_busy(False)
        samples = simulate(side="Right")
        w.accept_capture(samples, "Right", -36, ([20, 20000], [2, 2]))
        self.finish()
        [take] = w.takes.values()
        self.assertTrue(take.corrected)
        self.assertNotIn("Example", w.guidance.text())
        self.assertTrue(w.csv.isEnabled())
        with tempfile.TemporaryDirectory() as folder:
            for ext in ("json", "csv"):
                path = Path(folder) / f"room.{ext}"
                with patch(
                    "adamcontroller.roomui.QFileDialog.getSaveFileName",
                    return_value=(str(path), ""),
                ):
                    getattr(w, ext).click()
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("device-secret", text)
                self.assertNotIn("recording", text)
                self.assertIn("Right", text)
                if ext == "json":
                    self.assertFalse(json.loads(text)["simulated"])
        w.accept_capture(np.zeros(5), "Right", -36)
        self.finish()
        self.assertIn("recording", w.status.text())
        self.assertIs(next(iter(w.takes.values())), take)
        w.reset_source(48000, "device-secret", False)
        self.assertTrue(w.takes)
        w.reset_source(48000, "different-device", False)
        self.assertFalse(w.takes)
        self.assertFalse(w.plot.traces)
        self.assertFalse(w.json.isEnabled())

    def test_stop_ignores_late_analysis_even_when_a_new_job_exists(self):
        w = self.room
        with patch("adamcontroller.roomui.QThreadPool"):
            w.measure.click()
            first = w.job
            w.stop()
            self.assertEqual(self.busy, [True, False])
            w.measure.click()
            second = w.job
            w._complete(first, "late result")
            self.assertIs(w.job, second)
            self.assertNotIn("late result", w.status.text())
            w.reset_source(44100, "new", False)
            self.assertIsNone(w.job)
            self.assertEqual(self.busy, [True, False, True, False])
