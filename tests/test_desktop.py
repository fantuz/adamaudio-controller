"""Tests for controller appearance, safe Demo selection and passive telemetry."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.dashboard import MonitorLog
from adamcontroller.desktop import DesktopOptions, load_keys
from adamcontroller.explorer import Node, Snapshot
from adamcontroller.protocol import distinct_targets
from adamcontroller.session import Result
from adamcontroller.stereo import Channel
from adamcontroller.window import Controller


class LogTests(unittest.TestCase):
    @patch("adamcontroller.dashboard.perf_counter_ns", return_value=10**18)
    def test_fast_actions_and_delayed_reply(self, clock):
        log = MonitorLog()
        for action, duration_ns in (
            ("step", 6_942_000),
            ("step", 8_322_000),
            ("poll", 103_500_000),
        ):
            log.begin(action, None)
            clock.return_value += duration_ns
            log.record(Result(action))
            report = log.report("LAB", "Polling")
            self.assertEqual(report["last_ms"], duration_ns / 1_000_000)
            if report["completed"] == 2:
                self.assertEqual(report["median_ms"], 7.632)
        self.assertEqual(report["median_ms"], 8.322)
        self.assertEqual(report["elapsed_s"], 0)

    @patch("adamcontroller.dashboard.perf_counter_ns", return_value=0)
    def test_timing_window_exclusions_and_reset(self, clock):
        log = MonitorLog()
        for ms in range(1, 122):
            log.begin("poll", None)
            clock.return_value += ms * 1_000_000
            log.record(Result("poll"))
        for action in ("discover", "inspect"):
            log.begin(action, None)
            clock.return_value += 1_000_000_000
            log.record(Result(action))
        report = log.report("LAB", "Polling")
        self.assertEqual(report["completed"], 121)
        self.assertEqual(report["elapsed_s"], 9)
        self.assertEqual(report["last_ms"], 121)
        self.assertEqual(report["median_ms"], 61.5)
        log.reset()
        report = log.report("DEMO", "Demo")
        self.assertEqual(report["elapsed_s"], 0)
        self.assertIsNone(report["last_ms"])
        self.assertIsNone(report["median_ms"])

    def test_loopback_unique_ports_only(self):
        local = ("127.0.0.1", 10000)
        self.assertTrue(distinct_targets([local, ("127.0.0.1", 20000)]))
        self.assertFalse(distinct_targets([local, local]))
        self.assertFalse(distinct_targets([local, ("192.0.2.1", 20000)]))
        self.assertFalse(distinct_targets([("127.0.0.2", 1234), ("192.0.2.1", 20000)]))
        self.assertFalse(distinct_targets([("192.0.2.1", 10000), ("192.0.2.1", 20000)]))

    def test_stats_panel_firmware_and_privacy(self):
        log = MonitorLog()
        pair = (Channel("A7V", "EXAMPLE-SERIAL", -18, False, False, "XLR", "Ext"),)
        log.record(Result("connect_single", pair))
        log.begin("panel_read", 0)
        log.record(Result("panel_read", pair, panel={"brightness": 12}))
        snap = Snapshot(
            "192.0.2.55",
            fields={"Serial": "EXAMPLE-SERIAL", "Firmware ID": "0xABCDE000"},
            objects=[
                Node(
                    7,
                    1,
                    "1.1.2.5",
                    1,
                    "Temperature",
                    role="EXAMPLE",
                    reading="28.3 °C (range 0 to 75 °C)",
                ),
                Node(8, 1, "1.1.2.5", 1, "Temperature", reading="Unavailable"),
            ],
            firmware_check={"comparison": "older"},
        )
        log.record(Result("device_info", snapshot=snap))
        log.record(Result("poll", error="Timeout at 192.0.2.55", timeouts=2, read_retries=1))
        data = log.report("OFFLINE", "Polling only")
        self.assertTrue(data["stale"])
        self.assertEqual(data["channels"][0]["firmware"]["package"], "older")
        self.assertEqual(data["channels"][0]["firmware"]["temperatures"], ["28.3 °C"])
        self.assertEqual(data["channels"][0]["firmware"]["readable_sensors"], 1)
        self.assertEqual(data["channels"][0]["panel"]["values"], {"brightness": 12})
        self.assertEqual(
            (data["completed"], data["failed"], data["udp_timeouts"], data["identity_retries"]),
            (4, 1, 2, 1),
        )
        self.assertNotIn("EXAMPLE", json.dumps(data))
        self.assertNotIn("192.0.2.", json.dumps(data))
        log.reset()
        self.assertEqual(log.report("DEMO", "Demo")["changes"], [])


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.s = QSettings(self.tmp + "/config.ini", QSettings.IniFormat)
        self.s.setValue("demoModel", "unsupported")
        self.s.setValue("endpoint0", "192.0.2.10")
        for target in ("socket.socket", "adamcontroller.audioio.audio_api"):
            guard = self.enterContext(patch(target, side_effect=AssertionError))
            self.addCleanup(guard.assert_not_called)
        self.w = Controller(smoke=True, settings=self.s)
        self.addCleanup(self.w.close)
        self.w.show()
        self.wait()

    def wait(self):
        for _ in range(200):
            QTest.qWait(10)
            if not self.w.busy:
                return
        self.fail("Worker did not settle.")

    def test_selector_and_relaunch(self):
        w = self.w
        self.assertEqual(w.demo_model, "A7V")
        for name in ("A4V", "A8H", "A44H", "A77H", "A7V", "A8H"):
            w.demo_picker.textActivated.emit(name)
            self.wait()
            self.assertEqual(w.demo_picker.currentText(), name)
            self.assertEqual(w.badge.text(), "DEMO")
            self.assertEqual([c.model for c in w.pair], [name] * 2)
        w.close()
        self.w = Controller(smoke=True, settings=self.s)
        self.addCleanup(self.w.close)
        self.wait()
        self.assertEqual(self.w.demo_model, "A8H")
        self.assertFalse(self.w.live)
        self.assertEqual(self.s.value("endpoint0"), "192.0.2.10")

    @patch("adamcontroller.dashboard.perf_counter_ns", return_value=0)
    def test_dashboard_displays_small_durations_and_exports_full_precision(self, clock):
        w = self.w
        w.health.click()
        dash = w.dashboard
        for ns, expected in (
            (None, "—"),
            (0, "0.0 ms"),
            (42_123, "<0.1 ms"),
            (6_942_000, "6.9 ms"),
        ):
            with self.subTest(ns=ns):
                w.monitor_log.reset()
                if ns is not None:
                    w.monitor_log.begin("step", None)
                    clock.return_value += ns
                    w.monitor_log.record(Result("step"))
                dash.refresh()
                self.assertEqual(dash.tiles[1].text(), expected)
                out = Path(self.tmp) / "timing.json"
                with patch.object(QFileDialog, "getSaveFileName", return_value=(str(out), "")):
                    dash.export()
                report = json.loads(out.read_text(encoding="utf-8"))
                for key in ("last_ms", "median_ms"):
                    self.assertEqual(report[key], None if ns is None else ns / 1_000_000)

    def test_view_keys_and_dashboard(self):
        w = self.w
        dlg = DesktopOptions(w)
        dlg.boxes[0].setCurrentText("M")
        dlg.accept()
        self.assertFalse(dlg.result())
        dlg.reset()
        dlg.boxes[2].setCurrentText("K")
        dlg.channels[1][0].setText("Studio")
        dlg.toggles["large"].setChecked(True)
        dlg.toggles["light"].setChecked(True)
        dlg.accept()
        self.assertTrue(dlg.result())
        dlg.save()
        w.apply_desktop()
        w.paint_controls()
        self.assertIn("Studio", w.monitors[1].side.text())
        self.assertTrue(w.light_mode)
        self.assertIn(("K", "mute"), load_keys(w.settings))
        w.compact_action.trigger()
        self.assertFalse(w.rear.isVisible())
        self.assertTrue(w.full.isVisible())
        QTest.qWait(50)
        QTest.keyClick(w, Qt.Key_K)
        self.wait()
        self.assertTrue(all(c.mute for c in w.pair))
        w.full.click()
        self.assertTrue(w.rear.isVisible())
        count = w.monitor_log.completed
        w.health.click()
        self.assertTrue(w.dashboard.isVisible())
        w.dashboard.refresh()
        out = Path(self.tmp) / "report.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(out), "")):
            w.dashboard.export()
        self.assertNotIn("DEMO-L", out.read_text())
        self.assertEqual(json.loads(out.read_text())["completed"], count)
        self.assertEqual(w.monitor_log.completed, count)
        w.dashboard.close()
        self.assertFalse(w.dashboard.timer.isActive())
