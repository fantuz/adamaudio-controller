"""Exercise the remote across the GUI boundary, including the real Demo worker."""

import os
import time
import unittest
from dataclasses import replace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller.session import ControlOptions, Result, Session
from adamcontroller.studio import Studio
from adamcontroller.studioauto import StudioAutomation
from adamcontroller.window import Controller
from tests.qt_helpers import dispose_window


class BrowserCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
            "adamcontroller.audioio.audio_api",
            "PySide6.QtWidgets.QApplication.beep",
        ):
            self.addCleanup(
                self.enterContext(patch(name, side_effect=AssertionError(name))).assert_not_called
            )

    def connect(self):
        self.b.start()
        self.r = self.b.remote
        self.assertIsNotNone(self.r)
        code, data = self.r.request("/pair", {"invite": self.r.invite()})
        self.assertEqual(code, 200)
        self.token = data["token"]
        self.r.permit(data["id"], "control")
        self.assertTrue(self.status()["ready"])

    def status(self):
        code, data = self.r.request("/status", {}, self.token)
        self.assertEqual(code, 200)
        return data

    def queue(self, action, value, code=202):
        state = self.status()
        msg = dict(seq=state["seq"] + 1, revision=state["revision"], action=action, value=value)
        self.assertEqual(self.r.request("/command", msg, self.token)[0], code, state)

    def check(self, action, value):
        self.queue(action, value)
        self.b.tick()
        self.wait(lambda: self.b.waiting is None)
        state = self.status()
        self.assertEqual(state["result"], "confirmed", state)
        return state

    def wait(self, condition):
        end = time.monotonic() + 5
        while not condition() and time.monotonic() < end:
            QTest.qWait(10)
            time.sleep(0.005)
        self.assertTrue(condition())


class DesktopRemoteTests(BrowserCase):
    def setUp(self):
        super().setUp()
        self.w = w = Controller(smoke=True)
        self.addCleanup(dispose_window, w)
        w.show()
        self.wait(lambda: w.pair and w.automation.read_at is not None)
        self.b = w.browser

    def test_menu_start_and_worker(self):
        self.assertIsNone(self.b.remote)
        self.w.browser_action.trigger()
        self.assertTrue(self.b.dialog.isVisible())
        self.b.dialog.done_button.click()
        self.connect()
        self.assertIsNone(self.w.automation.gateway)
        state = self.check("step", 1)
        self.assertEqual((state["target"], state["limit_db"]), ("Desktop pair", 0))
        self.assertEqual((state["left_db"], state["right_db"]), (-8.5, -8))
        self.assertTrue(self.check("mute", True)["muted"])
        self.assertTrue(all(ch.mute for ch in self.w.pair))
        self.b.stop()
        self.assertTrue(self.r.closed)
        self.assertFalse(self.b.timer.isActive())

    def test_dim_and_restore(self):
        self.connect()
        before = self.w.pair
        state = self.check("dim", True)
        self.assertTrue(state["dimmed"])
        self.assertEqual((state["left_db"], state["right_db"]), (-20, -19.5))
        self.queue("step", -1, 403)
        self.assertFalse(self.check("dim", False)["dimmed"])
        self.assertEqual(before, self.w.pair)

    def test_lower_saved_ceiling_cannot_turn_a_step_into_a_jump(self):
        self.w.ceiling = -24
        self.w.paint_controls()
        self.connect()
        self.queue("step", -1, 403)
        self.queue("dim", True, 403)
        self.assertTrue(self.status()["can_mute"])

    def test_local_action_supersedes_queue_and_model_switch_ends_access(self):
        self.connect()
        self.queue("step", 1)
        self.w.control("step", -1)
        self.wait(lambda: not self.w.busy)
        self.assertEqual(self.status()["result"], "failed")
        self.assertEqual(self.status()["left_db"], -9.5)
        self.w.connect_pair(None, demo_model="A8H")
        self.assertTrue(self.r.closed)
        self.wait(lambda: not self.w.busy)
        self.assertFalse(self.b.timer.isActive())

    def test_no_start_on_non_demo_or_unknown_binding(self):
        for name, value in (
            ("live", True),
            ("loopback", True),
            ("addresses", ("example",)),
            ("demo_enabled", False),
            ("pair", self.w.pair[:1]),
        ):
            with self.subTest(name=name), patch.object(self.w, name, value):
                with self.assertRaises(ValueError):
                    self.b.start()
        self.connect()
        with patch.object(self.w, "locked", True):
            self.b.tick()
            self.assertFalse(self.status()["ready"])
        with patch.object(self.w.automation, "read_at", None):
            self.b.tick()
            self.assertFalse(self.status()["connected"])
        self.w.set_demo_enabled(False)
        self.assertTrue(self.r.closed)
        self.wait(lambda: not self.w.busy)

    def test_one_channel_mismatch_is_never_confirmed(self):
        self.connect()
        self.queue("step", 1)
        left, right = self.w.pair
        with patch.object(self.w, "dispatch", return_value=True):
            self.b.tick()
            self.b.observed(Result("step", (replace(left, level=left.level + 1), right)))
        self.assertEqual(self.status()["result"], "failed")

    def test_worker_rechecks_the_exact_simulation(self):
        session = Session()
        self.addCleanup(session.close)
        result = session.execute("demo")
        options = ControlOptions(demo_readback=(result.channels, False))
        with (
            patch.object(session, "live", True),
            patch.object(session.stereo, "read", side_effect=AssertionError),
        ):
            with self.assertRaisesRegex(ValueError, "Demo target"):
                session.execute("step", 1, options=options)
        session.execute("step", -1)
        with self.assertRaisesRegex(ValueError, "Demo target"):
            session.execute("step", 1, options=options)
        self.assertEqual(session.execute("poll").channels[0].level, -19)


