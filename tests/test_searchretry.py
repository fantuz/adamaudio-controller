"""Offline verification of the first Windows search. No real sockets, rules or prompts."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from adamcontroller.diagnostics import Diagnostics
from adamcontroller.dialogs import Setup
from adamcontroller.firewall import rule_hint
from adamcontroller.window import Controller

HIT = [("A7V", "192.0.2.7", 49494)]


class PolicyTests(unittest.TestCase):
    exe = str(Path.cwd() / "My Copy" / "ADAM Controller.exe")

    def rule(self, **values):
        defaults = dict(
            ApplicationName=self.exe,
            Enabled=True,
            Direction=1,
            Protocol=17,
            LocalPorts="*",
            Profiles=2,
            Action=1,
        )
        return SimpleNamespace(**(defaults | values))

    def hint(self, *rules):
        return rule_hint(SimpleNamespace(CurrentProfileTypes=2, Rules=rules), self.exe)

    def test_only_relevant_inbound_rules(self):
        for kw in [
            dict(Enabled=False),
            dict(ApplicationName=None),
            dict(ApplicationName="other.exe"),
            dict(Profiles=4),
            dict(Protocol=6),
            dict(LocalPorts="49494"),
            dict(Direction=2),
        ]:
            with self.subTest(kw=kw):
                self.assertEqual(self.hint(self.rule(**kw)), "missing")

    def test_path_case_port_range_and_any_protocol(self):
        for kw in [
            dict(LocalPorts="5353"),
            dict(LocalPorts="80,5350-5355"),
            dict(Protocol=256),
            dict(ApplicationName=self.exe.upper()),
            dict(Profiles=7),
        ]:
            with self.subTest(kw=kw):
                self.assertEqual(self.hint(self.rule(**kw)), "allow")

    def test_block_wins_regardless_of_order(self):
        a, b = self.rule(), self.rule(Action=0)
        self.assertEqual(self.hint(a, b), "blocked")
        self.assertEqual(self.hint(b, a), "blocked")


class RetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        for name in ("socket.socket", "adamcontroller.session.Speaker"):
            stub = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(stub.assert_not_called)
        self.fw = self.enterContext(patch("adamcontroller.session.discovery_hint"))
        self.fw.return_value = "missing"
        self.find = self.enterContext(patch("adamcontroller.session.discover", return_value=[]))
        self.os = self.enterContext(
            patch("adamcontroller.searchretry.sys", SimpleNamespace(platform="win32"))
        )
        self.w = Controller(smoke=True, settings=QSettings(tmp + "/ui.ini", QSettings.IniFormat))
        self.addCleanup(self.w.close)
        self.wait()

    def wait(self, test=None):
        ready = test or (lambda: not self.w.busy)
        until = time.monotonic() + 4
        while not ready() and time.monotonic() < until:
            self.app.processEvents()
            time.sleep(0.003)
        self.assertTrue(ready())
        self.assertFalse(self.w.live)

    def open(self, explorer=False):
        if explorer:
            d = self.w.explorer = Diagnostics(self.w)
        else:
            d = self.w.dialog = Setup(self.w)
        self.addCleanup(d.close)
        d.show()
        self.app.processEvents()
        self.assertEqual(self.find.call_count, 0)
        (d.find if explorer else d.search).click()
        self.wait()
        return d

    def test_connection_retries_once_only_after_allow(self):
        self.fw.side_effect = ["missing", "missing", "allow"]
        self.find.side_effect = [[], HIT]
        d = self.open()
        self.assertTrue(d.search.isEnabled())
        self.assertTrue(d.link.isEnabled())
        self.wait(lambda: self.find.call_count == 2 and not self.w.busy)
        self.assertEqual(self.fw.call_count, 3)
        self.assertIn("192.0.2.7", d.fields[0].currentText())
        self.assertIsNone(d.retry.token)

    def test_explorer_retry_never_connects(self):
        self.fw.side_effect = ["missing", "allow"]
        self.find.side_effect = [[], HIT]
        d = self.open(True)
        self.wait(lambda: self.find.call_count == 2 and not self.w.busy)
        self.assertIn("192.0.2.7", d.target.currentText())
        self.assertIsNone(d.report)
        self.assertIsNone(d.retry.token)

    def test_no_repeat_on_another_empty_response(self):
        self.fw.side_effect = ["missing", "allow"]
        d = self.open()
        self.wait(lambda: self.find.call_count == 2 and not self.w.busy)
        self.assertIsNone(d.retry.token)
        self.assertFalse(d.retry.timer.isActive())
        self.assertEqual(self.fw.call_count, 2)

    def test_allow_during_status_read_keeps_the_retry(self):
        self.find.side_effect = [[], HIT]
        d = self.open()
        token = d.retry.token
        self.w.dispatch("poll")
        self.assertEqual(self.w.busy, "poll")
        d.retry.checked(token, "allow")
        self.assertIs(d.retry.token, token)
        self.assertTrue(d.retry.timer.isActive())
        self.assertEqual(self.find.call_count, 1)
        self.fw.return_value = "allow"
        self.wait(lambda: self.find.call_count == 2 and not self.w.busy)
        self.assertIn("192.0.2.7", d.fields[0].currentText())
        self.assertIsNone(d.retry.token)

    def test_decline_or_unavailable_or_existing_allow(self):
        d = self.open()
        d.retry.checked(d.retry.token, "blocked")
        self.assertIn("block rule", d.help.text())
        self.assertIsNone(d.retry.token)
        for initial in ["unknown", "blocked", "allow"]:
            self.fw.return_value = initial
            d.search.click()
            self.wait()
            self.assertIsNone(d.retry.token)
        self.assertEqual(self.find.call_count, 4)

    def test_cancel_and_stale_reply(self):
        d = self.open()
        token = d.retry.token
        d.fields[0].setEditText("192.0.2.32")
        d.retry.checked(token, "allow")
        self.assertEqual(self.find.call_count, 1)
        d.search.click()
        self.wait()
        new = d.retry.token
        self.assertIsNotNone(new)
        d.retry.checked(token, "allow")
        self.assertIs(d.retry.token, new)
        d.reject()
        d.retry.checked(new, "allow")
        self.assertEqual(self.find.call_count, 2)

    def test_manual_address_survives_late_retry_result(self):
        self.find.side_effect = [[], HIT]
        d = self.open()
        d.retry.checked(d.retry.token, "allow")
        d.fields[0].setEditText("192.0.2.12")
        self.wait()
        self.assertEqual(d.fields[0].currentText(), "192.0.2.12")
        self.assertEqual(self.find.call_count, 2)

    def test_timeout_does_not_trigger_search(self):
        d = self.open()
        d.retry.deadline = time.monotonic() - 1
        d.retry.checked(d.retry.token, "allow")
        self.assertIsNone(d.retry.token)
        self.assertEqual(self.find.call_count, 1)

    def test_success_or_network_error_does_not_retry(self):
        self.find.side_effect = [HIT, OSError("No interface")]
        d = self.open()
        self.assertIsNone(d.retry.token)
        d.search.click()
        self.wait()
        self.assertIn("No interface", d.help.text())
        self.assertIsNone(d.retry.token)
        self.assertEqual(self.find.call_count, 2)

    def test_other_platforms_use_normal_search(self):
        self.os.platform = "darwin"
        self.fw.return_value = ""
        d = self.open()
        self.assertIsNone(d.retry.token)
        self.assertEqual(self.find.call_count, 1)
