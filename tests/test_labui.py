"""Connect the actual desktop controller to synthetic loopback devices only."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from adamcontroller.window import Controller


class LabDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        settings = QSettings(str(folder / "isolated.ini"), QSettings.IniFormat)
        settings.setValue("endpoint0", "192.0.2.10")
        settings.setValue("endpoint1", "192.0.2.11")
        self.enterContext(patch("adamcontroller.session.discover", side_effect=AssertionError))
        self.enterContext(patch("adamcontroller.vendor.load", side_effect=AssertionError))
        self.enterContext(patch("PySide6.QtWidgets.QApplication.beep", side_effect=AssertionError))
        self.w = Controller(smoke=True, settings=settings)
        self.addCleanup(self.w.close)
        self.w.timer.stop()
        self.wait()
        self.w.open_lab()
        self.d = self.w.lab
        self.addCleanup(self.d.close)
        self.app.processEvents()

    def wait(self):
        deadline = time.monotonic() + 5
        while self.w.busy and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.003)
        self.assertFalse(self.w.busy, self.w.note.text())

    def test_start_connect_control_and_return_to_demo(self):
        a, b = self.d.slots
        self.assertIsNone(a.server)
        b.model.setCurrentText("A4V")
        self.d.connect_button.click()
        self.wait()
        self.assertTrue(self.w.loopback)
        self.assertFalse(self.w.enabled)
        self.assertEqual([c.model for c in self.w.pair], ["A7V", "A4V"])
        self.assertIn("LAB", self.w.badge.text())
        self.assertIsNot(self.w.session.history, self.w.session._persistent)
        self.assertEqual(self.w.settings.value("endpoint0"), "192.0.2.10")
        self.assertEqual(self.w.settings.value("endpoint1"), "192.0.2.11")
        self.assertTrue(self.w.dispatch("enable"))
        self.wait()
        self.w.beep = True
        self.assertTrue(self.w.dispatch("step", -1))
        self.wait()
        self.assertEqual([c.level for c in self.w.pair], [-19, -19])
        self.assertEqual([s.server.snapshot()["values"]["level"] for s in (a, b)], [-19, -19])
        servers = [s.server for s in (a, b)]
        self.d.stop_button.click()
        self.wait()
        self.assertFalse(self.w.live)
        self.assertEqual(self.w.badge.text(), "DEMO")
        self.assertFalse(any(server._worker.is_alive() for server in servers))

    def test_fault_controls_and_single_slot(self):
        a, b = self.d.slots
        b.model.setCurrentText("Off")
        self.d.start_button.click()
        self.assertIsNone(b.server)
        self.assertFalse(self.w.live)
        a.setting.setCurrentIndex(a.setting.findData("brightness"))
        a.value.setCurrentIndex(a.value.findData(32))
        a.apply.click()
        self.assertEqual(a.server.snapshot()["values"]["brightness"], 32)
        a.offline.click()
        a.lost.click()
        a.latency.setValue(30)
        a.firmware.setCurrentText("Older")
        a.unsupported.setCurrentIndex(a.unsupported.findData("delay"))
        faults = a.server.snapshot()["faults"]
        self.assertTrue(faults.offline and faults.lose_ack)
        self.assertEqual(
            (faults.latency_ms, faults.firmware, faults.unsupported), (30, "older", "delay")
        )
        old = a.serial.text()
        a.replace.click()
        self.assertNotEqual(a.serial.text(), old)
        self.d.clear_button.click()
        cleared = a.server.snapshot()
        self.assertEqual(cleared["serial"], a.serial.text())
        self.assertEqual(cleared["values"]["brightness"], 32)
        self.assertFalse(cleared["faults"].lose_ack or cleared["faults"].offline)
        self.assertEqual(cleared["faults"].unsupported, "")
        self.assertEqual(cleared["faults"].latency_ms, 0)
        self.assertEqual(cleared["faults"].firmware, "reference")
        worker = a.server._worker
        self.d.reject()
        self.assertFalse(worker.is_alive())

    def test_subwoofer_only_disables_monitor_connection_and_writes(self):
        a, b = self.d.slots
        a.model.setCurrentText("Sub8 PRO")
        b.model.setCurrentText("Sub10 PRO")
        self.assertFalse(self.d.connect_button.isEnabled())
        self.d.start_button.click()
        for slot in (a, b):
            self.assertTrue(slot.address.text().startswith("tcp://127.0.0.1:"))
            self.assertFalse(slot.apply.isEnabled())
            self.assertFalse(slot.lost.isEnabled())
            self.assertTrue(slot.offline.isEnabled())
        self.assertFalse(self.w.live)
