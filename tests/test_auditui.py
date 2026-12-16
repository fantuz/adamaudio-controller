"""Exercise both audit tabs offline with generated JSON and no user preferences."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller import audit, backup, presets
from adamcontroller.auditui import AuditDialog
from adamcontroller.backplate import demo_defaults
from adamcontroller.explorer import inspect_monitor
from adamcontroller.sample import Sample
from adamcontroller.session import VirtualSpeaker
from adamcontroller.window import Controller


class AuditDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError("No network")))
        self.enterContext(
            patch(
                "adamcontroller.vendor.default_path", side_effect=AssertionError("No local state")
            )
        )
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dialog = AuditDialog()
        self.addCleanup(self.dialog.close)
        self.dialog.resize(760, 560)
        self.dialog.show()
        self.app.processEvents()

    def open(self, button, path):
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            button.click()
        self.app.processEvents()

    def test_demo_tabs_filters_and_export(self):
        profiles = self.dialog.profiles
        self.assertTrue(profiles.report.simulated)
        profiles.differences.click()
        self.assertEqual(profiles.grid.rowCount(), 1)
        self.assertEqual(profiles.grid.item(0, 0).text(), "Left")
        profiles.profile.setCurrentText("Manual")
        self.assertEqual(profiles.grid.item(0, 0).text(), "Right")
        self.dialog.tabs.setCurrentIndex(1)
        page = self.dialog.firmware
        self.assertIn("later build", page.summary.text())
        self.assertTrue(page.report.simulated)
        page.group.setCurrentText("Settings")
        self.assertEqual(page.grid.rowCount(), 2)
        page.reverse.click()
        self.assertFalse(page.save.isEnabled())
        self.assertIn("Swap", page.summary.text())
        page.reverse.click()
        self.assertTrue(page.save.isEnabled())
        file = self.root / "report.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(file), "")):
            page.save.click()
            data = file.read_bytes()
            self.assertGreater(len(json.loads(data)["rows"]), page.grid.rowCount())
            page.save.click()
            self.assertIn("protected", page.notice.text())
            self.assertEqual(data, file.read_bytes())

    def test_tools_menu_never_requires_controller_io(self):
        self.dialog.hide()
        owner = Controller(smoke=True)
        self.addCleanup(owner.close)
        for _ in range(1000):
            if not owner.busy:
                break
            QTest.qWait(5)
        self.assertFalse(owner.busy)
        self.assertFalse(owner.live)
        state = owner.pair
        results = []

        def close():
            dialog = owner.findChild(AuditDialog)
            if dialog:
                try:
                    results.extend((dialog.profiles.report.kind, dialog.firmware.report.kind))
                finally:
                    dialog.reject()

        with patch.object(
            owner, "dispatch", side_effect=AssertionError("Unexpected dispatch")
        ) as dispatch:
            QTimer.singleShot(0, close)
            owner.audit_action.trigger()
            dispatch.assert_not_called()
        self.assertEqual(results, ["profiles", "firmware"])
        self.assertEqual(state, owner.pair)

    def test_panel_and_pair_files_no_mixing_with_examples_and_no_writes(self):
        vendor = self.root / "system-state-save.json"
        controller = self.root / "controller.json"
        system = dict(
            devicesByPosition={"Right": dict(serialNumber="PRIVATE-ID", model="A7V")},
            calibrationMode="Manual",
            calibrationProfilesByPosition={"Right": {"manual": {"delay": {"delay": 1.3}}}},
        )
        vendor.write_text(
            json.dumps(
                dict(
                    schemaVersion=2,
                    data=dict(selectedSystem="PRIVATE-NAME", systems={"PRIVATE-NAME": system}),
                )
            )
        )
        source = vendor.read_bytes()
        page = self.dialog.profiles
        self.open(page.first, vendor)
        self.assertFalse(page.example_mode)
        self.assertFalse(page.save.isEnabled())
        self.assertEqual(page.grid.rowCount(), 0)
        self.assertNotIn("PRIVATE", page.inputs.text())
        self.assertIsNone(page.sources[1])
        backup.save_backup(controller, demo_defaults(), mode="UNR")
        self.open(page.second, controller)
        self.assertTrue(page.side.isVisible())
        self.assertFalse(page.save.isEnabled())
        self.assertEqual(page.profile.currentText(), "Manual")
        page.side.setCurrentText("Right")
        self.assertTrue(page.save.isEnabled())
        self.assertTrue(any(row.result == "-1.3 ms" for row in page.report.rows))
        presets.save_preset(controller, audit.profile_example()[1])
        self.open(page.second, controller)
        self.assertFalse(page.side.isVisible())
        self.assertIn("1/2", page.summary.text())
        report = page.report
        malformed = self.root / "broken.json"
        malformed.write_text("[]")
        self.open(page.first, malformed)
        self.assertIn("Previous view retained", page.notice.text())
        self.assertEqual(report, page.report)
        self.assertEqual(vendor.read_bytes(), source)
        page.example.click()
        self.assertTrue(page.report.simulated)

    def test_file_pair_identity_guard_and_redacted_fallback(self):
        self.dialog.tabs.setCurrentIndex(1)
        page = self.dialog.firmware
        before, after = self.root / "a.json", self.root / "b.json"
        a, b = [
            inspect_monitor(Sample(VirtualSpeaker(name, -12)), simulated=True)
            for name in ("PRIVATE-A", "PRIVATE-B")
        ]
        before.write_text(json.dumps(a.export(True)))
        after.write_text(json.dumps(b.export(True)))
        self.open(page.second, after)
        self.assertIsNone(page.report)
        self.open(page.first, before)
        self.assertIn("serials differ", page.summary.text())
        self.assertFalse(page.save.isEnabled())
        self.assertNotIn("PRIVATE", page.inputs.text())
        after.write_text(json.dumps(b.export()))
        self.open(page.second, after)
        self.assertIn("Identity unverified", page.context.text())
        self.assertTrue(page.save.isEnabled())
        self.assertIn("same build", page.summary.text())
