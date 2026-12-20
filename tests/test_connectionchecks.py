"""Check-only pairing and integration diagnostics never require a microphone."""

import os
import tempfile
import unittest
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from adamcontroller.automation import Gateway, snapshot
from adamcontroller.connectionui import connection_status, export_status
from adamcontroller.pairingpage import CHECK_PAGE
from adamcontroller.phone import PhoneServer
from adamcontroller.stereo import Channel
from adamcontroller.window import Controller
from tests import test_phone


class ConnectionCheck(unittest.TestCase):
    def test_check_only_listener_rejects_audio_even_with_valid_session(self):
        client = test_phone.PhonePairing()
        client.setUpClass()
        server = PhoneServer(test_phone.HOST, 0, client.context, check_only=True)
        self.addCleanup(server.stop)
        server.configure(test_phone.TASK)
        client.service = server.start()
        client.address = urlsplit(server.url)
        client.invite = client.token = client.address.fragment
        self.assertEqual(client.call("/"), (200, CHECK_PAGE))
        self.assertNotIn(b"getUserMedia", CHECK_PAGE)
        self.assertNotIn(b"/take", CHECK_PAGE)
        self.assertEqual(client.call("/pair", {}, token="wrong")[0], 401)
        self.assertEqual(set(server.connection_steps()), {"/"})
        client.pair()
        self.assertEqual(client.call("/pair", {}, token=client.invite)[0], 401)
        self.assertEqual(client.call("/task", {})[1]["task"], test_phone.TASK)
        self.assertEqual(client.call("/take", b"no audio", meta={})[0], 404)
        self.assertEqual(client.call("/clock", {})[0], 404)
        self.assertEqual(set(server.connection_steps()), {"/", "/pair", "/task"})
        payload = client.call("/task", {})[1]
        self.assertEqual(client.call("/display", {"receipt": payload["receipt"]})[0], 200)
        self.assertIn("/display", server.connection_steps())
        self.assertIn("Audio disabled", server.progress())
        self.assertEqual(client.call("/take", b"no audio", meta={})[0], 404)
        self.assertIsNone(server.poll())

    def test_fresh_stale_and_mismatched_status_without_exporting_secrets(self):
        g = Gateway(False, ephemeral=True)
        self.addCleanup(g.close)
        pair = (Channel("A7V", "PRIVATE-ID", -4, False, False, "XLR", "Ext"),)
        owner = SimpleNamespace(
            automation=SimpleNamespace(gateway=g, http=object(), osc=None),
            pair=pair,
            sides=("Left",),
            live=True,
            dimmed=False,
            monitor_log=SimpleNamespace(stale=False),
            midi=SimpleNamespace(port=None),
            browser=SimpleNamespace(remote=None),
        )
        self.assertIn("No current", connection_status(owner)["Controller status"])
        data = snapshot(pair, True, False, owner.sides)
        g.publish(data, monotonic())
        report = connection_status(owner)
        self.assertIn("Live matches", report["Controller status"])
        self.assertIn("read only", report["Controller status"])
        steps = {"/": 0, "/pair": 3, "/task": 4}
        phone = SimpleNamespace(connection_steps=lambda: steps)
        self.assertIn("Display unconfirmed", connection_status(owner, phone)["Phone check"])
        steps["/display"] = 4.125
        with patch("adamcontroller.connectionui.monotonic", return_value=6):
            self.assertIn(
                "Display confirmed (125 ms", connection_status(owner, phone)["Phone check"]
            )
        steps["/display"] = 4.002
        with patch("adamcontroller.connectionui.monotonic", return_value=64.001):
            self.assertIn("Display confirmed", connection_status(owner, phone)["Phone check"])
        with patch("adamcontroller.connectionui.monotonic", return_value=64.002):
            self.assertIn("over 1 min", connection_status(owner, phone)["Phone check"])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "report.json"
            export_status(path, report)
            for private in (g.token, "PRIVATE-ID", "127.0.0.1"):
                self.assertNotIn(private, path.read_text())
            with self.assertRaises(FileExistsError):
                export_status(path, report)
        g.publish(dict(data, left_db=2), monotonic())
        self.assertIn("differ", connection_status(owner)["Controller status"])
        g.publish(data, monotonic() - 60)
        self.assertIn("No current", connection_status(owner)["Controller status"])
        self.assertIsNone(g.take())

    def test_offline_window_is_single_and_passive(self):
        app = QApplication.instance() or QApplication([])
        with (
            tempfile.TemporaryDirectory() as d,
            patch("adamcontroller.window.Integrations"),
            patch.object(Controller, "make_tray"),
            patch("adamcontroller.history._default_path", return_value=Path(d) / "history"),
            patch("socket.socket", side_effect=AssertionError),
            patch("adamcontroller.audioio.audio_api", side_effect=AssertionError),
        ):
            w = Controller(settings=QSettings(d + "/test.ini", QSettings.IniFormat))
            try:
                w.connections_action.trigger()
                dialog = w.connection_checks
                dialog.resize(540, 440)
                dialog.tabs.setCurrentIndex(1)
                app.processEvents()
                self.assertIsNone(dialog.phone.server)
                self.assertTrue(dialog.phone.check_only)
                self.assertFalse(dialog.phone.static.isVisible())
                w.connections_action.trigger()
                self.assertIs(dialog, w.connection_checks)
                dialog.reject()
                self.assertIsNone(w.connection_checks)
                self.assertFalse(dialog.timer.isActive())
            finally:
                w.close()
                w.shutdown()
                w.deleteLater()
                app.processEvents()
