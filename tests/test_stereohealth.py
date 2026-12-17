"""Offline stereo checks, privacy, and report exports."""

import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.audit import firmware_example, profile_example
from adamcontroller.health import inspect_pair
from adamcontroller.healthui import HealthDialog
from adamcontroller.presets import save_preset


class HealthTests(unittest.TestCase):
    def setUp(self):
        _, self.pair = profile_example()
        self.evidence = firmware_example()

    def finding(self, name, **kwargs):
        return next(r for r in inspect_pair(self.pair, **kwargs).findings if r.setting == name)

    def test_symmetric(self):
        self.assertEqual(self.finding("Input").status, "Match")

    def test_different_trim(self):
        r = self.finding("Ext trim")
        self.assertEqual((r.status, r.left, r.right), ("Check", "-9.0 dB", "-8.5 dB"))

    def test_mark_intentional(self):
        self.assertEqual(self.finding("Ext trim", expected={"level"}).status, "Expected")

    def test_cannot_ignore_routing(self):
        for key in ("voicing", "model", "input", "mute", "surprise"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                inspect_pair(self.pair, expected=[key])

    def test_asymmetric_reference(self):
        self.assertEqual(self.finding("Ext trim", reference=self.pair).status, "Expected")

    def test_drift_even_when_marked_intentional(self):
        ref = self.pair.copy()
        self.pair.sides[1]["level"] = -12
        r = self.finding("Ext trim", reference=ref, expected=["level"])
        self.assertEqual(r.status, "Drift")
        self.assertIn("Right -6.0 dB → -8.5 dB", r.advice)

    def test_both_channels_drift_in_same_direction(self):
        ref = self.pair.copy()
        for channel in self.pair.sides:
            channel["input"] = "RCA"
        r = self.finding("Input", reference=ref)
        self.assertEqual(r.status, "Drift")
        self.assertIn("Left", r.advice)
        self.assertIn("Right", r.advice)

    def test_reference_model_rejected(self):
        other = self.pair.copy()
        other.sides[0]["model"] = "A4V"
        with self.assertRaisesRegex(ValueError, "Reference models"):
            inspect_pair(self.pair, other)

    def test_mixed_models(self):
        self.pair.sides[1]["model"] = "A8H"
        self.assertEqual(self.finding("Model").status, "Check")

    def test_unavailable_trim(self):
        for side in self.pair.sides:
            side["level"] = None
        self.assertEqual(self.finding("Ext trim").status, "Unknown")

    def test_missing_reference_setting(self):
        ref = self.pair.copy()
        ref.sides[0]["level"] = None
        self.assertEqual(self.finding("Ext trim", reference=ref).status, "Unknown")

    def test_firmware_difference(self):
        f = self.finding("Application build", snapshots=self.evidence)
        self.assertEqual(f.status, "Check")
        self.assertIn("2024", f.right)

    def test_single_snapshot(self):
        f = self.finding("Application build", snapshots=(self.evidence[0], None))
        self.assertEqual((f.status, f.right), ("Unknown", "—"))

    def test_incomplete_caps(self):
        a = self.evidence[0]
        f = self.finding("OCA version", snapshots=(a, replace(a, partial=True)))
        self.assertEqual(f.status, "Unknown")

    def test_limits_differ(self):
        a, b = self.evidence
        b.values["Capabilities", "OCA version"] = "2"
        self.assertEqual(self.finding("OCA version", snapshots=(a, b)).status, "Check")

    def test_same_private_serial(self):
        with self.assertRaisesRegex(ValueError, "same monitor"):
            inspect_pair(
                self.pair, snapshots=tuple(replace(x, serial="TEST") for x in self.evidence)
            )

    def test_wrong_model(self):
        with self.assertRaisesRegex(ValueError, "Explorer model"):
            inspect_pair(self.pair, snapshots=(replace(self.evidence[0], model="Sub8 PRO"), None))

    def test_keep_sources_separate(self):
        a, b = self.evidence
        with self.assertRaisesRegex(ValueError, "simulated"):
            inspect_pair(self.pair, snapshots=(a, replace(b, simulated=False)))

    def test_exports_exclude_identifiers(self):
        pair = self.pair.copy("PRIVATE NAME")
        snap = tuple(replace(x, serial=f"PRIVATE-{i}") for i, x in enumerate(self.evidence))
        report = inspect_pair(pair, snapshots=snap)
        for kind in ("html", "json"):
            self.assertNotIn("PRIVATE", report.export(kind))
        doc = json.loads(report.export("json"))
        self.assertEqual(len(doc["findings"]), len(report.findings))
        self.assertIn("Simulated", doc["note"])

    def test_escape_html(self):
        report = inspect_pair(self.pair, source="<script>")
        self.assertNotIn("<script>", report.export("html"))
        self.assertIn("&lt;script&gt;", report.export("html"))

    def test_export_invalid_kind(self):
        with self.assertRaises(ValueError):
            inspect_pair(self.pair).export("recall")


class HealthUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        net = self.enterContext(patch("socket.socket", side_effect=AssertionError))
        self.addCleanup(net.assert_not_called)
        self.d = HealthDialog()
        self.addCleanup(self.d.close)
        self.d.show()
        self.app.processEvents()

    def test_filter(self):
        self.d.only.click()
        self.assertEqual({row.status for row in self.d.rows}, {"Check", "Unknown", "Drift"})
        self.assertEqual(self.d.grid.rowCount(), 4)
        self.assertIn("Right", self.d.advice.text())

    def test_clear_reference(self):
        self.d.reset.click()
        self.assertTrue(self.d.ignore.isEnabled())
        self.d.allowed["level"].trigger()
        self.assertIn("Expected", [r.status for r in self.d.rows])
        self.assertFalse(self.d.reset.isEnabled())

    def test_load_resets_snapshots(self):
        path = self.folder / "pair.json"
        save_preset(path, self.d.pair)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            self.d.open_pair.click()
            self.d.compare.click()
        self.assertEqual(self.d.snapshots, (None, None))
        self.assertIsNotNone(self.d.reference)
        self.assertFalse(self.d.ignore.isEnabled())

    def test_failed_open_keeps_previous_review(self):
        current = self.d.report
        with patch.object(
            QFileDialog, "getOpenFileName", return_value=(str(self.folder / "missing.json"), "")
        ):
            self.d.read(1)
        self.assertIs(self.d.report, current)
        self.assertIn("retained", self.d.status.text())

    def test_export_includes_filtered_rows(self):
        self.d.only.click()
        path = self.folder / "result.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            self.d.export("json")
        self.assertGreater(len(json.loads(path.read_bytes())["findings"]), len(self.d.rows))

    def test_cancel_export(self):
        with patch.object(QFileDialog, "getSaveFileName", return_value=("", "")):
            self.d.export("html")
        self.assertFalse(list(self.folder.iterdir()))
