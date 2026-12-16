"""Exercise serial-bound single and stereo commands entirely offline."""

import unittest
from unittest.mock import Mock, patch

from adamcontroller.session import ControlOptions, Session, VirtualSpeaker
from adamcontroller.stereo import StereoError


class ManagementTests(unittest.TestCase):
    addresses = ("192.0.2.21", "192.0.2.22")
    writes = ("set_level", "set_mute", "set_sleep", "set_input", "set_voicing", "identify")

    def setUp(self):
        self.session = Session()
        self.addCleanup(self.session.close)
        self.left = VirtualSpeaker("L", -16)
        self.right = VirtualSpeaker("R", -12)
        for speaker in (self.left, self.right):
            for method in self.writes:
                setattr(speaker, method, Mock(wraps=getattr(speaker, method)))

        fake = patch(
            "adamcontroller.session.Speaker",
            side_effect=self.make_speaker,
        )
        self.factory = fake.start()
        self.addCleanup(fake.stop)

    def make_speaker(self, ip, port):
        self.assertEqual(port, 49494)
        self.assertIn(ip, self.addresses)
        return self.left if ip == self.addresses[0] else self.right

    def connect(self, single=False, enable=True):
        result = (
            self.session.execute("connect_single", [self.addresses[1]])
            if single
            else self.session.execute("connect", self.addresses)
        )
        self.assertTrue(result.live)
        self.assertFalse(result.enabled)
        if enable:
            self.assertTrue(self.session.execute("enable").enabled)
        return result

    def assert_no_writes(self):
        for speaker in (self.left, self.right):
            for method in self.writes:
                getattr(speaker, method).assert_not_called()

    def test_single_read_only_then_identify_never_touches_gain(self):
        status = self.connect(single=True, enable=False)
        self.factory.assert_called_once_with(self.addresses[1], 49494)
        self.assertEqual([channel.serial for channel in status.channels], ["R"])
        self.assertEqual(self.session.known_pair, ("R",))
        for action in (
            "set_mute",
            "step",
            "set_dim",
            "identify",
            "trim_channel",
            "channel_mute",
            "solo",
        ):
            with self.subTest(action=action), self.assertRaisesRegex(RuntimeError, "locked"):
                self.session.execute(action, 0)
        self.assertFalse(self.session.execute("poll").enabled)
        self.assert_no_writes()
        self.session.execute("enable")
        self.session.execute("identify", 0)
        self.right.identify.assert_called_once_with()
        self.right.set_level.assert_not_called()
        self.left.identify.assert_not_called()
        with self.assertRaises(StereoError):
            self.session.execute("identify", 1)

    def test_single_rejects_pair_only_operations(self):
        self.connect(single=True)
        for action, value in (("channel_mute", (0, True)), ("solo", 0), ("trim_channel", (0, -1))):
            with self.subTest(action=action), self.assertRaises(StereoError):
                self.session.execute(action, value)
        self.assert_no_writes()
        self.session.execute("step", -1)
        self.session.execute("set_mute", True)
        self.session.execute("set_input", "RCA")
        self.session.execute("set_voicing", "UNR")
        self.session.execute("set_sleep", True)
        self.assertEqual(self.right.level(), -13)
        self.assertTrue(self.right.mute() and self.right.sleep())
        self.assertEqual((self.right.input(), self.right.voicing()), ("RCA", "UNR"))
        self.left.set_level.assert_not_called()
        self.left.set_mute.assert_not_called()

    def test_connect_count_and_switch_from_pair_locks_single(self):
        for action, addresses in (
            ("connect_single", []),
            ("connect_single", self.addresses),
            ("connect", self.addresses[:1]),
            ("connect", [self.addresses[0], self.addresses[0] + ":5000"]),
        ):
            with self.subTest(action=action, addresses=addresses), self.assertRaises(ValueError):
                self.session.execute(action, addresses)
        self.factory.assert_not_called()
        self.connect()
        self.connect(single=True, enable=False)
        with self.assertRaisesRegex(RuntimeError, "locked"):
            self.session.execute("step", 1)
        self.assert_no_writes()

    def test_single_serial_replacement_disables_commands_and_recovery(self):
        self.connect(single=True)
        self.right.serial = "changed"
        replies = []
        self.session.finished.connect(replies.append)
        self.session.run("identify", 0, 0)
        self.assertIn("identity changed", replies[-1].error)
        self.assertFalse(replies[-1].recovery)
        self.assertFalse(self.session.enabled)
        with self.assertRaises(StereoError):
            self.session.execute("mute_verified")
        self.assert_no_writes()

    def test_stereo_actions_recheck_both_serials(self):
        self.connect()
        self.right.serial = "replacement"
        for action, value in (("channel_mute", (0, True)), ("trim_channel", (0, 1)), ("solo", 1)):
            with self.subTest(action=action), self.assertRaises(StereoError):
                self.session.execute(action, value)
        self.assert_no_writes()

    def test_balance_trims_one_side_and_master_keeps_offset(self):
        self.connect()
        result = self.session.execute("trim_channel", (1, -1))
        self.assertEqual([channel.level for channel in result.channels], [-16, -13])
        self.left.set_level.assert_not_called()
        self.right.set_level.assert_called_once_with(-13)
        master = self.session.execute("step", 1)
        self.assertEqual([channel.level for channel in master.channels], [-15, -12])
        with self.assertRaises(StereoError):
            self.session.execute("trim_channel", (1, 1), ceiling=-12)
        self.assertEqual(self.right.level(), -12)

    def test_balance_bounds_and_invalid_requests(self):
        self.connect()
        for request in ((0, True), (0, 2), (True, 1), (-1, 1), (2, -1), (1, 0)):
            with self.subTest(request=request), self.assertRaises(StereoError):
                self.session.execute("trim_channel", request)
        self.left._level = -40
        with self.assertRaises(StereoError):
            self.session.execute("trim_channel", (0, -1))
        self.right._voicing = "UNR"
        with self.assertRaises(StereoError):
            self.session.execute("trim_channel", (0, 1))
        self.assert_no_writes()

    def test_solo_never_unmutes_or_wakes(self):
        self.connect()
        self.session.execute("solo", 0)
        self.left.set_mute.assert_not_called()
        self.right.set_mute.assert_called_once_with(True)
        with self.assertRaises(StereoError):
            self.session.execute("solo", 1)
        self.assertTrue(self.right.mute())
        self.session.execute("channel_mute", (1, False))
        self.assertFalse(self.right.mute())
        self.left._sleep = True
        with self.assertRaises(StereoError):
            self.session.execute("solo", 0)
        self.left.set_sleep.assert_not_called()
        self.assertFalse(self.right.mute())

    def test_channel_mute_checks_boolean_and_readback(self):
        self.connect()
        for request in ((1, 1), (0, "true"), (True, False), (2, True)):
            with self.subTest(request=request), self.assertRaises(StereoError):
                self.session.execute("channel_mute", request)
        self.assert_no_writes()
        with patch.object(self.left, "set_mute"):
            with self.assertRaisesRegex(StereoError, "read back"):
                self.session.execute("channel_mute", (0, True))
        self.right.set_mute.assert_not_called()

    def test_adjustable_dim_limited_by_floor_preserves_balance(self):
        self.connect()
        for steps, expected in ((1, (-17, -13)), (8, (-24, -20)), (40, (-40, -36))):
            with self.subTest(steps=steps):
                dim = self.session.execute("set_dim", True, options=ControlOptions(dim_steps=steps))
                self.assertTrue(dim.dimmed)
                self.assertEqual(tuple(c.level for c in dim.channels), expected)
                with self.assertRaisesRegex(StereoError, "Restore Dim"):
                    self.session.execute("trim_channel", (1, -1))
                restored = self.session.execute("set_dim", False)
                self.assertFalse(restored.dimmed)
                self.assertEqual([c.level for c in restored.channels], [-16, -12])

    def test_single_dim_rejects_bad_amount_and_stale_restore(self):
        self.connect(single=True)
        for amount in (True, 0, 41, 1.5, -1):
            with self.subTest(amount=amount), self.assertRaises(StereoError):
                self.session.execute("set_dim", True, options=ControlOptions(dim_steps=amount))
        self.assert_no_writes()
        self.session.execute("set_dim", True, options=ControlOptions(dim_steps=7))
        self.right.set_level.assert_called_once_with(-19)
        self.right._level = -22
        self.assertFalse(self.session.execute("set_dim", False).dimmed)
        self.assertEqual(self.right.level(), -22)
        self.right.set_level.assert_called_once_with(-19)
