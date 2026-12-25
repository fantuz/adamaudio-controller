"""Offline checks for labeled surveys, evidence gates and portable reports."""

import csv
import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller import survey
from adamcontroller.survey_signal import BANDS, WARNINGS
from adamcontroller.surveymap import SurveyMap
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window


def take(db=0, stage="Before", mode="Guided", **changes):
    data = dict(
        mode=mode,
        side="Left",
        zone=survey.LOCATIONS[mode][0],
        stage=stage,
        origin="Phone",
        rate=48000,
        processing="off",
        levels=[db] * len(BANDS),
        spread=[1 if mode == "Roaming" else 0] * len(BANDS),
        drift=55,
        snr=35,
        peak=-12,
        step_error=None if mode == "Guided" else 0.01,
        warnings=[],
    )
    return data | changes


def band(rows):
    # The last take may belong to an earlier group if a Check was added mid-session.
    return next(
        p["bands"][0]
        for p in survey.summary(rows)["locations"]
        if survey.profile(p) == survey.profile(rows[-1]) and p["zone"] == rows[-1]["zone"]
    )


class SurveyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_energy_average_repeat_span_and_independent_checks(self):
        rows = [
            take(mode="Check"),
            take(),
            take(1),
            take(mode="Check", stage="After"),
            take(-3, "After"),
            take(-2, "After"),
        ]
        data = band(rows)
        self.assertAlmostEqual(
            data["before"]["level_db"], 10 * math.log10((1 + 10**0.1) / 2), places=10
        )
        self.assertEqual(data["before"]["span_db"], 1)
        self.assertAlmostEqual(data["change_db"], -3, places=10)
        self.assertIsNone(data["before"]["spread_db"])
        self.assertEqual(data["confidence"], "Repeatable")
        for missing in (0, 3):
            with self.subTest(missing=missing):
                copy = rows.copy()
                del copy[missing]
                self.assertEqual(band(copy)["confidence"], "Indicative")
        # A later microphone check cannot upgrade earlier captures.
        self.assertEqual(band([rows[1], rows[0], *rows[2:]])["confidence"], "Indicative")

    def test_profiles_cannot_be_cross_paired_or_relabelled_demo(self):
        for changes in (
            {"side": "Right"},
            {"mode": "Roaming"},
            {"origin": "File"},
            {"rate": 44100},
            {"processing": "unknown"},
            {"zone": survey.GUIDED[2]},
        ):
            with self.subTest(changes=changes):
                rows = [take(), take(-2, "After", **changes)]
                points = survey.summary(rows)["locations"]
                self.assertEqual(len(points), 2)
                self.assertTrue(all(p["bands"][0]["change_db"] is None for p in points))
        with self.assertRaises(ValueError):
            survey.summary([take(), take(origin="Demo")])

    def test_duplicate_and_disagreeing_repeats(self):
        original = take()
        rows = [take(mode="Check"), original, original.copy()]
        result = survey.summary(rows)["locations"][-1]
        self.assertEqual(result["before"]["count"], 2)
        self.assertEqual(result["before"]["distinct"], 1)
        self.assertEqual(band(rows)["confidence"], "Indicative")
        shared = band(rows + [take(stage="After")])
        self.assertIsNone(shared["change_db"])
        self.assertEqual(shared["confidence"], "Withheld")
        varying = take()
        varying["levels"][0] = 1.01
        bands = survey.summary([take(), varying, take(-1, "After")])["locations"][0]["bands"]
        self.assertEqual(bands[0]["confidence"], "Withheld")
        self.assertIsNone(bands[0]["change_db"])
        self.assertAlmostEqual(bands[1]["change_db"], -1)

    def test_spread_and_unqualified_before_after(self):
        rows = [
            take(mode="Roaming", processing="unknown", warnings=["Voice processing is unknown."]),
            take(0.4, mode="Roaming", processing="unknown", spread=[3.5] * len(BANDS)),
            take(-1, mode="Roaming", stage="After", processing="unknown"),
        ]
        data = band(rows)
        self.assertEqual(data["before"]["spread_db"], 3.5)
        self.assertEqual(data["after"]["spread_db"], 1)
        self.assertEqual(data["confidence"], "Indicative")
        self.assertLess(data["change_db"], -1)

    def test_position_offsets_require_independent_matched_reference(self):
        for mode, point in (("Guided", "20 cm back"), ("Roaming", "Rear right")):
            with self.subTest(mode=mode):
                ref = take(-2, mode=mode)
                here = take(-5, mode=mode, zone=point)
                for mismatch in ({"side": "Right"}, {"stage": "After"}, {"rate": 44100}):
                    data = band([ref | mismatch, here])
                    self.assertNotIn("offset_db", data["before"])
                for unreliable in (ref | {"peak": 0}, here | {"zone": ref["zone"]}):
                    data = band([unreliable, here])
                    self.assertIsNone(data["before"]["offset_db"])
                    self.assertEqual(data["before"]["offset_confidence"], "Withheld")
                data = band([ref, here])
                self.assertAlmostEqual(data["before"]["offset_db"], -3)
                self.assertEqual(data["before"]["offset_confidence"], "Indicative")
                complete = [
                    take(mode="Check"),
                    here,
                    take(-4.5, mode=mode, zone=point),
                    ref,
                    take(-1.5, mode=mode),
                ]
                # The anchor can arrive last. It is still the only valid reference.
                data = survey.summary(complete)["locations"][1]["bands"][0]
                self.assertAlmostEqual(data["before"]["offset_db"], -3)
                self.assertEqual(data["before"]["offset_confidence"], "Repeatable")
        survey.save(self.root / "offsets.csv", complete)
        with (self.root / "offsets.csv").open(encoding="utf-8", newline="") as f:
            first = next(r for r in csv.DictReader(f) if r["zone"] == point)
            self.assertEqual(first["reference_zone"], "Listening area")
            self.assertEqual(first["before_offset_confidence"], "Repeatable")
            self.assertAlmostEqual(float(first["before_offset_db"]), -3)

    def test_withhold_for_flags_processing_numeric_failures_and_failed_check(self):
        for changes in (
            {"snr": 19.99},
            {"peak": 0},
            {"drift": -500.1},
            {"step_error": 0.51},
            {"processing": "on"},
            {"warnings": [WARNINGS[-1]]},
        ):
            with self.subTest(changes=changes):
                before = take(mode="Roaming", **changes)
                after = take(-2, stage="After", mode="Roaming", processing=before["processing"])
                data = band([before, after])
                self.assertIsNone(data["change_db"])
                self.assertEqual(data["confidence"], "Withheld")
        failed = take(mode="Check", step_error=-0.6)
        self.assertEqual(band([failed, take(), take(-1, "After")])["confidence"], "Withheld")
        self.assertEqual(band([failed, take(mode="Check"), take()])["confidence"], "Indicative")

    def test_validate_no_paths_unknown_fields_nonfinite_or_invalid_shape(self):
        for changes in (
            {"mode": []},
            {"rate": 48000.0},
            {"zone": "secret.wav"},
            {"origin": "unknown"},
            {"levels": [0] * 3},
            {"warnings": ["private/path"]},
            {"warnings": [WARNINGS[0], WARNINGS[0]]},
            {"warnings": [[]]},
            {"warnings": [None]},
            {"warnings": ["Voice processing is unknown."], "processing": "off"},
            {"warnings": ["Voice processing is active."], "processing": "unknown"},
            {"raw": "samples"},
            {"levels": [math.inf] * len(BANDS)},
            {"spread": [0.2] * len(BANDS)},
            {"drift": math.nan},
            {"peak": 0.1},
            {"snr": True},
            {"step_error": 2},
            {"mode": "Check", "step_error": None},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                survey.validate([take() | changes])
        with self.assertRaises(ValueError):
            survey.validate([take()] * (survey.MAX_ROWS + 1))
        self.assertFalse(survey.summary([])["locations"])

    def test_survey_roundtrip_checksum_and_size_bound(self):
        path = self.root / "audit.json"
        rows = [take(-2, mode="Roaming", origin="Demo"), take(1, mode="Check", origin="Demo")]
        survey.save(path, rows)
        self.assertEqual(survey.load(path), rows)
        obj = json.loads(path.read_bytes())
        self.assertEqual(set(obj), {"format", "schema", "checksum", "rows"})
        for r in obj["rows"]:
            r["origin"] = "Phone"
        for corrupt in (
            json.dumps(obj).encode(),
            b"{",
            b"x" * (survey.MAX_BYTES + 1),
            b'{"schema":1,"schema":2}',
            b"[" * 3000,
        ):
            with self.subTest(size=len(corrupt)), self.assertRaises(ValueError):
                path.write_bytes(corrupt)
                survey.load(path)

    def test_html_take_counts_and_rounded_zero(self):
        row = take(mode="Check", step_error=-0.004, drift=-0.4)
        for count, label in ((1, "1 take"), (2, "2 takes")):
            target = self.root / f"report-{count}.html"
            survey.save(target, [row] * count)
            html = target.read_text("utf-8")
            for expected in (
                f"RECORDED · {label}</strong>",
                f"Before · {label} · 1 distinct",
                "Drift 0 ppm · Step error +0.00 dB",
            ):
                with self.subTest(count=count, expected=expected):
                    self.assertTrue(expected in html, expected)

    def test_exports_retain_status_and_preserve_files(self):
        rows = [
            take(origin="Demo"),
            take(2, stage="After", origin="Demo"),
            take(side="Right", origin="Demo", drift=501),
            take(2, stage="After", side="Right", origin="Demo"),
        ]
        for ext in ("csv", "html", "json"):
            path = self.root / ("compare." + ext)
            survey.save(path, rows)
            original = path.read_bytes()
            with self.assertRaises(ValueError):
                survey.save(path, [take()])
            self.assertEqual(path.read_bytes(), original)
        html = (self.root / "compare.html").read_text(encoding="utf-8")
        for word in ("SIMULATED", "After", "Indicative", "Withheld", "default-src 'none'"):
            self.assertIn(word, html)
        for word in ("<script", "https:", "src=", str(self.root)):
            self.assertNotIn(word, html)
        with (self.root / "compare.csv").open(encoding="utf-8", newline="") as f:
            data = list(csv.DictReader(f))
        self.assertEqual(len(data), len(BANDS) * 2)
        self.assertAlmostEqual(float(data[0]["change_db"]), 2)
        self.assertEqual(data[-1]["confidence"], "Withheld")
        self.assertEqual(data[-1]["change_db"], "")
        self.assertIn("timing", data[-1]["flags"])
        for path in (
            "//server/share/report.json",
            self.root / "export.txt",
            self.root / "a.json:stream",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                survey.save(path, rows)


class SurveyMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        server = self.enterContext(patch("socket.socket", side_effect=AssertionError("network")))
        self.addCleanup(server.assert_not_called)
        self.map = SurveyMap()
        self.addCleanup(dispose_window, self.map)
        self.map.setStyleSheet(STYLE)
        self.map.resize(880, 490)
        self.map.show()
        self.app.processEvents()

    def test_five_positions_map_change_and_unchanged_on_error(self):
        w = self.map
        self.assertFalse(w.history.isEnabled())
        rows = [take(0.25 * i, zone=z) for i, z in enumerate(survey.GUIDED)]
        rows.append(take(-2, "After"))
        w.set_rows(rows)
        w.view.setCurrentText("Before")
        self.app.processEvents()
        self.assertEqual(len(w.plot.cells), 5)
        self.assertAlmostEqual(w.plot.cells["20 cm left"], 0.25)
        pos = w.plot._rectangles()["20 cm back"].center().toPoint()
        QTest.mouseClick(w.plot, Qt.LeftButton, pos=pos)
        self.assertIn("20 cm back", w.detail.text())
        self.assertIn("+1.0 dB vs Seat (Indicative)", w.legend.text())
        w.view.setCurrentText("Change")
        self.assertEqual(list(w.plot.cells), ["Seat"])
        self.assertAlmostEqual(w.plot.cells["Seat"], -2)
        state = w.report
        rows[0]["levels"].pop()
        with self.assertRaises(ValueError):
            w.set_rows(rows)
        self.assertIs(w.report, state)
        self.assertEqual(len(w.rows[0]["levels"]), len(BANDS))
        w.set_rows(rows[1:-1])
        self.assertIsNone(w.plot.reference)
        self.assertIn("Offsets withheld", w.legend.text())

    def test_takes_use_active_group_count_and_hide_negative_zero(self):
        w = self.map
        rows = [take(), take(mode="Check", step_error=-0.004, drift=-0.4)]
        w.set_rows(rows)
        w.history.click()
        self.assertEqual(w.grid.item(0, 7).text(), "0")
        self.assertEqual(w.grid.item(0, 8).text(), "+0.0")
        self.assertEqual(w.caption.text(), "1 take · Voice processing off")
        w.set_rows([*rows, take(mode="Check", step_error=-0.06, drift=-0.6)])
        self.assertEqual(w.caption.text(), "2 takes · Voice processing off")
        self.assertEqual(w.grid.item(1, 7).text(), "-1")
        self.assertEqual(w.grid.item(1, 8).text(), "-0.1")

    def test_spread_holds_and_take_history(self):
        w = self.map
        rows = [take(mode="Check"), take(mode="Roaming"), take(mode="Roaming", zone="Room", peak=0)]
        w.set_rows(rows)
        w.view.setCurrentText("Before spread")
        w.band.setCurrentIndex(len(BANDS) - 1)
        self.app.processEvents()
        self.assertEqual(w.plot.cells, {"Listening area": 1.0, "Room": None})
        self.assertIn("percentile", w.legend.text())
        self.assertFalse(w.grab().isNull())
        w.history.click()
        self.assertTrue(w.plot.isHidden())
        self.assertEqual(w.grid.rowCount(), 2)
        w.grid.setCurrentCell(1, 0)
        self.assertIn("Clipping", w.detail.text())
        w.group.setCurrentIndex(0)
        self.assertEqual(w.grid.rowCount(), 1)
        w.history.click()
        self.assertEqual(list(w.plot.cells), ["Seat"])
        w.history.click()
        w.set_rows([])
        self.assertFalse(w.band.isEnabled())
        self.assertFalse(w.detail.text())
        self.assertFalse(w.history.isChecked())
        w.set_rows(rows)
        self.assertFalse(w.plot.isHidden())
