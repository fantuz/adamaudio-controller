"""Exercise the user-facing controls and real/simulation boundary offline."""

import os
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller.dialogs import Setup
from adamcontroller.session import Result, Session, VirtualSpeaker, endpoint
from adamcontroller.window import Controller


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.addCleanup(self.session.close)
        self.a = VirtualSpeaker("one", -15)
        self.b = VirtualSpeaker("two", -13)
        fake = patch("adamcontroller.session.Speaker", side_effect=[self.a, self.b])
        fake.start()
        self.addCleanup(fake.stop)
        self.connect = lambda: self.session.execute("connect", ["192.0.2.1", "192.0.2.2"])

    def test_read_only_and_reconnect(self):
        self.assertFalse(self.connect().enabled)
        with self.assertRaisesRegex(RuntimeError, "locked"):
            self.session.execute("set_mute", True)
        self.assertFalse(self.a.mute())
        self.assertTrue(self.session.execute("enable").enabled)
        self.session.execute("step", -1)
        self.assertEqual((self.a.level(), self.b.level()), (-16, -14))
        self.session.execute("lock")
        with self.assertRaisesRegex(RuntimeError, "locked"):
            self.session.execute("step", 1)
        self.assertFalse(self.session.execute("poll").enabled)

    def test_hardware_replaced(self):
        self.connect()
        self.session.execute("enable")
        self.b.serial = "different"
        results = []
        self.session.finished.connect(results.append)
        self.session.run("step", 1, 0)
        self.assertFalse(results[-1].recovery)
        self.assertFalse(results[-1].enabled)
        self.assertEqual(self.a.level(), -15)
        self.assertEqual(self.b.level(), -13)
        with self.assertRaises(RuntimeError):
            self.session.execute("wake_verified")

    def test_verify_after_lost_read(self):
        self.connect()
        self.session.execute("enable")
        results = []
        self.session.finished.connect(results.append)
        with patch.object(self.a, "mute", side_effect=TimeoutError):
            self.session.run("poll", None, 0)
        self.assertTrue(results[-1].recovery)
        self.assertFalse(self.session.enabled)
        self.assertFalse(self.session.execute("poll").enabled)
        self.session.execute("mute_verified")
        self.assertTrue(self.a.mute() and self.b.mute())
        self.assertFalse(self.session.enabled)

    def test_demo_does_not_touch_hardware(self):
        self.connect()
        with patch("socket.socket", side_effect=AssertionError):
            self.assertFalse(self.session.execute("demo").live)
            self.session.execute("set_level", 0)
        self.assertEqual((self.a.level(), self.b.level()), (-15, -13))

    def test_addresses(self):
        self.assertEqual(endpoint("192.0.2.1"), ("192.0.2.1", 49494))
        self.assertEqual(endpoint("192.0.2.1:1234"), ("192.0.2.1", 1234))
        for bad in ("", "abc", "0.0.0.0", "255.255.255.255", "224.0.0.5", "192.0.2.1:65536"):
            with self.assertRaises(ValueError):
                endpoint(bad)
        with self.assertRaises(ValueError):
            self.session.execute("connect", ["192.0.2.1", "192.0.2.1:12345"])


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings = QSettings(tmp.name + "/test.ini", QSettings.IniFormat)
        self.w = Controller(smoke=True, settings=settings)
        self.addCleanup(self.w.close)
        self.w.show()
        self.wait()

    def wait(self):
        end = time.monotonic() + 3
        while self.w.busy and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.002)
        self.assertFalse(self.w.busy)
        self.app.processEvents()

    def press(self, b):
        b.click()
        self.wait()

    def test_fader_mute_and_dim(self):
        w = self.w
        self.assertFalse(w.live)
        self.assertEqual(w.badge.text(), "DEMO")
        self.press(w.down)
        self.assertEqual([c.level for c in w.pair], [-19, -18])
        self.press(w.mute)
        self.assertTrue(all(c.mute for c in w.pair))
        self.press(w.mute)
        self.assertFalse(any(c.mute for c in w.pair))
        self.press(w.dim)
        self.assertTrue(w.dimmed)
        self.assertEqual([c.level for c in w.pair], [-40, -39])
        self.press(w.dim)
        self.assertEqual([c.level for c in w.pair], [-19, -18])
        QTest.keyClick(w.fader, Qt.Key_Right)
        self.wait()
        self.assertEqual(w.fader.value(), -17)

    def test_switch_and_sleep(self):
        w = self.w
        self.press(w.groups["input"]["RCA"])
        self.assertTrue(all(c.input == "RCA" for c in w.pair))
        self.press(w.groups["voicing"]["Pure"])
        self.assertFalse(w.fader.isEnabled())
        self.press(w.groups["voicing"]["Ext"])
        self.press(w.sleep)
        self.assertFalse(w.up.isEnabled())
        self.assertEqual(w.sleep.text(), "Wake")
        self.press(w.sleep)
        self.assertTrue(w.up.isEnabled())

    def test_limit_and_offset(self):
        w = self.w
        w.ceiling = -15
        w.control("set_level", 12)
        self.wait()
        self.assertEqual([c.level for c in w.pair], [-16, -15])
        self.assertFalse(w.up.isEnabled())

    def test_discovery_selection(self):
        d = Setup(self.w)
        d.results(Result("discover", found=[("A", "192.0.2.1", 49494), ("B", "192.0.2.2", 49494)]))
        self.assertTrue(d.fields[0].currentText().startswith("192.0.2.1:"))
        d.swap()
        self.assertTrue(d.fields[0].currentText().startswith("192.0.2.2:"))
        self.assertFalse(self.w.live)
        d.close()
