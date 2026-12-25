import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.acoustics import analyze, simulate
from adamcontroller.placement import Plan
from adamcontroller.roomreport import Take
from adamcontroller.roomreview import decay_fits, rank_mains, session_rows
from adamcontroller.roomreviewui import RoomReview
from adamcontroller.roomsession import Session, pack_take, session_bytes
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window


class RoomReviewTests(unittest.TestCase):
    def test_fit_matrix(self):
        t = np.arange(501)
        for expected in np.arange(150, 750, 5):
            y = -60 * t / expected
            for item in decay_fits(t, y):
                self.assertAlmostEqual(item.milliseconds, expected, delta=1)
                self.assertAlmostEqual(item.quality, 1)
        y = -0.07 * t
        self.assertIsNone(decay_fits(t, y)[2].milliseconds)
        self.assertIsNotNone(decay_fits(t, y)[1].milliseconds)
        self.assertTrue(
            all(item.milliseconds is None for item in decay_fits(t, y, warnings=("warning",)))
        )

    def test_reject_discontinuities_and_bad_data(self):
        t = np.arange(501)
        for y in (np.zeros_like(t), np.where(t == 0, 0, -90)):
            self.assertTrue(all(f.milliseconds is None for f in decay_fits(t, y)))
        for y in (t, t[:-1], np.full(501, np.nan)):
            with self.assertRaises(ValueError):
                decay_fits(t, y)
        self.assertIsNone(decay_fits(t, -60 * (t / 500) ** 3)[0].milliseconds)

    def test_signal_quality_is_checked_even_without_warning_text(self):
        r = replace(analyze(simulate()), warnings=(), decay_db=-0.12 * np.arange(501))
        for field, bad in (("snr_db", 7), ("peak_dbfs", 0), ("clock_ppm", -501)):
            take = Take("Seat", "Pure", -36, False, replace(r, **{field: bad}))
            rows = tuple(session_rows(Session((take,), True, 0)))
            self.assertEqual([row[2] for row in rows], ["—"] * 3)

    def test_alternatives(self):
        base, *options = rank_mains(Plan())
        self.assertEqual(base.plan, Plan())
        self.assertLessEqual(len(options), 24)
        self.assertGreater(len(options), 2)
        self.assertLess(options[0].worst, base.worst)
        self.assertEqual([c.worst for c in options], sorted(c.worst for c in options))
        for c in options:
            self.assertEqual(c.plan.seat, base.plan.seat)
            self.assertAlmostEqual(c.spread[1], c.spread[2])
            self.assertLessEqual(c.skew_ms, 0.15)
            self.assertLessEqual(abs(c.angle - 60), 10)
            self.assertLessEqual(abs(c.plan.front - base.plan.front), 0.201)
        self.assertTrue(all(c.plan.sub for c in rank_mains(Plan(sub=True))))
        for plan in (Plan(seat_y=0.05), Plan(seat_x=0.1), Plan(left=1.9, right=1.9)):
            with self.assertRaises(ValueError):
                rank_mains(plan)

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def dialog(self, plan=Plan(), demo=True):
        view = RoomReview(None, plan, demo)
        self.addCleanup(dispose_window, view)
        view.setStyleSheet(STYLE)
        view.resize(740, 480)
        view.show()
        self.app.processEvents()
        return view

    def test_invalid_plan_does_not_disable_review(self):
        view = self.dialog(None, False)
        self.assertFalse(view.use.isEnabled())
        self.assertFalse(view.export.isEnabled())
        view.tabs.setCurrentIndex(1)
        view.show_example()
        self.assertEqual(view.readings, ())

    def test_preview_preserves_source(self):
        view = self.dialog()
        view.positions.setCurrentCell(0, 0)
        self.assertFalse(view.use.isEnabled())
        view.positions.setCurrentCell(2, 0)
        self.assertTrue(view.use.isEnabled())
        view.use.click()
        self.assertEqual(view.choice, view.candidates[2].plan)
        self.assertEqual(view.candidates[0].plan, Plan())

    def test_saved_session_and_failed_replacement(self):
        view = self.dialog()
        view.tabs.setCurrentIndex(1)
        view.example.click()
        self.assertEqual(view.decay.item(1, 2).text(), "420.0")
        reading = analyze(simulate())
        take = Take("Seat", "Pure", -36, False, replace(reading, decay_db=-0.12 * np.arange(501)))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "capture.adamroom"
            path.write_bytes(session_bytes([pack_take(take)], True, 0))
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                view.open_session()
                self.assertEqual(view.decay.item(1, 2).text(), "500.0")
                path.write_bytes(b"broken")
                view.open_session()
                self.assertIn("kept", view.notice.text())
                self.assertEqual(view.decay.item(1, 2).text(), "500.0")
            with patch("adamcontroller.roomreviewui.save_text") as output:
                view.save()
                report = output.call_args.args[2]
                self.assertIn("Simulated session", report)
                self.assertNotIn(str(path), report)
                self.assertIn("500.0", report)