class StudioRemoteTests(BrowserCase):
    def setUp(self):
        super().setUp()
        self.s = Studio()
        self.a = StudioAutomation(self.s)
        self.addCleanup(dispose_window, self.a)
        self.a.show()
        self.b = self.a.browser
        self.room, self.other = self.s.rooms[0], self.s.rooms[3]
        self.a.set_target(self.room.id, self.room.name)

    def test_room_and_pair(self):
        self.a.remote_button.click()
        self.assertTrue(self.b.dialog.isVisible())
        self.b.dialog.close()
        self.connect()
        other = self.other.pairs[0]
        saved = other.current
        state = self.check("mute", True)
        self.assertEqual(state["target"], "Studio room")
        self.assertNotIn(self.room.name, str(state))
        self.assertNotIn(self.room.id, str(state))
        self.assertTrue(self.room.pairs[0].muted)
        self.assertEqual(other.current, saved)
        self.queue("step", -1)
        self.a.set_target(other.id, "Other")
        self.assertTrue(self.r.closed)
        self.connect()
        self.assertEqual(self.check("step", -1)["target"], "Studio pair")
        self.assertEqual(other.left, saved.left - 1)
        self.assertTrue(self.room.pairs[0].muted)

    def test_group_ceiling_dim_and_hidden_change(self):
        group = self.s.groups[0]
        self.a.set_target(group.id, group.name)
        one, two = self.s.targets(group.id)
        self.s.configure(one.id, -16, -14, -14)
        self.s.configure(two.id, -18, -17, 0)
        self.connect()
        self.assertEqual(self.b.kind(), "Studio group")
        self.queue("step", 1, 403)
        self.queue("step", -1)
        self.s.configure(two.id, -20, -19, 0)
        self.b.tick()
        self.assertEqual(self.status()["result"], "failed")
        self.assertEqual(one.left, -16)
        self.assertTrue(self.check("dim", True)["dimmed"])
        self.assertEqual((one.left, two.left), (-36, -40))
        self.assertFalse(self.check("dim", False)["dimmed"])
        self.assertEqual((one.left, two.left), (-16, -20))

    def test_new_browser_action_supersedes_pending_studio_automation(self):
        self.enterContext(patch.dict(os.environ, ADAM_CONTROLLER_TOKEN="ab" * 24))
        self.a.start(0, controls=True)
        self.connect()
        gateway = self.a.gateway
        self.assertEqual(gateway.request(gateway.token, "step", 1)[0], 202)
        before = self.room.pairs[0].left
        self.check("step", -1)
        self.a.tick()
        self.assertEqual(self.room.pairs[0].left, before - 1)
        self.a.stop_local()
        self.assertFalse(self.r.closed)

    def test_changed_or_replaced_members_end_the_session(self):
        group = self.s.groups[0]
        self.a.set_target(group.id, group.name)
        self.connect()
        self.queue("step", -1)
        self.s.remove_group(group.id)
        self.b.tick()
        self.assertTrue(self.r.closed)
        self.a.set_target(self.room.id, self.room.name)
        self.connect()
        self.room.pairs[0] = replace(self.room.pairs[0])
        self.b.tick()
        self.assertTrue(self.r.closed)
