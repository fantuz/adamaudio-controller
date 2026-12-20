"""Loopback to the desktop worker and back, with only in-memory Demo channels."""

import json
import os
import re
import socket
import struct
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel

from adamcontroller.homeassistant import home_assistant_dashboard, home_assistant_yaml
from adamcontroller.session import Result
from adamcontroller.window import Controller
from tests.test_automation import http_call


class DesktopAutomation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch.dict(os.environ))
        os.environ.pop("ADAM_CONTROLLER_TOKEN", None)
        for name in (
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
            "adamcontroller.audioio.audio_api",
            "PySide6.QtWidgets.QApplication.beep",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.w = Controller(smoke=True)
        self.addCleanup(self.w.close)
        self.w.show()
        self.service = self.w.automation
        self.wait(lambda: self.w.pair and self.service.read_at is not None)
        self.assertFalse(self.w.live)

    def wait(self, condition):
        end = time.monotonic() + 5
        while not condition() and time.monotonic() < end:
            QTest.qWait(10)
        self.assertTrue(condition())

    def call(self, payload=None):
        return http_call(self.service.http, self.service.gateway.token, payload)

    def test_off_by_default_dialog_export_and_stop(self):
        s = self.service
        self.assertFalse(s.timer.isActive())
        self.assertIsNone(s.gateway)
        self.w.automation_action.trigger()
        d = s.dialog
        self.assertFalse(d.allow.isChecked())
        self.assertFalse(d.export.isEnabled())
        self.assertFalse(d.dashboard.isEnabled())
        self.assertFalse(d.enable_osc.isChecked())
        self.assertFalse(d.osc_port.isEnabled())
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            d.port.setValue(sock.getsockname()[1])
        d.start.click()
        self.assertEqual(d.badge.text(), "READ ONLY")
        self.assertFalse(self.call()[1]["controls"])
        self.assertIsNone(s.osc)
        self.assertEqual(self.call('{"action":"step","value":1}')[0], 403)
        token = s.gateway.token
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "package.yaml"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                d.export.click()
            data = path.read_text(encoding="utf8")
            self.assertEqual(data, home_assistant_yaml(d.port.value()))
            self.assertNotIn(token, data)
            self.assertNotIn("rest_command:", data)
        d.close()
        self.assertTrue(s.timer.isActive())
        self.w.automation_action.trigger()
        d.start.click()
        self.assertFalse(s.timer.isActive())
        self.assertFalse(d.copy.isEnabled())
        self.assertFalse(d.dashboard.isEnabled())
        self.assertIsNone(s.gateway)
        self.assertNotIn(token, self.w.settings.allKeys())
        s.start(0)
        self.assertNotEqual(token, s.gateway.token)

    def test_export_read_only_dashboard_and_preserve_existing_yaml(self):
        s = self.service
        s.show()
        s.start(0, controls=True)
        d = s.dialog
        self.assertTrue(d.dashboard.isEnabled())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dashboard.yaml"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                d.dashboard.click()
                self.assertIn("Read-only dashboard saved", d.message.text())
                text = path.read_text(encoding="utf-8")
                self.assertEqual(text, home_assistant_dashboard())
                self.assertNotIn(s.gateway.token, text)
                self.assertNotIn("rest_command", text)
                path.write_bytes(b"keep my configuration")
                for button in (d.dashboard, d.export):
                    button.click()
                    self.assertIn("already exists", d.message.text())
                    self.assertEqual(path.read_bytes(), b"keep my configuration")
            with patch.object(QFileDialog, "getSaveFileName", return_value=("", "")):
                d.dashboard.click()
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_cancel_export_if_desktop_service_changes_during_save_dialog(self):
        s = self.service
        s.show()
        s.start(0)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dashboard.yaml"

            def stop_during_dialog(*args, **kwargs):
                s.stop()
                return str(path), ""

            with patch.object(QFileDialog, "getSaveFileName", side_effect=stop_during_dialog):
                s.dialog.dashboard.click()
            self.assertFalse(path.exists())
            self.assertIn("Session changed", s.dialog.message.text())

    def test_completed_readback_visible_without_an_extra_event_loop_turn(self):
        self.service.start(0, controls=True)
        self.service.timer.stop()
        channels = tuple(replace(ch, mute=True) for ch in self.w.pair)
        self.w.result(Result("set_mute", channels=channels, enabled=True))
        self.assertTrue(self.call()[1]["muted"])

    def test_home_assistant_actions_through_desktop(self):
        self.service.start(0, controls=True)
        package = home_assistant_yaml(self.service.http.port, True)
        requests = re.findall("    payload: '([^']+)'", package)
        self.assertEqual(len(requests), 6)
        initial = self.w.pair
        expected = ["step", "step", "mute", "mute", "dim", "dim"]
        for action, request in zip(expected, requests):
            count = self.w.monitor_log.completed
            self.assertEqual(self.call(request)[0], 202)
            self.wait(lambda: self.w.monitor_log.completed > count and not self.w.busy)
            code, data = self.call()
            self.assertEqual(code, 200)
            self.assertEqual(data["mode"], "demo")
            value = json.loads(request)["value"]
            if action == "step":
                self.assertEqual(data["right_db"], -9 if value < 0 else -8.5)
            else:
                self.assertEqual(data[action + "d" if action == "mute" else "dimmed"], value)
        self.assertEqual(self.w.pair, initial)
        self.assertFalse(self.w.dimmed)

    def test_osc_to_http_and_shared_slot(self):
        s = self.service
        s.start(0, 0, True)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.settimeout(2)
            msg = (
                b"/adam/step\0\0,si\0"
                + s.gateway.token.encode("ascii")
                + bytes(4)
                + struct.pack("!i", -1)
            )
            udp.sendto(msg, ("127.0.0.1", s.osc.port))
            reply, _ = udp.recvfrom(1024)
            self.assertEqual(struct.unpack("!i", reply[-4:])[0], 202)
        self.assertEqual(self.call('{"action":"step","value":1}')[0], 409)
        self.wait(lambda: self.w.pair[0].level == -19)
        self.assertEqual(self.call()[1]["left_db"], -9.5)

    def test_local_action_cancels_remote_action_between_ticks(self):
        s = self.service
        s.start(0, controls=True)
        s.timer.stop()
        self.assertEqual(self.call('{"action":"mute","value":false}')[0], 202)
        self.w.mute.click()
        self.wait(lambda: not self.w.busy)
        s.tick()
        self.assertFalse(self.w.busy)
        self.assertTrue(self.call()[1]["muted"])

    def test_pending_action_cannot_follow_target(self):
        s = self.service
        s.start(0, 0, True)
        previous = s.gateway
        self.assertEqual(self.call('{"action":"mute","value":true}')[0], 202)
        self.w.switch_demo("A8H")
        self.wait(lambda: not self.w.busy)
        self.assertIsNone(previous.take())
        self.assertIsNone(s.gateway)
        self.assertIsNone(s.osc)
        self.assertFalse(s.timer.isActive())
        self.assertEqual(self.w.pair[0].model, "A8H")
        self.assertFalse(self.w.pair[0].mute)

    def test_no_control_for_live_or_lab(self):
        self.w.live = True
        self.w.loopback = True
        self.w.timer.stop()
        self.service.show()
        self.assertFalse(self.service.dialog.allow.isEnabled())
        with self.assertRaises(ValueError):
            self.service.start(0, controls=True)
        self.service.start(0)
        self.assertEqual(self.call()[1]["mode"], "live")
        self.assertEqual(self.call('{"action":"mute","value":true}')[0], 403)
        self.service.read_at -= 8
        self.service.tick()
        self.assertEqual(self.call()[0], 503)

    def test_no_control_for_locked_or_stale_session(self):
        self.service.start(0, controls=True)
        self.w.locked = True
        self.service.tick()
        self.assertEqual(self.call('{"action":"dim","value":true}')[0], 409)
        self.w.locked = False
        self.w.monitor_log.stale = True
        self.service.tick()
        self.assertEqual(self.call()[0], 503)
        self.w.monitor_log.stale = False
        self.w.pair = None
        self.service.tick()
        self.assertEqual(self.call()[0], 503)

    def test_recheck_permission_on_delivery(self):
        self.service.start(0, controls=True)
        self.assertEqual(self.call('{"action":"mute","value":true}')[0], 202)
        self.w.locked = True
        self.service.tick()
        self.assertFalse(self.w.busy)
        self.assertFalse(self.w.pair[0].mute)

    def test_conflict_rolls_back_both_listeners(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as busy:
            busy.bind(("127.0.0.1", 0))
            with self.assertRaises(OSError):
                self.service.start(0, busy.getsockname()[1], True)
        self.assertIsNone(self.service.gateway)
        self.assertIsNone(self.service.http)
        self.assertFalse(self.service.timer.isActive())

    def test_busy_ports_show_failed_service_no_fallback_and_exact_retry(self):
        s = self.service
        s.show()
        d = s.dialog
        d.enable_osc.setChecked(True)
        self.app.processEvents()
        width = d.width()
        text = " ".join(label.text() for label in d.findChildren(QLabel))
        self.assertIn("HTTPS API requires a bearer token", text)
        self.assertIn("Tools → Browser remote", text)

        def failed(field, endpoint):
            d.start.click()
            self.app.processEvents()
            self.assertEqual(d.badge.text(), "NOT STARTED")
            self.assertIn(endpoint, d.address.text())
            self.assertIn("in use", d.address.text())
            self.assertIn("retry", d.address.text())
            self.assertEqual(field.lineEdit().selectedText(), str(field.value()))
            self.assertLessEqual(d.width(), width)
            self.assertLessEqual(
                d.address.heightForWidth(d.address.width()), d.address.height() + 1
            )
            self.assertEqual(d.start.text(), "Start")
            self.assertFalse(d.copy.isEnabled() or d.export.isEnabled() or d.dashboard.isEnabled())
            self.assertIsNone(s.gateway)
            self.assertIsNone(s.http)
            self.assertIsNone(s.osc)
            self.assertFalse(s.timer.isActive())

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.bind(("127.0.0.1", 0))
            osc_port = udp.getsockname()[1]
            d.osc_port.setValue(osc_port)
            with socket.socket() as tcp:
                tcp.bind(("127.0.0.1", 0))
                tcp.listen()
                port = tcp.getsockname()[1]
                d.port.setValue(port)
                failed(d.port, f"HTTPS port {port}")
                d.close()
                s.show()
                self.assertIn(f"HTTPS port {port}", d.address.text())
            failed(d.osc_port, f"OSC port {osc_port}")
            self.assertIn("HTTPS is off", d.address.text())
            with socket.socket() as released:
                released.bind(("127.0.0.1", port))
        d.start.click()
        self.assertEqual((s.http.port, s.osc.port), (port, osc_port))
        self.assertEqual(d.badge.text(), "READ ONLY")
        self.assertIn(f"https://127.0.0.1:{port}/v1/status", d.address.text())
        self.assertNotIn("Not started", d.address.text())
        self.assertEqual(http_call(s.http, "")[0], 401)
        self.assertEqual(self.call()[0], 200)
        d.start.click()
        self.assertEqual(d.badge.text(), "STOPPED")

    def test_idle_frames_and_focus_during_status_polls(self):
        self.service.show()
        self.service.start(0, 0, True)
        d = self.service.dialog
        QTest.qWait(150)
        frame = d.grab().toImage()
        focus = d.focusWidget()
        count = self.w.monitor_log.completed
        for _ in range(12):
            self.assertEqual(self.call()[0], 200)
            QTest.qWait(35)
            self.assertEqual(frame, d.grab().toImage())
            self.assertIs(focus, d.focusWidget())
        self.assertEqual(count, self.w.monitor_log.completed)

    def test_shutdown_closes_both_services(self):
        s = self.service
        s.start(0, 0, True)
        old = s.gateway
        self.w.close()
        self.assertFalse(s.timer.isActive())
        self.assertIsNone(s.gateway)
        self.assertEqual(old.request(old.token, "status")[0], 503)
