"""Offscreen approval manager with a real broker and no sockets or browser launches."""

import errno
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton

from adamcontroller.remote import Remote
from adamcontroller.remoteui import RemoteDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window, press_focused


class _Bridge:
    def __init__(self):
        self.now = 10
        self.enabled = True
        self.remote = self.server = None
        self.calls = []

    def label(self):
        return "Private listener name · Demo A7V"

    def available(self):
        return self.enabled

    def start(self, host, port, cert, key):
        self.calls.append((host, port, cert, key))
        if port == 33001:
            raise OSError("private-path.pem")
        self.remote = Remote(clock=lambda: self.now)
        scheme = "https"
        self.server = SimpleNamespace(url=f"{scheme}://{host}:{port or 33002}")

    def stop(self):
        if self.remote:
            self.remote.close()
        self.remote = self.server = None


class RemoteManagerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.remote.RemoteServer.start",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.launch = self.enterContext(
            patch.object(QDesktopServices, "openUrl", return_value=True)
        )
        self.clip = self.enterContext(patch.object(QApplication, "clipboard")).return_value
        self.bridge = _Bridge()
        self.addCleanup(self.bridge.stop)
        self.d = d = RemoteDialog(self.bridge)
        self.addCleanup(dispose_window, d)
        d.setStyleSheet(STYLE + d.styleSheet())
        d.show()
        d.activateWindow()
        self.app.processEvents()

    def invitation(self):
        self.clip.setText.reset_mock()
        self.d.copy.click()
        self.clip.setText.assert_called_once()
        link = self.clip.setText.call_args.args[0]
        self.assertTrue(link.startswith(self.bridge.server.url + "/#"))
        return link.split("#")[1]

    def pair(self, invite=None):
        code, client = self.bridge.remote.request("/pair", {"invite": invite or self.invitation()})
        self.assertEqual(code, 200)
        self.d.refresh()
        self.assertFalse(self.d.copy.isEnabled())
        self.assertIn(client["id"], self.d.rows)
        return client

    def test_port_collision_shows_service_and_keeps_retry_available(self):
        d = self.d
        d.port.setValue(8766)
        with patch.object(self.bridge, "start", side_effect=OSError(errno.EADDRINUSE, "private")):
            d.start.click()
        d.refresh()
        self.assertEqual(d.badge.text(), "NOT STARTED")
        self.assertIn("Browser port 8766 is in use", d.note.text())
        self.assertNotIn("private", d.note.text())
        self.assertTrue(d.start.isEnabled())
        self.assertFalse(d.stop.isVisible())
        d.start.click()
        self.assertIn("RUNNING", d.badge.text())

    def test_off_by_default_port_error_recovery_and_explicit_launch(self):
        d = self.d
        self.assertFalse(d.lan.isChecked())
        self.assertFalse(d.tabs.isTabEnabled(1))
        self.assertFalse(d.tabs.isTabEnabled(2))
        self.assertEqual(d.port.value(), 0)
        self.assertEqual(d.port.text(), "Automatic")
        image = d.port.grab().toImage()
        ratio = image.devicePixelRatio()
        # Exclude the frame and arrows. A correctly sized spin box can still
        # render a completely blank editor at the automatic port setting.
        self.assertTrue(
            any(
                image.pixelColor(x, y).lightness() > 150
                for x in range(int(6 * ratio), int(image.width() - 24 * ratio))
                for y in range(int(5 * ratio), int(image.height() - 5 * ratio))
            )
        )
        self.assertEqual(self.bridge.calls, [])
        self.bridge.enabled = False
        d.refresh()
        self.assertFalse(d.start.isEnabled())
        self.bridge.enabled = True
        d.refresh()
        d.port.setValue(80)
        d.start.click()
        self.assertEqual(self.bridge.calls, [])
        d.port.setValue(33001)
        d.start.click()
        self.assertIn("Could not start", d.note.text())
        self.assertNotIn("private-path", d.note.text())
        self.assertIsNone(self.bridge.remote)
        d.port.setValue(0)
        d.start.click()
        self.assertEqual(self.bridge.calls[-1], ("127.0.0.1", 0, "", ""))
        self.assertEqual(d.address.text(), "https://127.0.0.1:33002")
        self.assertFalse(d.code.isVisible())
        self.launch.assert_not_called()
        self.clip.setText.assert_not_called()
        self.launch.return_value = False
        d.open_browser.click()
        self.assertIn("Copy link", d.note.text())
        invite = self.launch.call_args.args[0].fragment()
        self.assertEqual(invite, self.invitation())
        self.pair(invite)
        d.open_browser.click()
        self.launch.assert_called_once()

    def test_keyboard_approval_downgrade_hide_show_and_revoke(self):
        d = self.d
        d.start.setFocus()
        self.app.processEvents()
        self.assertIs(self.app.focusWidget(), d.start)
        press_focused(Qt.Key_Space)
        session = self.bridge.remote
        client = self.pair()
        d.tabs.setCurrentIndex(1)
        buttons = d.rows[client["id"]]
        self.assertIn("Pending", buttons.status.text())
        buttons.view.setFocus()
        self.app.processEvents()
        self.assertIs(self.app.focusWidget(), buttons.view)
        press_focused(Qt.Key_Space)
        self.assertEqual(session.clients()[0]["permission"], "view")
        self.assertFalse(buttons.view.isEnabled())
        buttons.control.click()
        self.assertEqual(session.clients()[0]["permission"], "control")
        self.assertFalse(buttons.control.isEnabled())
        buttons.view.click()
        self.assertEqual(session.clients()[0]["permission"], "view")
        d.done_button.click()
        self.assertFalse(d.timer.isActive())
        self.assertFalse(session.closed)
        self.bridge.now += 9
        d.show()
        self.app.processEvents()
        self.assertTrue(d.timer.isActive())
        self.assertIn("9 s ago", buttons.status.text())
        buttons.revoke.click()
        self.assertEqual(session.request("/status", {}, client["token"])[0], 401)
        self.assertFalse(d.rows)
        d.stop.click()
        self.assertTrue(session.closed)
        self.assertFalse(d.copy.isEnabled())
        self.assertFalse(d.save.isEnabled())
        self.assertEqual(d.tabs.currentIndex(), 0)

    def test_limits_expiry_and_old_controls_cannot_approve_a_reused_number(self):
        d = self.d
        d.start.click()
        first = self.invitation()
        d.invite.click()
        session = self.bridge.remote
        self.assertEqual(session.request("/pair", {"invite": first})[0], 401)
        self.bridge.now += 121
        d.refresh()
        self.assertFalse(d.copy.isEnabled())
        for _ in range(4):
            d.invite.click()
            self.pair()
        self.assertFalse(d.invite.isEnabled())
        d.rows[2].revoke.click()
        self.assertTrue(d.invite.isEnabled())
        self.assertEqual(set(d.rows), {1, 3, 4})
        old = d.rows[1]
        self.bridge.stop()
        self.bridge.start("127.0.0.1", 0, "", "")
        d.refresh()
        d.invite.click()
        self.assertEqual(self.pair()["id"], 1)
        old.control.click()
        self.assertEqual(self.bridge.remote.clients()[0]["permission"], "pending")
        self.bridge.now += 300
        d.refresh()
        self.assertFalse(d.rows)

    def test_clear_partial_pem_and_use_automatic_lan_https(self):
        d = self.d
        d.lan.click()
        d.host.setText("192.168.50.2")
        d.key.setText("discarded.key")
        d.start.click()
        self.assertFalse(self.bridge.calls)
        next(b for b in d.files.findChildren(QPushButton) if b.text() == "Use automatic HTTPS").click()
        d.start.click()
        self.assertEqual(self.bridge.calls, [("192.168.50.2", 0, "", "")])
        self.assertTrue(d.address.text().startswith("https://"))
        self.assertTrue(d.code.isVisible())

    def test_private_address_custom_pem_pair_and_qr_clears_after_use(self):
        d = self.d
        d.lan.click()
        d.host.setText("192.168.50.2")
        files = {b.accessibleName(): b for b in d.files.findChildren(QPushButton)}
        with patch.object(
            QFileDialog, "getOpenFileName", side_effect=[("cert.pem", ""), ("key.pem", "")]
        ):
            files["Browse for certificate chain"].click()
            d.start.click()
            self.assertFalse(self.bridge.calls)
            files["Browse for private key"].click()
        for address in ("", "0.0.0.0", "127.0.0.2", "192.0.2.10", "invalid"):
            d.host.setText(address)
            d.start.click()
            self.assertFalse(self.bridge.calls)
        d.host.setText("192.168.50.2")
        d.start.click()
        self.assertEqual(self.bridge.calls[-1], ("192.168.50.2", 0, "cert.pem", "key.pem"))
        self.assertTrue(d.code.isVisible())
        self.assertFalse(d.code.pixmap().isNull())
        self.assertFalse(d.open_browser.isVisible())
        self.pair()
        self.assertFalse(d.code.isVisible())
        self.assertTrue(d.code.pixmap().isNull())
        with patch("adamcontroller.remoteui._qr", side_effect=ImportError):
            d.invite.click()
        self.assertIn("QR unavailable", d.note.text())
        self.pair()
        d.stop.click()
        self.assertFalse(d.lan.isChecked())
        d.start.click()
        self.assertEqual(self.bridge.calls[-1], ("127.0.0.1", 0, "", ""))
        self.launch.assert_not_called()

    def test_report_matches_broker_omits_secrets_and_never_overwrites(self):
        d = self.d
        d.start.click()
        invite = self.invitation()
        client = self.pair(invite)
        d.rows[client["id"]].view.click()
        d.tabs.setCurrentIndex(2)
        log = d.log.toPlainText()
        self.assertIn("Browser 1", log)
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "remote.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            d.save.click()
            text = path.read_text("utf-8")
            self.assertEqual(json.loads(text), self.bridge.remote.report())
            for private in (invite, client["token"], "127.0.0.1", "Private listener"):
                self.assertNotIn(private, text + log)
            self.bridge.now += 2
            d.save.click()
            self.assertIn("Existing files", d.note.text())
            self.assertEqual(path.read_text("utf-8"), text)
        d.stop.click()
        self.assertFalse(d.log.toPlainText())

    def test_switching_sessions_while_choosing_export_path_cancels_write(self):
        d = self.d
        d.start.click()
        d.tabs.setCurrentIndex(2)
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "remote.json"

        def changed(*args, **kwargs):
            self.bridge.stop()
            self.bridge.start("127.0.0.1", 0, "", "")
            return str(path), ""

        with patch.object(QFileDialog, "getSaveFileName", side_effect=changed):
            d.save.click()
        self.assertFalse(path.exists())
        self.assertIn("Session changed", d.note.text())
        d.refresh()
        self.assertEqual(d.tabs.currentIndex(), 0)
        self.assertFalse(d.copy.isEnabled())

    def test_small_window_keyboard_access_and_stable_idle_frames(self):
        d = self.d
        d.resize(560, 460)
        d.start.click()
        self.pair()
        for idx in range(3):
            d.tabs.setCurrentIndex(idx)
            d.stop.setFocus()
            self.app.processEvents()
            self.app.processEvents()
            scroll = d.tabs.widget(idx)
            self.assertEqual(scroll.horizontalScrollBar().maximum(), 0, idx)
            self.assertTrue(d.rect().contains(d.stop.geometry()))
            self.assertTrue(d.rect().contains(d.done_button.geometry()))
            before = d.grab().toImage()
            for _ in range(3):
                d.refresh()
                self.app.processEvents()
            self.assertEqual(before, d.grab().toImage(), idx)

    def test_wide_controls_in_compact_window_wrap_address_and_client_actions(self):
        d = self.d
        # Force the wide-font layout even on a platform with narrow glyphs.
        d.invite.setMinimumWidth(420)
        d.resize(560, 460)
        d.start.click()
        client = self.pair()
        buttons = d.rows[client["id"]]
        for button in (buttons.view, buttons.control, buttons.revoke):
            button.setMinimumWidth(180)
        d.refresh()
        for idx in (0, 1):
            d.tabs.setCurrentIndex(idx)
            self.app.processEvents()
            self.app.processEvents()
            scroll = d.tabs.widget(idx)
            self.assertEqual(scroll.horizontalScrollBar().maximum(), 0, idx)
            if idx == 0:
                self.assertGreater(d.invite.y(), d.address.y())
                self.assertGreaterEqual(d.address.width(), d.address.minimumSizeHint().width())
            else:
                self.assertGreater(buttons.revoke.y(), buttons.control.y())
