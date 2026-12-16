"""Phase 1, D3 and E3. Run the real dialog with its silent simulation and local files."""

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

from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog

from adamcontroller.calibration import Calibration
from adamcontroller.project import COMPARE
from adamcontroller.response import load_curves, rew_text


class DemoMeasurements(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module in ("audioio", "audioui"):
            driver = self.enterContext(
                patch(
                    f"adamcontroller.{module}.audio_api",
                    side_effect=AssertionError("Audio device access"),
                )
            )
            self.addCleanup(driver.assert_not_called)

    def dialog(self, page=0):
        window = Calibration()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        window.show()
        window.tabs.setCurrentIndex(page)
        self.app.processEvents()
        self.assertTrue(window.audio.simulated)
        self.assertFalse(window.audio.stream.running)
        return window

    def wait_for(self, ready):
        deadline = time.monotonic() + 10
        while not ready() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(ready(), "Timed out waiting for simulation or import")
        self.app.processEvents()

    def save(self, trigger, name):
        path = self.folder / name
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            trigger()
        self.assertTrue(path.is_file(), name)
        return path

    def load(self, studio, path, *, project=False):
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            if project:
                studio.projects.menu().actions()[0].trigger()
            else:
                studio.import_file.click()
        self.wait_for(lambda: studio.job is None)
        self.assertTrue(studio.curves, studio.notice.text())
        self.assertIn("SIMULATION", studio.badge.text())

    def test_d3_demo_step_sweeps_and_export(self):
        window = self.dialog()
        audio, meter = window.audio, window.meter
        self.assertEqual(meter.weight.currentText(), "Z")
        audio.start.click()
        self.assertTrue(audio.stream.running)
        self.wait_for(meter.saved["A"][0].isEnabled)
        meter.saved["A"][0].click()
        self.assertFalse(meter.saved["B"][0].isEnabled())
        audio.step.click()
        # Wait for fresh samples even if a busy runner delays the demo timer.
        self.wait_for(
            lambda: meter.saved["B"][0].isEnabled() and meter.meter.count - meter.last_a >= 12
        )
        meter.saved["B"][0].click()
        self.assertAlmostEqual(meter.captures["A"], -30, delta=0.01)
        self.assertAlmostEqual(meter.captures["B"], -30.5, delta=0.01)
        self.assertIn("-0.50 dB", meter.delta.text())
        audio.abort.click()
        self.assertFalse(audio.stream.running)
        self.assertFalse(meter.captures)
        self.assertEqual(meter.elapsed.text(), "Stopped")
        self.room_exports(window)

    def room_exports(self, window):
        window.tabs.setCurrentIndex(1)
        room = window.room
        key = ("Seat", "Untagged", "Left")
        for index, side in enumerate(("Left", "Right", "Both", "Left", "Left")):
            if index == 4:
                room.position.setCurrentText("20 cm left")
            room.side.setCurrentText(side)
            self.assertTrue(room.measure.isEnabled())
            room.measure.click()
            self.wait_for(lambda: room.job is None)
            self.assertEqual(len(room.takes), (1, 2, 3, 3, 4)[index], room.status.text())
            if index == 0:
                first = room.takes[key]
            if side == "Both":
                self.assertIsNone(room.takes["Seat", "Untagged", side].reading.delay_ms)
                self.assertEqual(room.fields["Arrival"].text(), "—")
            if index == 3:
                self.assertIsNot(first, room.takes[key])
        self.assertFalse(window.audio.stream.running)
        self.assertEqual([side for side, _, _, dashed in room.plot.traces if dashed], ["Left"])
        report = self.save(room.json.click, "room.json")
        table = self.save(room.csv.click, "room.csv")
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertIs(data["simulated"], True)
        self.assertEqual(len(data["measurements"]), 4)
        self.assertTrue(all(not m["warnings"] for m in data["measurements"]))
        for m in data["measurements"]:
            self.assertFalse({"audio", "recording", "samples", "raw", "capture"} & m.keys())
            self.assertTrue(all(len(v) < m["rate"] for v in m.values() if isinstance(v, list)))
        [avg] = data["averages"]
        self.assertEqual(avg["side"], "Left")
        self.assertCountEqual(avg["positions"], ["Seat", "20 cm left"])
        left = [t.reading.response_db for t in room.takes.values() if t.reading.side == "Left"]
        expected = 10 * np.log10((10 ** (left[0] / 10) + 10 ** (left[1] / 10)) / 2)
        np.testing.assert_allclose(avg["response_db"], expected, atol=1e-12)
        rows = list(csv.DictReader(table.read_text(encoding="utf-8").splitlines()))
        self.assertEqual(len(rows), 5 * len(expected))
        self.assertTrue(all(row["simulated"] == "True" and row["quality"] == "ok" for row in rows))
        self.assertEqual(sum(row["phase_deg"] == "" for row in rows), len(expected))
        self.assertEqual(
            set(rows[0]),
            set(
                "simulated tag position side rate_hz sweep_dbfs corrected quality frequency_hz response_db phase_deg".split()
            ),
        )
        window.close()
        return report, table, rows

    def test_e3_room_imports_project_and_quality_flags(self):
        report, table, rows = self.room_exports(self.dialog())
        originals = load_curves(report)
        for path, source, target in ((report, 4, "Flat"), (table, 0, "Bass lift")):
            with self.subTest(source=path.suffix):
                window = self.dialog(2)
                t = window.studio
                self.load(t, path)
                self.assertEqual(
                    [(c.side, c.position) for c in t.curves],
                    [
                        ("Left", "Seat"),
                        ("Right", "Seat"),
                        ("Both", "Seat"),
                        ("Left", "20 cm left"),
                        ("Left", "Average"),
                    ],
                )
                self.assertTrue(
                    all(c.simulated and not c.corrected and not c.warnings for c in t.curves)
                )
                self.assertIsNone(t.curves[-1].phase)
                for a, b in zip(originals, t.curves, strict=True):
                    np.testing.assert_array_equal(a.hz, b.hz)
                    np.testing.assert_array_equal(a.db, b.db)
                    np.testing.assert_array_equal(a.phase, b.phase)
                t.source.setCurrentIndex(source)
                t.target.setCurrentText(target)
                with patch.object(
                    QInputDialog, "getText", return_value=("Left <trace> & seat", True)
                ):
                    t.rename.trigger()
                saved, plan = t.settings(), t.result
                self.assertEqual((saved.source, saved.target), (source, target))
                self.assertIsNotNone(plan, t.notice.text())
                self.assertTrue(plan.filters)
                project = self.save(t.save_project.trigger, path.name + ".adamproj")
                self.assertFalse(t.dirty)
                window.close()

                window = self.dialog(2)
                t = window.studio
                self.load(t, project, project=True)
                self.assertEqual(t.settings(), saved)
                self.assertEqual(t.curves[source].name, "Left <trace> & seat")
                self.assertTrue(all(c.simulated and not c.warnings for c in t.curves))
                self.assertEqual(t.result.filters, plan.filters)
                np.testing.assert_array_equal(t.result.predicted, plan.predicted)
                exported = {
                    kind: self.save(t.export_actions[kind].trigger, path.name + ext)
                    for kind, ext in (("rew", ".txt"), ("csv", ".csv"), ("report", ".html"))
                }
                [curve] = load_curves(exported["rew"])
                self.assertTrue(curve.simulated)
                np.testing.assert_array_equal(curve.phase, originals[source].phase)
                np.testing.assert_array_equal(curve.db, originals[source].db)
                analysis = list(csv.DictReader(exported["csv"].read_text().splitlines()))
                np.testing.assert_allclose(
                    [float(r["predicted_db"]) for r in analysis], plan.predicted
                )
                html = exported["report"].read_text(encoding="utf-8")
                for token in (
                    "SIMULATION",
                    "Left &lt;trace&gt; &amp; seat",
                    "predicted",
                    "data:image/png",
                ):
                    self.assertIn(token, html)
                self.assertNotIn("<trace>", html)
                self.assertNotIn("https://", html)
                window.close()

        # Preserve the original exports. Mark one side in a separate fixture.
        flagged = self.folder / "flagged.csv"
        with flagged.open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=list(rows[0]))
            writer.writeheader()
            for row in rows:
                if row["side"] == "Right":
                    row["quality"] = "check"
                writer.writerow(row)
        t = self.dialog(2).studio
        self.load(t, flagged)
        self.assertEqual([c.side for c in t.curves if c.warnings], ["Right"])
        t.source.setCurrentIndex(1)
        self.assertIsNone(t.result)
        self.assertFalse(t.export_actions["eq"].isEnabled())
        t.source.setCurrentIndex(0)
        t.mode.setCurrentText(COMPARE)
        self.assertIsNotNone(t.result)
        self.assertIn("Flagged", t.notice.text())

    def test_e3_known_half_step_only_matches_when_requested(self):
        before = Path(__file__).resolve().parents[1] / "examples" / "response.txt"
        [original] = load_curves(before)
        after = self.folder / "after.txt"
        after.write_text(
            rew_text(replace(original, name="Half step down", db=original.db - 0.5)),
            encoding="utf-8",
        )
        t = self.dialog(2).studio
        self.load(t, before)
        self.load(t, after)
        self.assertEqual(len(t.curves), 2)
        self.assertEqual(t.settings().mode, COMPARE)
        self.assertFalse(t.match.isChecked())
        self.assertEqual(t.result.offset, 0)
        np.testing.assert_allclose(t.result.delta, -0.5, atol=1e-12)
        self.assertAlmostEqual(t.result.rms, 0.5)
        t.match.click()
        self.assertAlmostEqual(t.result.offset, 0.5)
        self.assertLess(t.result.peak, 1e-12)
        self.assertLess(t.result.rms, 1e-12)
        np.testing.assert_array_equal(t.curves[1].db, original.db - 0.5)
