"""Test both entry points using synthetic replies and no network or physical devices."""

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

from adamcontroller.deviceinfo import DeviceInfo
from adamcontroller.diagnostics import Diagnostics
from adamcontroller.inventory import Inventory
from adamcontroller.inventoryui import InventoryDialog
from adamcontroller.session import Result, Session
from tests.qt_helpers import dispose_window
from tests.test_deviceinfo import Owner
from tests.test_inventory import APP, sample


class InventoryUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.owner = Owner(self.folder / "prefs.ini")
        self.addCleanup(dispose_window, self.owner)
        self.enterContext(patch("adamcontroller.deviceinfo.adam_control_version", return_value=""))
        for target in ("socket.socket", "adamcontroller.session.Speaker"):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)

    def test_device_read_failure_identity_and_separate_slots(self):
        info = DeviceInfo(self.owner)
        info.start()
        self.assertFalse(info.inventory_button.isEnabled())
        report = sample()
        report.fields["Serial"] = self.owner.pair[0].serial
        info.results(Result("device_info", inspect_token=info.cancel, snapshot=report))
        self.assertEqual(info.inventory.rows()[0]["application"], APP)
        info.target.setCurrentIndex(1)
        info.results(
            Result("device_info", inspect_token=info.cancel, snapshot=report)
        )  # serial belongs to the other slot
        self.assertIsNone(info.inventory.rows()[1]["application"])
        self.assertIsNone(info.report)
        self.assertFalse(info.copy.isEnabled())
        self.assertEqual(info.inventory.rows()[0]["application"], APP)
        info.target.setCurrentIndex(0)
        info.results(Result("device_info", inspect_token=info.cancel, error="Unavailable"))
        self.assertIsNone(info.inventory.rows()[0]["application"])
        with patch("adamcontroller.deviceinfo.show_inventory") as show:
            info.inventory_button.click()
            show.assert_called_once_with(info, info.inventory, demo=False)
        self.assertEqual(self.owner.calls, [("device_info", i) for i in (0, 1, 0)])

    def test_connection_change_forgets_both_slots(self):
        info = DeviceInfo(self.owner)
        report = sample()
        report.fields["Serial"] = self.owner.pair[0].serial
        info.start()
        info.results(Result("device_info", inspect_token=info.cancel, snapshot=report))
        info.target.setCurrentIndex(1)
        self.owner.pair = ()
        info.results(Result("device_info", inspect_token=info.cancel, snapshot=report))
        self.assertTrue(all(row["source"] is None for row in info.inventory.rows()))
        self.assertIsNone(info.report)
        self.assertFalse(info.copy.isEnabled())

    def explorer(self, index):
        self.now = 0
        self.enterContext(
            patch(
                "adamcontroller.diagnostics.Inventory",
                lambda count: Inventory(count, clock=lambda: self.now),
            )
        )
        self.owner.session = Session()
        self.addCleanup(self.owner.session.close)
        explorer = Diagnostics(self.owner)
        explorer.target.setCurrentIndex(index)
        self.assertFalse(explorer.inventory_button.isEnabled())
        return explorer

    def inspect(self, explorer):
        explorer.start()
        action, args = self.owner.calls[-1]
        self.assertEqual(action, "inspect")
        self.assertIs(type(args[0]), int)
        return self.owner.session.execute(action, args)

    def test_explorer_refresh_failure_and_recovery(self):
        explorer = self.explorer(2)
        explorer.results(self.inspect(explorer))
        self.assertEqual(explorer.inventory.rows()[0]["build_id"], "0x15A49780")
        self.now = 5
        result = self.inspect(explorer)
        result.snapshot.fields.clear()
        explorer.results(result)
        self.assertTrue(explorer.log.rowCount())
        row = explorer.inventory.rows()[0]
        self.assertEqual((row["status"], row["age_seconds"]), ("No reply", 5))
        self.assertIsNone(row["application"])
        self.now = 10
        explorer.start()
        action, args = self.owner.calls[-1]
        worker = self.owner.session
        worker.finished.connect(explorer.results)
        with patch.object(worker, "inspect", side_effect=TimeoutError("Timed out")):
            worker.run(action, args, 0)
        self.assertEqual(explorer.notice.text(), "Timed out")
        self.assertTrue(explorer.inventory_button.isEnabled())
        self.assertEqual(explorer.inventory.rows()[0]["age_seconds"], 10)
        late = self.inspect(explorer)
        self.now += 60
        explorer.results(late)
        self.assertIsNone(explorer.inventory.rows()[0]["application"])
        explorer.results(self.inspect(explorer))
        self.assertEqual(explorer.inventory.rows()[0]["build_id"], "0x15A49780")

    def test_explorer_ignores_obsolete_callbacks(self):
        explorer = self.explorer(2)
        previous = self.inspect(explorer)
        explorer.target.setCurrentIndex(4)
        explorer.results(previous)
        self.assertIsNone(explorer.report)
        self.assertIsNone(explorer.inventory)
        current = self.inspect(explorer)
        explorer.results(previous)
        self.assertEqual(explorer.running, "inspect")
        explorer.results(current)
        self.now = 5
        explorer.results(current)
        row = explorer.inventory.rows()[0]
        self.assertEqual((row["model"], row["age_seconds"]), ("Sub8 PRO", 5))

    def test_explorer_uses_existing_sub_report_and_resets(self):
        explorer = self.explorer(4)
        explorer.results(self.inspect(explorer))
        with patch("adamcontroller.diagnostics.show_inventory") as show:
            explorer.inventory_button.click()
            show.assert_called_once_with(explorer, explorer.inventory, demo=True)
        row = explorer.inventory.rows()[0]
        self.assertEqual(row["model"], "Sub8 PRO")
        self.assertIsNone(row["application"])
        explorer.target.setCurrentIndex(1)
        self.assertFalse(explorer.inventory_button.isEnabled())
        self.assertIsNone(explorer.inventory)
        self.assertEqual(len(self.owner.calls), 1)

    def test_demo_replay_is_isolated_and_export_protected(self):
        session = Session()
        self.addCleanup(session.close)
        self.owner.pair = session.execute("demo").channels
        self.owner.live = False
        info = DeviceInfo(self.owner)
        info.start()
        info.results(session.execute("device_info", (0, info.cancel)))
        view = InventoryDialog(info, info.inventory, demo=True)
        view.resize(570, 440)
        view.show()
        self.app.processEvents()
        self.assertEqual(view.columns[0]["build_id"].text(), "0x15A49780")
        self.assertEqual(view.columns[1]["status"].text(), "Not read")
        QTest.keyClick(view.example, Qt.Key_Space)
        self.assertEqual(view.badge.text(), "DEMO REPLAY")
        self.assertEqual(view.columns[0]["application"].text(), APP)
        self.assertEqual(view.columns[1]["bootloader"].text(), "1.2.3")
        view.advance.setFocus()
        view.render()
        self.assertIs(view.focusWidget(), view.advance)
        for _ in range(2):
            view.advance.click()
        self.assertEqual(view.columns[0]["application"].text(), "Unknown")
        report = self.folder / "inventory.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(report), "")):
            view.export.click()
            doc = json.loads(report.read_text(encoding="utf8"))
            self.assertTrue(doc["replay"])
            self.assertIsNone(doc["slots"][0]["application"])
            view.export.click()
            self.assertIn("protected", view.notice.text())
        view.example.click()
        self.assertEqual(view.columns[0]["build_id"].text(), "0x15A49780")
        self.assertEqual(self.owner.calls, [("device_info", 0)])
        QTest.keyClick(view, Qt.Key_Escape)
        self.assertFalse(view.timer.isActive())

    def test_no_demo_on_live_path_and_expired_values_clear(self):
        now = 0
        readings = Inventory(1, clock=lambda: now)
        readings.finish(readings.begin(0), sample())
        view = InventoryDialog(self.owner, readings, demo=False)
        view.show()
        self.app.processEvents()
        self.assertFalse(view.example.isVisible())
        self.assertFalse(view.columns[1]["model"].isVisible())
        view.toggle_replay()
        self.assertIs(view.current, readings)
        self.assertEqual(view.columns[0]["application"].text(), APP)
        now = 60
        view.render()
        self.assertEqual(view.columns[0]["status"].text(), "Stale")
        for key in ("application", "build_id", "bootloader"):
            self.assertEqual(view.columns[0][key].text(), "Unknown")
        self.assertEqual(self.owner.calls, [])
