"""Offline integration of speaker positions, calibration previews and idle events."""

import os
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from adamcontroller import vendor
from adamcontroller.layoutui import DelayPreview, LayoutDialog, simulated
from adamcontroller.panelui import PanelEditor
from adamcontroller.positions import Positions
from adamcontroller.session import VirtualSpeaker
from adamcontroller.window import Controller


class LayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.settings = QSettings(str(Path(tmp) / "layout.ini"), QSettings.IniFormat)
        self.w = Controller(smoke=True, settings=self.settings)
        self.addCleanup(self.w.close)
        self.w.show()
        self.wait()
        self.w.timer.stop()

    def wait(self, ready=lambda: True):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            QTest.qWait(10)
            if not self.w.busy and ready():
                return
        self.fail("Controller did not settle")

    def connect(self, devices, layout=None, use=True):
        with (
            patch("adamcontroller.session.Speaker", side_effect=devices),
            patch("adamcontroller.window.vendor.load", return_value=layout or simulated()),
        ):
            self.assertTrue(
                self.w.connect_pair(["192.0.2.1", "192.0.2.2"][: len(devices)], use_positions=use)
            )
            self.wait()
        self.assertFalse(self.w.enabled)
        self.assertTrue(self.w.pair)

    def test_demo_preview_right_monitor_and_confirm_delay_only(self):
        dialog = LayoutDialog(self.w)
        dialog.profile.setCurrentText("Manual")
        dialog.stage("Right")
        draft = dialog.preview
        self.assertEqual(draft.serial, "DEMO-R")
        self.assertEqual(draft.model, "A7V")
        self.assertEqual(draft.delay, 3)
        self.assertFalse(dialog.reconnect)
        self.w.panel = p = PanelEditor(self.w, draft)
        p.show()
        self.wait()
        self.assertEqual(p.target.currentIndex(), 1)
        self.assertEqual(p.changes(), {"delay": 3})
        self.assertEqual(self.w.session.clients[1].panel["delay"], 0)
        self.assertEqual(p.preview.text(), "IMPORT PREVIEW")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
            p.confirm()
        self.assertEqual(p.changes(), {"delay": 3})
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            p.confirm()
        self.wait()
        self.assertEqual(self.w.session.clients[1].panel["delay"], 3)
        self.assertEqual(self.w.session.clients[0].panel["delay"], 0)
        self.assertEqual(
            [r.reason for r in self.w.session.history.list("DEMO-R")],
            ["Verified edit", "Before edit"],
        )
        p.reject()

    def test_model_mismatch_blocks_staging_and_panel_import_even_with_same_serial(self):
        layout = simulated()
        layout.devices["Left"] = replace(layout.devices["Left"], model="A8H")
        self.assertEqual(Positions.from_layout(layout), Positions.from_layout(simulated()))
        original = self.w.pair
        with patch("adamcontroller.layoutui.simulated", return_value=layout):
            dialog = LayoutDialog(self.w)
            state, cells, action = dialog.tiles["Left"]
            self.assertEqual(state.text(), "MODEL DIFFERS")
            self.assertIn("A8H", cells[0].text())
            self.assertFalse(action.isEnabled())
            dialog.stage("Left")
            self.assertIsNone(dialog.preview)
            self.w.pair = (replace(original[0], model="A8H-L"), original[1])
            dialog = LayoutDialog(self.w)
            self.assertTrue(dialog.tiles["Left"][2].isEnabled())
            self.w.pair = original
            dialog.stage("Left")
            self.assertIsNone(dialog.preview)
            self.w.pair = (replace(original[0], model="A8H"), original[1])
            dialog.stage("Left")
            draft = dialog.preview
            self.assertEqual(draft.model, "A8H")
            self.assertTrue(draft.matches(self.w.pair[0]))
            self.assertFalse(draft.matches(replace(self.w.pair[0], serial="OTHER")))
        self.w.pair = original
        self.w.panel = p = PanelEditor(self.w, draft)
        p.show()
        self.wait()
        self.assertEqual(p.changes(), {})
        self.assertFalse(p.apply.isEnabled())
        self.assertEqual(self.w.session.clients[0].panel["delay"], 0)
        p.reject()

    def test_inactive_voicing_and_unknown_serial_block_import(self):
        self.w.dispatch("set_voicing", "UNR")
        self.wait()
        with self.assertRaises(ValueError):
            DelayPreview("A", 101, "invalid")
        with self.assertRaises(ValueError):
            DelayPreview("A", 10, "invalid", "Sub8 PRO")
        dialog = LayoutDialog(self.w)
        dialog.stage("Left")
        self.w.panel = p = PanelEditor(self.w, dialog.preview)
        p.show()
        self.wait()
        self.assertFalse(p.apply.isEnabled())
        self.assertEqual(p.compatible(), {})
        p.reset()
        p.reject()

    def test_reversed_addresses_reordered_with_devices(self):
        self.connect([VirtualSpeaker("DEMO-R", -20), VirtualSpeaker("DEMO-L", -10)])
        self.assertEqual(self.w.addresses, ["192.0.2.2", "192.0.2.1"])
        self.assertEqual(self.w.pair[0].serial, "DEMO-L")
        self.assertEqual(self.settings.value("endpoint0"), "192.0.2.2")
        self.assertEqual(self.w.position_source, "ADAM Control")

    def test_single_and_live_layout_import_pin_and_clear(self):
        self.connect([VirtualSpeaker("DEMO-R", -20)])
        self.assertEqual(self.w.sides, ("Right",))
        with patch.object(vendor, "load", return_value=simulated()):
            dialog = LayoutDialog(self.w)
            self.assertFalse(dialog.tiles["Left"][2].isEnabled())
            self.assertTrue(dialog.tiles["Right"][2].isEnabled())
            dialog.stage("Left")
            self.assertIsNone(dialog.preview)
            dialog.binding.setCurrentIndex(dialog.binding.findData("import"))
            dialog.save_positions()
            self.assertTrue(dialog.reconnect)
            self.assertEqual(Positions.load(self.settings), Positions.from_layout(simulated()))
            dialog = LayoutDialog(self.w)
            dialog.binding.setCurrentIndex(dialog.binding.findData("auto"))
            dialog.save_positions()
            self.assertEqual(Positions.load(self.settings), Positions())
        self.assertFalse(self.w.enabled)

    def test_local_position_overrides_active_system_and_blocks_misplaced_preview(self):
        Positions().assign("Left", "DEMO-R").save(self.settings)
        self.connect([VirtualSpeaker("DEMO-R", -20)])
        self.assertEqual(self.w.sides, ("Left",))
        with patch.object(vendor, "load", return_value=simulated()):
            dialog = LayoutDialog(self.w)
            self.assertFalse(dialog.tiles["Right"][2].isEnabled())
            dialog.stage("Right")
            self.assertIsNone(dialog.preview)
        with patch.object(vendor, "load", side_effect=ValueError("Bad system")):
            dialog = LayoutDialog(self.w)
            self.assertIsNone(dialog.source)
            self.assertFalse(dialog.tiles["Left"][2].isEnabled())

    def test_user_entered_order_and_manual_pair(self):
        self.connect([VirtualSpeaker("DEMO-R", -20), VirtualSpeaker("DEMO-L", -10)], use=False)
        self.assertEqual(self.w.pair[0].serial, "DEMO-R")
        with patch.object(vendor, "load", return_value=simulated()):
            d = LayoutDialog(self.w)
            d.binding.setCurrentIndex(d.binding.findData("reverse"))
            d.save_positions()
            self.assertEqual(Positions.load(self.settings), Positions.from_layout(simulated()))

    def test_idle_notification_is_followed_by_read_with_poll_timer_stopped(self):
        device = VirtualSpeaker("DEMO-L", -16)
        device.subscribe_events = lambda: 7
        hints = []
        device.take_events = lambda: hints.pop(0) if hints else frozenset()
        self.connect([device])
        self.assertEqual(self.w.subscriptions, (7,))
        self.assertFalse(self.w.pair[0].mute)
        self.w.monitor_event(("wrong",), {"mute"})
        self.assertFalse(self.w.busy)
        device.set_mute(True)
        hints.append(frozenset({"mute", "input"}))
        self.wait(lambda: self.w.pair[0].mute)
        self.assertEqual(self.w.last_event, "input, mute")
        self.assertFalse(self.w.enabled)
        self.assertFalse(self.w.timer.isActive())
        self.w.connect_pair(None)
        self.wait()
        self.assertFalse(self.w.live)
        self.assertEqual(self.w.subscriptions, ())
