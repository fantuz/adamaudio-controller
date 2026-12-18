"""Deterministic crossing tests plus the real Qt worker with an in-memory pair."""

import os
import time
import unittest
from dataclasses import replace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller.autorules import Reading, Rule, Rules, preview
from adamcontroller.session import Result
from adamcontroller.stereo import Channel
from adamcontroller.window import Controller


def reading(at, left=-18, right=-17, **options):
    pair = tuple(
        Channel("A7V", side, level, False, False, "XLR", "Ext")
        for side, level in zip(("L", "R"), (left, right))
    )
    return replace(Reading(pair, 0, False, True, at), **options)


CUT = Rule("Either", -16, "Cut 0.5 dB")


class RuleLogic(unittest.TestCase):
    def setUp(self):
        self.engine = Rules()

    def test_preview_is_passive_and_arm_only_records_baseline(self):
        high = reading(0, -16, -15)
        self.assertEqual(preview([CUT], 3, high, 0), (True,))
        self.assertIsNone(self.engine.observe(high, 0))
        self.engine.arm([CUT], 3, high, 0)
        self.assertIsNone(self.engine.observe(reading(1, -17, -16), 1))
        self.assertIsNone(self.engine.observe(reading(2), 2))
        self.assertEqual(self.engine.observe(reading(3, right=-16), 3), CUT.action)
        self.engine.disarm()
        self.assertIsNone(self.engine.observe(reading(4, right=-16), 4))

    def test_no_repeats_deferred_execution_or_cooldown_bypass(self):
        self.engine.arm([CUT], 3, reading(0), 0)
        self.assertEqual(self.engine.observe(reading(1, right=-16), 1), CUT.action)
        self.assertIsNone(self.engine.observe(reading(2), 2))
        self.assertIsNone(self.engine.observe(reading(3, right=-16), 3))
        self.assertIn("Cooldown", self.engine.status)
        self.assertIsNone(self.engine.observe(reading(5, right=-15), 5))
        self.assertIsNone(self.engine.observe(reading(6), 6))
        self.assertIsNone(self.engine.observe(reading(7, right=-16), 7, ready=False))
        self.assertIsNone(self.engine.observe(reading(8, right=-16), 8))
        self.assertIsNone(self.engine.observe(reading(9), 9))
        self.assertEqual(self.engine.observe(reading(10, left=-16), 10), CUT.action)

    def test_simultaneous_crossings_share_one_action_and_one_cooldown(self):
        rules = [CUT, Rule("Left", -17, "Dim"), Rule("Right", -16, "Mute")]
        self.engine.arm(rules, 3, reading(0), 0)
        self.assertEqual(self.engine.observe(reading(1, -17, -16), 1), "Mute")
        self.assertIsNone(self.engine.observe(reading(2), 2))
        self.assertIsNone(self.engine.observe(reading(3, left=-17), 3))
        self.assertIsNone(self.engine.observe(reading(4), 4))
        self.assertEqual(self.engine.observe(reading(5, left=-17), 5), "Dim")

    def test_disarm_on_invalid_or_stale_reading_changed_target_or_limit(self):
        high = reading(1, right=-16)
        left, right = high.pair
        for invalid in (
            replace(high, demo=False),
            replace(high, at=0.5),
            replace(high, at=1.1),
            replace(high, ceiling=-16),
            replace(high, pair=(right, left)),
            replace(high, pair=(left,)),
            replace(high, pair=(replace(left, sleep=True), right)),
            replace(high, pair=(replace(left, voicing="UNR"), right)),
            reading(1, left=None, right=-16),
            reading(1, right=1),
        ):
            with self.subTest(invalid=invalid):
                self.engine.arm([CUT], 1, reading(0), 0)
                self.assertIsNone(self.engine.observe(invalid, 1))
                self.assertFalse(self.engine.armed)
                self.assertIsNone(self.engine.observe(high, 1))

    def test_reject_bad_configuration_and_threshold_above_ceiling(self):
        for rules in (
            (),
            (CUT, CUT),
            (replace(CUT, action="Unmute"),),
            (replace(CUT, source="Both"),),
            (replace(CUT, threshold=-17.2),),
            (replace(CUT, threshold=-40),),
            (replace(CUT, threshold=1),),
            tuple(replace(CUT, threshold=i) for i in range(-5, 0)),
        ):
            with self.assertRaises(ValueError):
                self.engine.arm(rules, 1, reading(0), 0)
            self.assertFalse(self.engine.armed)
        for cooldown in (0, 61, True, 2.5):
            with self.assertRaises(ValueError):
                self.engine.arm([CUT], cooldown, reading(0), 0)

    def test_no_cut_while_dimmed_or_at_floor_and_no_repeat_mute(self):
        high = reading(1, right=-16)
        for state in (reading(1, -40, -16), replace(high, dimmed=True)):
            self.engine.arm([CUT], 1, reading(0), 0)
            self.assertIsNone(self.engine.observe(state, 1))
        self.engine.arm([replace(CUT, action="Mute")], 1, reading(0), 0)
        muted = replace(high, pair=tuple(replace(c, mute=True) for c in high.pair))
        self.assertIsNone(self.engine.observe(muted, 1))


class DemoRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.automationui.HttpServer",
            "adamcontroller.automationui.OscServer",
            "PySide6.QtWidgets.QApplication.beep",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.w = Controller(smoke=True)
        self.addCleanup(self.w.close)
        self.w.show()
        self.s = self.w.automation
        self.wait(lambda: self.w.pair and self.s.read_at is not None)
        self.w.automation_action.trigger()
        self.s.dialog.rules.click()
        self.d = self.s.rules
        self.assertTrue(self.d.isVisible())
        self.assertFalse(self.d.engine.armed)
        self.assertIsNone(self.s.gateway)

    def wait(self, condition):
        end = time.monotonic() + 5
        while not condition() and time.monotonic() < end:
            QTest.qWait(10)
        self.assertTrue(condition())

    def test_preview_ceiling_then_one_cut_with_quiet_idle_and_close(self):
        d = self.d
        self.assertIn("Right -8.5", d.preview.text())
        threshold = d.rows[0][2]
        for value in (0.5, -7.8):
            threshold.setValue(value)
            self.assertFalse(d.toggle.isEnabled())
        threshold.setValue(-8)
        initial = self.w.pair
        count = self.w.monitor_log.completed
        d.toggle.click()
        self.assertTrue(d.engine.armed)
        self.assertFalse(d.editor.isEnabled())
        self.assertFalse(self.w.busy)
        self.w.up.click()
        self.wait(lambda: self.w.monitor_log.completed >= count + 2 and not self.w.busy)
        self.assertEqual(self.w.pair, initial)
        self.assertIn("Cut", d.status.text())
        QTest.qWait(100)
        frame = d.grab().toImage()
        QTest.qWait(150)
        self.assertEqual(d.grab().toImage(), frame)
        self.assertEqual(self.w.monitor_log.completed, count + 2)
        d.close()
        self.assertFalse(d.engine.armed)
        self.s.show_rules()
        self.assertFalse(d.engine.armed)
        self.w.up.click()
        self.wait(lambda: not self.w.busy)
        self.assertEqual(self.w.pair[1].level, -16)

    def test_dim_and_mute_do_not_toggle_back(self):
        d = self.d
        d.rows[0][3].setCurrentText("Dim")
        d.toggle.click()
        self.w.up.click()
        self.wait(lambda: self.w.dimmed and not self.w.busy)
        d.toggle.click()
        d.rows[0][3].setCurrentText("Mute")
        d.toggle.click()
        self.w.dim.click()
        self.wait(lambda: all(c.mute for c in self.w.pair) and not self.w.busy)
        self.assertFalse(self.w.dimmed)
        self.s.stop()
        self.assertFalse(d.engine.armed)

    def test_switch_stops_and_does_not_resume(self):
        self.d.toggle.click()
        self.assertTrue(self.d.engine.armed)
        self.w.switch_demo("A8H")
        self.wait(lambda: not self.w.busy)
        self.assertFalse(self.d.engine.armed)
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.w.pair[0].model, "A8H")

    def test_expired_gui_readback_never_dispatches(self):
        self.d.toggle.click()
        high = tuple(replace(c, level=c.level + 1) for c in self.w.pair)
        expires = self.w.monitor_log.begin_ns + 500_000_000
        with (
            patch.object(self.w, "control") as control,
            patch.object(self.w, "pair", high),
            patch("adamcontroller.autorulesui.perf_counter_ns", return_value=expires),
        ):
            self.s.observed(Result("step", channels=high, enabled=True))
            self.assertFalse(self.d.engine.armed)
            self.assertIn("expired", self.d.status.text())
            control.assert_not_called()

    def test_no_action_on_blocked_stale_or_live_readback(self):
        with patch.object(self.w, "control") as control:
            for owner, key, value in (
                (self.w, "live", True),
                (self.w, "loopback", True),
                (self.w, "addresses", ["127.0.0.1"]),
                (self.w, "locked", True),
                (self.w.monitor_log, "stale", True),
            ):
                self.d.refresh()
                self.d.toggle.click()
                self.assertTrue(self.d.engine.armed)
                high = tuple(replace(c, level=c.level + 1) for c in self.w.pair)
                with patch.object(owner, key, value), patch.object(self.w, "pair", high):
                    self.s.observed(Result("step", channels=high, enabled=True))
                    self.assertFalse(self.d.engine.armed)
                control.assert_not_called()
