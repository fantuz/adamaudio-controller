"""Read-only inventory thresholds, package guidance and privacy boundaries."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller.deviceinfo import DeviceInfo
from adamcontroller.diagnostics import Diagnostics
from adamcontroller.inventory import Inventory
from adamcontroller.inventoryui import InventoryDialog
from adamcontroller.session import Result
from adamcontroller.updates import firmware_check
from adamcontroller.window import Controller
from tests.qt_helpers import dispose_window
from tests.test_deviceinfo import Owner
from tests.test_inventory import APP, BUILD, sample


class InventorySafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("adamcontroller.deviceinfo.adam_control_version", return_value=""))
        for target in ("socket.socket", "adamcontroller.session.Speaker"):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        self.owner = Owner(self.folder / "prefs.ini")
        self.addCleanup(dispose_window, self.owner)
        self.now = 0
        self.book = Inventory(1, clock=lambda: self.now)
        self.package = self.folder / "PRIVATE-index.json"
        self.enterContext(patch("adamcontroller.updates._index_path", return_value=self.package))

    def record(self, snapshot):
        snapshot.firmware_check = firmware_check(snapshot.profile, snapshot.fields)
        self.book.finish(self.book.begin(0), snapshot)
        return self.book.rows()[0]

    def test_same_serial_duplicate_cannot_complete_a_new_request(self):
        panel = DeviceInfo(self.owner)
        snap = sample()
        snap.fields["Serial"] = self.owner.pair[0].serial
        panel.start()
        first = Result("device_info", snapshot=snap, inspect_token=panel.cancel)
        panel.results(first)
        panel.start()
        panel.results(first)
        self.assertTrue(panel.reading)
        self.assertIsNone(panel.inventory.rows()[0]["application"])
        panel.results(Result("device_info", snapshot=snap, inspect_token=panel.cancel))
        self.assertEqual(panel.inventory.rows()[0]["application"], APP)

    def test_advice_uses_only_fresh_validated_application_and_package(self):
        for package, verdict in (
            ("0x09CC9701", "newer"),
            (BUILD, "match"),
            ("0x12BEC6C0", "older"),
        ):
            self.package.write_text(json.dumps({"aseries": package}), encoding="utf8")
            row = self.record(sample())
            self.assertEqual((row["comparison"], row["reference"]), (verdict, "local"))
        self.package.unlink()
        self.assertEqual(self.record(sample())["reference"], "dated")
        self.now = 59
        self.assertEqual(self.book.rows()[0]["comparison"], "older")
        self.now = 60
        self.assertIsNone(self.book.rows()[0]["comparison"])
        self.assertIsNone(self.book.rows()[0]["reference"])
        for snap in (
            sample(app=None),
            sample(build=None),
            sample("A4V"),
            sample("Sub8 PRO"),
            sample(transport="tcp"),
        ):
            self.assertIsNone(self.record(snap)["comparison"])
        demo = sample()
        demo.simulated = True
        self.assertIsNone(self.record(demo)["comparison"])
        self.record(sample())
        self.book.finish(self.book.begin(0))
        self.assertIsNone(self.book.rows()[0]["comparison"])

    def test_fresh_export_has_only_public_fields_and_no_private_evidence(self):
        snapshot = sample()
        snapshot.fields["Note"] = "PRIVATE"
        snapshot.firmware_check.update(comparison="match", downloads="PRIVATE")
        self.book.finish(self.book.begin(0), snapshot)
        path = self.folder / "safe.json"
        self.book.save(path)
        content = path.read_text(encoding="utf8")
        doc = json.loads(content)
        self.assertEqual(set(doc), {"format", "expires_after_seconds", "replay", "slots"})
        self.assertEqual(
            doc["slots"],
            [
                {
                    "slot": 1,
                    "model": "A7V",
                    "profile": "A Series",
                    "source": "LAN UDP",
                    "age_seconds": 0,
                    "application": APP,
                    "build_id": BUILD,
                    "bootloader": "1.2.3",
                    "support": "A7V controls",
                    "status": "Reported",
                    "comparison": None,
                    "reference": None,
                }
            ],
        )
        for private in ("PRIVATE", "192.0.2", "49494", str(self.folder), "https://"):
            self.assertNotIn(private, content)

    def test_save_rechecks_age_and_guide_never_launches_an_updater(self):
        self.record(sample())
        panel = InventoryDialog(self.owner, self.book, demo=False)
        panel.show()
        with (
            patch.object(QMessageBox, "information") as notice,
            patch("PySide6.QtGui.QDesktopServices.openUrl") as launch,
        ):
            panel.guide.click()
            self.assertIn("Global Settings", notice.call_args.args[2])
            launch.assert_not_called()
        path = self.folder / "expired.json"

        def choose(*args, **kwargs):
            self.now = 60
            return str(path), ""

        with patch.object(QFileDialog, "getSaveFileName", side_effect=choose):
            panel.export.click()
        row = json.loads(path.read_text(encoding="utf8"))["slots"][0]
        for key in ("application", "bootloader", "build_id", "comparison", "reference"):
            self.assertIsNone(row[key])
        self.assertEqual(panel.columns[0]["status"].text(), "Stale")

    def wait_for(self, condition):
        deadline = time.monotonic() + 5
        while not condition() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(condition())

    def test_worker_holds_busy_until_expired_request_really_drains(self):
        controller = Controller(smoke=True)
        self.addCleanup(dispose_window, controller)
        controller.timer.stop()
        self.wait_for(lambda: bool(controller.pair and not controller.busy))
        self.assertFalse(controller.live)
        self.assertEqual(controller.read_timer.interval(), 60000)
        # Suppress the ordinary completion callback. Only a queued worker check can
        # release the controller after a timeout, even if the panel was closed.
        controller.session.finished.disconnect(controller.result)
        controller.read_timer.setInterval(35)
        for action in ("inspect", "device_info"):
            with self.subTest(action=action):
                if action == "inspect":
                    dialog = controller.explorer = Diagnostics(controller)
                else:
                    dialog = controller.device_info = DeviceInfo(controller)
                stats = controller.monitor_log
                before = (stats.completed, stats.errors)
                if action == "device_info":
                    stats.firmware[0] = {"build": BUILD}
                    stats.timeouts, stats.retries = 3, 2
                entered, release = Event(), Event()

                def blocked(*args):
                    entered.set()
                    release.wait(6)
                    raise TimeoutError("Simulated late completion")

                method = "inspect" if action == "inspect" else "_device_info"
                with patch.object(controller.session, method, side_effect=blocked):
                    try:
                        dialog.start()
                        token = dialog.cancel
                        self.wait_for(lambda: entered.is_set() and token.is_set())
                        self.assertEqual(dialog.inventory.rows()[0]["status"], "No reply")
                        self.assertTrue(dialog.inventory_button.isEnabled())
                        self.assertTrue(controller.busy)
                        dialog.reject()
                        controller.device_info = controller.explorer = None
                        self.assertFalse(controller.dispatch("step", 1))
                        controller.result(Result(action, inspect_token=Event()))
                        self.assertEqual(controller.busy, action)
                    finally:
                        release.set()
                    self.wait_for(lambda: not controller.busy)
                self.assertFalse(controller.read_timer.isActive())
                if action == "device_info":
                    self.assertEqual(stats.firmware, {})
                    self.assertTrue(stats.stale)
                    self.assertEqual((stats.completed, stats.errors), (before[0] + 1, before[1] + 1))
                    self.assertEqual((stats.timeouts, stats.retries), (3, 2))
                else:
                    self.assertEqual((stats.completed, stats.errors), before)
                dispose_window(dialog)
