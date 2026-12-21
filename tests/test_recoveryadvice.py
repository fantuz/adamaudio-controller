"""Recovery explanations compare anonymous reports without contacting a monitor."""

import csv
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from adamcontroller.diagnosticdiff import HEALTH, LAN, example, parse, recovery_advice, save
from adamcontroller.diagnosticdiffui import DiagnosticComparison
from adamcontroller.discoverylab import rehearse
from adamcontroller.networkhealth import sample_health
from tests.qt_helpers import dispose_window


def route(scenario):
    result = rehearse(scenario)
    return {LAN: parse(dict(search=result.scans[-1], connection=result.connection))}


class RecoveryAdvice(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError("Unexpected network")))

    def test_discovery_with_direct_success_and_slot_evidence(self):
        before, after = example()
        notes = " ".join(recovery_advice(before, after))
        self.assertIn("direct verification succeeded", notes)
        self.assertIn("multicast", notes)
        self.assertIn("Slot 2 · p95 rose from 5 to 7 ms", notes)
        self.assertIn("read retries 1", notes)
        self.assertIn("Demo example", notes)
        self.assertIn("Collect more replies", notes)
        self.assertIn("p95 fell from 7 to 5 ms", " ".join(recovery_advice(after, before)))

    def test_identity_change_stops_advice_even_when_other_period_is_valid(self):
        good, _ = example()
        mismatch = route("replace")
        for left, right in ((good, mismatch), (mismatch, good)):
            notes = recovery_advice(left, right)
            self.assertEqual(len(notes), 1)
            self.assertIn("identity mismatch", notes[0])
            self.assertNotIn("p95", notes[0])

    def test_timeout_recovery_and_independent_search(self):
        for key, hint in (
            ("drop", "after retries"),
            ("offline", "stable link"),
            ("busy", "Search failed"),
            ("withdrawn", "withdrew"),
            ("unresolved", "IPv4"),
        ):
            with self.subTest(key=key):
                notes = " ".join(recovery_advice({}, route(key)))
                self.assertIn(hint, notes)
                self.assertIn("Add Network health", notes)

    def test_partial_incompatible_and_zero_sample_windows(self):
        before, _ = example()
        raw = sample_health().report()
        raw["mode"] = "LAN"
        raw["same_target_reconnects"] = 2
        raw["slots"][0].update(samples=0, p95_ms=12345)
        notes = " ".join(recovery_advice(before, {HEALTH: parse(raw)}))
        self.assertIn("Same-target reconnects · 2", notes)
        self.assertIn("Different network modes", notes)
        self.assertIn("Slot 1 · response timing unavailable", notes)
        for forbidden in ("12345", "rose", "fell", "direct verification succeeded"):
            self.assertNotIn(forbidden, notes)
        self.assertEqual(recovery_advice({}, {}), [])

    def test_tab_export_reverse_and_reset(self):
        app = QApplication.instance() or QApplication([])
        dialog = DiagnosticComparison(None, demo=True)
        self.addCleanup(dispose_window, dialog)
        dialog.show()
        app.processEvents()
        self.assertFalse(dialog.tabs.isTabEnabled(1))
        dialog.demo.click()
        dialog.resize(540, 350)
        app.processEvents()
        self.assertLessEqual(dialog.height(), 350)
        self.assertTrue(dialog.rect().contains(dialog.export.geometry()))
        dialog.tabs.setCurrentIndex(1)
        self.assertIn("multicast", dialog.advice.toPlainText())
        dialog.swap.click()
        self.assertIn("fell", dialog.advice.toPlainText())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "result.csv"
            save(path, dialog.before, dialog.after, simulated=True)
            with path.open(encoding="utf-8-sig", newline="") as f:
                rows = [r[2] for r in csv.reader(f) if r[0] == "Next steps"]
            self.assertEqual(rows, dialog.advice.toPlainText().split("\n\n"))
        dialog.clear()
        self.assertEqual(dialog.tabs.currentIndex(), 0)
        self.assertFalse(dialog.advice.toPlainText())
