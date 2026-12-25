import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller import networkhistory as nh
from adamcontroller.diagnosticdiff import parse
from adamcontroller.networkhealth import sample_health
from adamcontroller.networkhistoryui import History
from tests.qt_helpers import dispose_window


class Timeline(unittest.TestCase):
    def test_offline_slots_missing_samples_and_recovery(self):
        with patch("socket.socket", side_effect=AssertionError):
            entries = nh.rehearsal()
            self.assertEqual(nh.series(entries, nh.HEALTH, "Slot 2 · Read retries"), (0, 0, 1, 0))
            self.assertEqual(nh.series(entries, nh.LAN, "Endpoints"), (2, 2, 0, 2))
            self.assertEqual(nh.series(entries, nh.HEALTH, "Slot 1 · Timeouts"), (0,) * 4)
            current = sample_health().report()
            current["slots"][1].update(samples=0, median_ms=999)
            current["personal"] = "PRIVATE"
            entries = nh.append(entries, {nh.HEALTH: parse(current)})
            self.assertEqual(nh.series(entries, nh.HEALTH, "Slot 2 · Median (ms)")[-1], None)
            csv = nh.export(entries, simulated=True)
            self.assertNotIn("PRIVATE", csv)
            self.assertIn("Example,1,2,3,4,5", csv)
            self.assertIn("Endpoints,2,2,0,2,Unknown", csv)

    def test_identity_breaks_slot_trends(self):
        group = nh.rehearsal()[0]
        lan = parse(
            dict(search=None, connection={"outcome": "Failed", "checks": [{"status": "Mismatch"}]})
        )
        sessions = group, {**group, nh.LAN: lan}, group
        self.assertEqual(nh.series(sessions, nh.HEALTH, "Slot 1 · Median (ms)"), (4, None, 4))
        self.assertIn("Identity mismatches,0,1,0", nh.export(sessions))

    def test_incomplete_scans_are_gaps(self):
        empty = {"outcome": "No OCA advertisement observed", "endpoints": 0, "unresolved": 0}
        sessions = tuple(
            {nh.LAN: parse(dict(search=search, connection=None))}
            for search in (
                empty,
                dict(empty, limited=True),
                dict(empty, outcome="Search cancelled"),
                dict(empty, outcome="Search failed"),
            )
        )
        for key in ("Endpoints", "Unresolved"):
            self.assertEqual(nh.series(sessions, nh.LAN, key), (0, None, None, None))
        self.assertIn("Search failed", nh.export(sessions))

    def test_limits_mode_and_empty(self):
        group = nh.rehearsal()[0]
        h = (group,) * (nh.LIMIT - 1)
        self.assertEqual(len(nh.append(h, group)), nh.LIMIT)
        with self.assertRaises(ValueError):
            nh.append(h + (group,), group)
        with self.assertRaises(ValueError):
            nh.append(h, {nh.HEALTH: parse(dict(sample_health().report(), mode="LAN"))})
        with self.assertRaises(ValueError):
            nh.export(())
        with self.assertRaises(ValueError):
            nh.append((), {})

    def test_tab_leaves_full_history(self):
        app = QApplication.instance() or QApplication([])
        view = History(None, True)
        self.addCleanup(dispose_window, view)
        view.set_history((nh.rehearsal()[0],) * nh.LIMIT, True)
        view.show()
        view.activateWindow()
        view.grid.setFocus()
        app.processEvents()
        self.assertTrue(view.grid.verticalHeader().isVisible())
        self.assertEqual(view.grid.columnCount(), nh.LIMIT)
        self.assertIn("Median", view.grid.verticalHeaderItem(1).text())
        view.grid.setCurrentCell(1, 1)
        QTest.keyClick(view.grid, Qt.Key_Down)
        self.assertEqual(view.grid.currentRow(), 2)
        QTest.keyClick(view.grid, Qt.Key_Tab)
        self.assertTrue(view.export.hasFocus())

    def test_ui_cancel_failure_and_undo(self):
        app = QApplication.instance() or QApplication([])
        view = History(None, True)
        self.addCleanup(dispose_window, view)
        view.show()
        view.example.click()
        app.processEvents()
        view.grid.setCurrentCell(6, 1)
        self.assertEqual(view.plot.values, (4, 4, 6, 4))
        self.assertTrue(view.grid.accessibleName())
        view.grid.setCurrentCell(14, 0)
        view.plot.grab()
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "bad.json"
            bad.write_text("{")
            good = Path(folder) / "good.json"
            good.write_text(json.dumps(sample_health().report()))
            with patch.object(
                QFileDialog,
                "getOpenFileNames",
                side_effect=[([], ""), ([str(bad)], ""), ([str(good)], "")],
            ):
                view.load()
                view.load()
                self.assertTrue(view.simulated)
                self.assertIn("failed", view.notice.text())
                self.assertEqual(len(view.history), 4)
                view.load()
                self.assertFalse(view.simulated)
                self.assertEqual(len(view.history), 1)
                view.undo.click()
                self.assertFalse(view.export.isEnabled())
                self.assertEqual(view.plot.values, ())
