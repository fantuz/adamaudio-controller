"""Synthetic comparisons, exports and offscreen inspection. No live paths."""

import csv
import io
import json
import os
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from adamcontroller.balance import analyze, example, example_after
from adamcontroller.balanceplot import BalancePlot
from adamcontroller.balancereport import csv_report, html_report, save_report
from tests.qt_helpers import dispose_window, press_focused


class BalanceReports(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.report = analyze(example(), example_after())

    def test_exports_match_engine_and_distinguish_predictions(self):
        original = deepcopy(self.report)
        for ext in ("csv", "json", "html"):
            save_report(self.report, self.root / ("balance." + ext))
        self.assertEqual(self.report, original)
        self.assertEqual(json.loads((self.root / "balance.json").read_bytes()), original)
        with (self.root / "balance.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 12)
        self.assertEqual([r["band"] for r in rows[:4]], ["Overall", "Bass", "Midrange", "Treble"])
        for row in rows[:4]:
            self.assertEqual(row["seat"], "Seat")
            for key, expected in (
                ("left_minus_right_db", 1.5),
                ("predicted_db", 0.5),
                ("actual_db", 0.4),
                ("left_cut_db", -1),
            ):
                self.assertAlmostEqual(float(row[key]), expected)
        html = (self.root / "balance.html").read_text(encoding="utf-8")
        self.assertIn("SIMULATED", html)
        self.assertIn("Suggested Left trim -1.00 dB", html)
        self.assertIn("Follow-up +0.40 dB", html)
        self.assertIn("Predicted +0.50 dB", html)
        self.assertNotIn("Demo L", html)

    def test_offline_interaction_uses_native_controls(self):
        html = html_report(self.report)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("<script", html)
        self.assertNotIn("https:", html)
        self.assertNotIn("src=", html)
        for i, seat in enumerate(self.report["seats"]):
            self.assertIn(f"#s{i}:checked ~ section:not(#panel{i})", html)
            self.assertIn(f'<label for="s{i}">{seat["seat"]}</label>', html)
        for key in ("actual", "plan"):
            self.assertIn(f'id="{key}" checked', html)
            self.assertIn(f"#{key}:not(:checked)", html)

    def test_withheld_trim_omits_predictions(self):
        data = analyze([replace(example()[0], snr_db=9.0)])
        self.assertTrue(data["blocked"])
        html = html_report(data)
        self.assertIn("Trim withheld", html)
        self.assertNotIn('id="plan" checked', html)
        self.assertNotIn('id="actual" checked', html)
        rows = list(csv.DictReader(io.StringIO(csv_report(data))))
        for row in rows:
            self.assertEqual(row["blocked"], data["blocked"])
            for k in ("predicted_db", "actual_db", "left_cut_db", "right_cut_db"):
                self.assertEqual(row[k], "")
        save_report(data, self.root / "hold.html")

    def test_existing_files_and_invalid_locations_survive(self):
        for ext in ("CSV", "json", "html"):
            dest = self.root / ("test." + ext)
            dest.write_bytes(b"original")
            with self.assertRaises(ValueError):
                save_report(self.report, dest)
            self.assertEqual(dest.read_bytes(), b"original")
        for path in (
            self.root / "out.txt",
            "//server/share/report.html",
            r"\\server\share\report.json",
        ):
            with self.assertRaises(ValueError):
                save_report(self.report, path)
        self.assertFalse((self.root / "out.txt").exists())

    def test_private_fields_and_invalid_values_are_rejected_before_opening(self):
        row = self.report["seats"][0]
        for where, field, value in (
            (row, "seat", "private"),
            (row["bands"][1], "gap_db", float("nan")),
            (row["bands"][0], "source", "private"),
            (self.report, "notes", "private"),
            (self.report, "warnings", ["private"]),
        ):
            with self.subTest(field=field):
                original = where.get(field)
                where[field] = value
                dest = self.root / "balance.json"
                with self.assertRaises(ValueError):
                    save_report(self.report, dest)
                self.assertFalse(dest.exists())
                if original is None:
                    del where[field]
                else:
                    where[field] = original

    def test_formatters_escape_user_text(self):
        self.report["warnings"] = [" =1+2<script>"]
        self.assertIn("&lt;script&gt;", html_report(self.report))
        rows = list(csv.DictReader(io.StringIO(csv_report(self.report))))
        self.assertTrue(rows[0]["warnings"].startswith("' "))


class BalancePlotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_pointer_inspection_at_maximum_seat_count(self):
        data = analyze(example())
        data["seats"] = [dict(data["seats"][0], seat=f"Seat {i}") for i in range(1, 13)]
        plot = BalancePlot()
        self.addCleanup(dispose_window, plot)
        plot.set_report(data)
        plot.resize(plot.minimumSize())
        plot.show()
        self.app.processEvents()
        width, height = plot._grid()
        self.assertGreaterEqual(height, 16)
        point = QPointF(90 + 2.5 * width, 43 + 11.5 * height)
        event = QMouseEvent(QEvent.MouseMove, point, point, Qt.NoButton, Qt.NoButton, Qt.NoModifier)
        self.app.sendEvent(plot, event)
        self.assertIn("Seat 12, Treble", plot.accessibleDescription())
        self.assertIn("Follow-up —", plot.accessibleDescription())
        self.assertFalse(plot.grab().isNull())

    def test_keyboard_navigation_filter_and_reset(self):
        data = analyze(example(), example_after())
        plot = BalancePlot()
        self.addCleanup(dispose_window, plot)
        plot.resize(580, 210)
        plot.set_report(data)
        plot.show()
        plot.activateWindow()
        plot.setFocus()
        self.app.processEvents()
        self.assertIs(self.app.focusWidget(), plot)
        before = plot.grab().toImage()
        self.assertIn("Bass", plot.accessibleDescription())
        self.assertIn("Follow-up +0.40", plot.accessibleDescription())
        press_focused(Qt.Key_Right)
        self.assertIn("Midrange", plot.accessibleDescription())
        press_focused(Qt.Key_Down)
        self.assertIn("20 cm left", plot.accessibleDescription())
        self.assertNotEqual(before, plot.grab().toImage())
        limit = plot.limit
        plot.set_report(data, "20 cm right")
        self.assertEqual(plot.limit, limit)
        self.assertEqual(plot.columns, ("20 cm right",))
        self.assertIn("Predicted -0.50", plot.accessibleDescription())
        plot.resize(340, 190)
        image = plot.grab().toImage()
        self.assertFalse(image.isNull())
        self.assertEqual(image, plot.grab().toImage())
        plot.set_report(None)
        self.assertEqual(plot.rows, [])
        self.assertNotEqual(image, plot.grab().toImage())
