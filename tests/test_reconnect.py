"""Bounded recovery tested with isolated settings and in-memory monitors only."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from adamcontroller.dialogs import Setup
from adamcontroller.lanui import LanDetails, describe_link
from adamcontroller.reconnect import ConnectionAttempt, VerifiedLink
from adamcontroller.session import ControlOptions, Session, VirtualSpeaker
from adamcontroller.theme import STYLE
from adamcontroller.window import Controller

HOSTS = ("192.0.2.21", "192.0.2.22")


class Isolated(unittest.TestCase):
    def setUp(self):
        self.left = VirtualSpeaker("PRIVATE-A", -10)
        self.right = VirtualSpeaker("PRIVATE-B", -17)
        for monitor in (self.left, self.right):
            monitor.close = Mock()
            for method in ("identify", "set_level", "set_mute", "set_sleep", "set_input"):
                setter = Mock(side_effect=AssertionError("Unexpected command"))
                setattr(monitor, method, setter)
                self.addCleanup(setter.assert_not_called)
        targets = dict(zip(HOSTS, (self.left, self.right)))
        self.factory = self.enterContext(
            patch("adamcontroller.session.Speaker", side_effect=lambda ip, port: targets[ip])
        )
        self.previous = VerifiedLink(
            HOSTS, (self.left.identity(), self.right.identity()), ("Left", "Right")
        )


class RecoveryTests(Isolated):
    def setUp(self):
        super().setUp()
        self.session = Session()
        self.addCleanup(self.session.close)
        self.results = []
        self.session.finished.connect(self.results.append)
        self.attempt = ConnectionAttempt(self.previous)
        self.attempt.cancel.wait = Mock()

    def run_attempt(self, addresses=HOSTS):
        self.session.run("connect", list(addresses), 0, ControlOptions(connection=self.attempt))
        result = self.results[-1]
        self.assertFalse(result.enabled or result.recovery)
        return result

    def test_second_identity_misses_then_complete_read_recovers(self):
        self.right.identity = Mock(
            side_effect=[TimeoutError("private"), self.previous.identities[1]]
        )
        result = self.run_attempt()
        self.assertFalse(result.error)
        self.assertEqual([c.level for c in result.channels], [-10, -17])
        self.attempt.cancel.wait.assert_called_once_with(5)
        self.assertEqual(self.factory.call_count, 4)
        report = self.attempt.report()
        self.assertIn("Right · Identity  Timeout", describe_link(report))
        self.assertIn("Left · Status  OK", describe_link(report))
        self.assertEqual(report["attempts"], 2)
        for secret in (*HOSTS, "private"):
            self.assertNotIn(secret, json.dumps(report).lower())
        with self.assertRaisesRegex(RuntimeError, "locked"):
            self.session.execute("set_mute", True)

    def test_status_timeout_exhaustion_closes_both_sockets(self):
        self.right.mute = Mock(side_effect=TimeoutError("secret"))
        result = self.run_attempt()
        self.assertIn("Right · Status timed out", result.error)
        self.assertEqual(self.attempt.cancel.wait.call_args_list, [call(5), call(15)])
        self.assertEqual(self.factory.call_count, 6)
        self.assertIsNone(self.session.known_pair)
        self.assertIsNone(self.session.stereo)
        self.assertEqual((self.left.close.call_count, self.right.close.call_count), (3, 3))

    def test_direct_timeout_does_not_retry_or_offer_recovery_writes(self):
        self.attempt = ConnectionAttempt()
        self.right.identity = Mock(side_effect=TimeoutError)
        result = self.run_attempt()
        self.assertIn("Slot 2 · Identity timed out", result.error)
        self.assertEqual(self.factory.call_count, 2)
        self.right.identity.assert_called_once()
        self.assertFalse(self.session.clients)

    def test_no_retry_after_replacement_even_same_model(self):
        self.right.identity = Mock(side_effect=[TimeoutError(), ("A7V", "OTHER")])
        result = self.run_attempt()
        self.assertIn("Right identity changed", result.error)
        self.attempt.cancel.wait.assert_called_once_with(5)
        self.assertEqual(self.attempt.rows[-1]["status"], "Mismatch")
        self.assertFalse(self.session.clients)

    def test_no_replay_after_cancellation(self):
        self.attempt.cancel.wait.side_effect = lambda _: self.attempt.cancel.set()
        self.left.identity = Mock(side_effect=TimeoutError())
        self.assertIn("cancelled", self.run_attempt().error)
        self.assertEqual(self.factory.call_count, 2)
        self.assertFalse(self.session.clients)

    def test_different_address_or_write_rejected_without_contact(self):
        self.assertIn("addresses changed", self.run_attempt(HOSTS[::-1]).error)
        with self.assertRaises(ValueError):
            self.session.execute("set_mute", True, options=ControlOptions(connection=self.attempt))
        self.factory.assert_not_called()


class RecoveryDesktopTests(Isolated):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        settings = QSettings(str(self.directory / "test.ini"), QSettings.IniFormat)
        self.w = Controller(smoke=True, settings=settings)
        self.addCleanup(self.w.close)
        self.w.show()
        self.w.timer.stop()
        self.wait()
        self.assertTrue(self.w.connect_pair(list(HOSTS), use_positions=False))
        self.wait()
        self.assertEqual(self.w.verified_link, self.previous)

    def wait(self):
        until = time.monotonic() + 5
        while self.w.busy and time.monotonic() < until:
            self.app.processEvents()
            time.sleep(0.002)
        self.assertFalse(self.w.busy)
        self.app.processEvents()

    def test_choice_report_redaction_and_reconnect_button(self):
        setup = Setup(self.w)
        self.addCleanup(setup.close)
        setup.show()
        self.assertTrue(setup.reconnect.isEnabled())
        setup.fields[0].setEditText("192.0.2.98")
        self.assertFalse(setup.reconnect.isEnabled())
        setup.fields[0].setEditText(HOSTS[0])
        with patch("adamcontroller.lanui.adapters", return_value=[(HOSTS[0], "Private adapter")]):
            details = LanDetails(setup)
            self.addCleanup(details.close)
            details.adapter.setCurrentIndex(1)
            self.assertEqual(details.adapter.currentData(), HOSTS[0])
            self.assertTrue(details.recover.isEnabled())
            path = self.directory / "out.json"
            with patch(
                "adamcontroller.lanui.QFileDialog.getSaveFileName", return_value=(str(path), "")
            ):
                details.save()
                details.save()
                self.assertIn("protected", details.hint.text())
            text = path.read_text(encoding="utf8")
            self.assertNotIn("PRIVATE", text.upper())
            self.assertNotIn("192.0.2", text)
        setup.reconnect.click()
        self.wait()
        self.assertEqual(self.w.last_connection["kind"], "Reconnect")
        self.assertIsNone(self.w.connection_progress)
        self.assertTrue(self.w.live and self.w.pair)
        self.assertFalse(self.w.enabled)

    def test_opt_in_poll_reconnect_once_only(self):
        self.assertIsNone(self.w.reconnect_once)
        self.w.reconnect_once = self.w.verified_link
        with (
            patch("adamcontroller.reconnect.PAUSES", (0, 0)),
            patch.object(self.right, "mute", side_effect=[TimeoutError(), False]),
        ):
            self.w.dispatch("poll")
            self.wait()
        self.assertEqual(self.w.last_connection["kind"], "Automatic")
        self.assertEqual(self.w.last_connection["outcome"], "Verified read-only")
        self.assertFalse(self.w.enabled)
        self.assertIsNone(self.w.reconnect_once)
        with patch.object(self.right, "mute", side_effect=TimeoutError):
            self.w.dispatch("poll")
            self.wait()
        self.assertEqual(self.factory.call_count, 4)

    def test_long_adapter_name_does_not_force_wide_windows(self):
        setup = Setup(self.w)
        self.addCleanup(setup.close)
        self.w.scan_interface = "192.0.2.45"
        long_name = "Long adapter name for testing " + "W" * 50
        with patch("adamcontroller.lanui.adapters", return_value=[("192.0.2.45", long_name)]):
            details = LanDetails(setup)
        self.addCleanup(details.close)
        details.setStyleSheet(STYLE)
        details.resize(590, 650)
        details.show()
        self.app.processEvents()
        self.assertEqual(details.adapter.currentText(), "192.0.2.45")
        self.assertEqual(details.adapter_name.toolTip(), long_name)
        self.assertLessEqual(details.minimumSizeHint().width(), 600)
        details.adapter.click()
        picker = details.adapter.dialog
        self.app.processEvents()
        self.assertLessEqual(picker.minimumSizeHint().width(), 600)
        self.assertTrue(
            picker.options.viewport()
            .rect()
            .contains(picker.options.visualItemRect(picker.options.item(1)))
        )
        picker.options.setCurrentRow(0)
        picker.confirm.click()
        self.app.processEvents()
        self.assertEqual(details.adapter.currentText(), "Automatic")

    def test_enable_disarms_and_demo_clears_verified_target(self):
        self.w.reconnect_once = self.w.verified_link
        self.w.dispatch("enable")
        self.wait()
        self.assertIsNone(self.w.reconnect_once)
        self.w.connect_pair(None)
        self.wait()
        self.assertIsNone(self.w.verified_link)

    def test_timeout_stays_offline_with_demo_installed(self):
        with patch.object(self.left, "identity", side_effect=TimeoutError):
            self.w.connect_pair(list(HOSTS), use_positions=False)
            self.wait()
        self.assertEqual(self.w.badge.text(), "OFFLINE")
        self.assertIsNone(self.w.verified_link)
        self.assertFalse(self.w.enable.isEnabled())
        self.assertIn("timed out", self.w.note.text())
        with (
            patch("adamcontroller.window.Diagnostics.exec"),
            patch.object(self.w, "dispatch", return_value=False) as dispatch,
        ):
            self.w.open_explorer()
            dispatch.assert_not_called()
