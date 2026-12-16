import unittest
from unittest.mock import Mock

from adamcontroller.protocol import ProtocolError
from adamcontroller.stereo import Channel, Stereo, StereoError


def monitor(serial, level):
    """A stateful, in-memory speaker with individually injectable failures."""
    speaker = Mock()
    speaker.identity.return_value = ("ADAM Audio A7V", serial)
    for name, value in (
        ("level", level),
        ("mute", False),
        ("sleep", False),
        ("input", "XLR"),
        ("voicing", "Ext"),
    ):
        getter = getattr(speaker, name)
        getter.return_value = value
        getattr(speaker, "set_" + name).side_effect = lambda new, getter=getter: setattr(
            getter, "return_value", new
        )
    return speaker


class StereoTests(unittest.TestCase):
    def setUp(self):
        self.left = monitor("L", -8)
        self.right = monitor("R", -12)
        self.stereo = Stereo(self.left, self.right)

    def levels(self):
        return self.left.level(), self.right.level()

    def test_read_is_passive(self):
        self.assertEqual(self.left.mock_calls + self.right.mock_calls, [])
        left, right = self.stereo.read()
        self.assertEqual(left, Channel("ADAM Audio A7V", "L", -8, False, False, "XLR", "Ext"))
        self.assertEqual(right.serial, "R")
        for call in self.left.mock_calls + self.right.mock_calls:
            self.assertFalse(call[0].startswith("set_"))

    def test_duplicate_or_unsupported_devices_cannot_be_written(self):
        for identity in [
            ("A7V", " l "),
            ("A7V", ""),
            ("A7X", "R"),
            ("A7V2", "R"),
            ("A7V / Sub8 PRO", "R"),
            ("Sub10 PRO", "R"),
            ("A8H demo", "R"),
        ]:
            with self.subTest(identity=identity):
                self.right.identity.return_value = identity
                with self.assertRaises(StereoError):
                    self.stereo.set_mute(True)
                self.left.set_mute.assert_not_called()
                self.right.set_mute.assert_not_called()

    def test_identities_only_checks_the_pair(self):
        self.assertEqual(
            self.stereo.identities(),
            (("ADAM Audio A7V", "L"), ("ADAM Audio A7V", "R")),
        )
        for speaker in (self.left, self.right):
            speaker.level.assert_not_called()
            speaker.sleep.assert_not_called()
            speaker.mute.assert_not_called()
        self.right.identity.return_value = ("A7V", "new")
        with self.assertRaisesRegex(StereoError, "identity changed"):
            self.stereo.identities()

    def test_reassigned_address_is_blocked(self):
        self.stereo.read()
        self.right.identity.return_value = ("A7V", "replacement")
        with self.assertRaisesRegex(StereoError, "identity changed"):
            self.stereo.step(2)
        self.assertEqual(self.levels(), (-8, -12))

    def test_second_speaker_replaced_during_master_step(self):
        for delta in (1, -1):
            with self.subTest(delta=delta):
                left, right = monitor("L", -8), monitor("R", -12)
                stereo = Stereo(left, right)

                def switch(value):
                    left.level.return_value = value
                    right.identity.return_value = ("A7V", "replacement")

                left.set_level.side_effect = switch
                with self.assertRaisesRegex(StereoError, "identity changed"):
                    stereo.step(delta)
                right.set_level.assert_not_called()
                self.assertIsNone(stereo.last_trim[1])
                # Undo a verified increase, never raise after a partial decrease.
                self.assertEqual(left.level(), -8 if delta > 0 else -9)

    def test_replacement_never_receives_a_rollback(self):
        def lose_ack(value):
            self.left.identity.return_value = ("A7V", "replacement")
            raise TimeoutError("No ACK")

        self.right.set_level.side_effect = lose_ack
        with self.assertRaisesRegex(StereoError, "recovery.*identity changed"):
            self.stereo.step(1)
        self.left.set_level.assert_called_once_with(-7)

    def test_recheck_after_status_read_before_individual_trim(self):
        def switch():
            self.left.identity.return_value = ("A7V", "replacement")
            return "Ext"

        self.right.voicing.side_effect = switch
        with self.assertRaisesRegex(StereoError, "identity changed"):
            self.stereo.trim_channel((0, -1))
        self.left.set_level.assert_not_called()

    def test_limits_preserve_offsets_with_either_side_louder(self):
        for left, right in ((self.left, self.right), (self.right, self.left)):
            stereo = Stereo(left, right)
            stereo.set_level(10)
            self.assertEqual(self.levels(), (0, -4))
            stereo.set_level(-40)
            self.assertEqual(self.levels(), (-36, -40))
            stereo.step(4)
            self.assertEqual(self.levels(), (-32, -36))
            stereo.step(-500)
            self.assertEqual(self.levels(), (-36, -40))

    def test_live_ceiling_and_impossible_balance(self):
        self.stereo.ceiling = -4
        self.stereo.set_level(1)
        self.assertEqual(self.levels(), (-4, -8))
        self.stereo.ceiling = -40
        with self.assertRaisesRegex(StereoError, "offset"):
            self.stereo.set_level(-40)
        self.assertEqual(self.levels(), (-4, -8))
        for bad in [True, -41, 13, -0.5]:
            with self.assertRaises(StereoError):
                self.stereo.ceiling = bad

    def test_rejects_level_on_non_ext_asleep_or_invalid_state(self):
        for name, value in (("voicing", "Pure"), ("sleep", True), ("level", 13)):
            with self.subTest(name=name):
                right = monitor("R", -12)
                getattr(right, name).return_value = value
                with self.assertRaises(StereoError):
                    Stereo(self.left, right).step(1)
                self.left.set_level.assert_not_called()
                right.set_level.assert_not_called()

    def test_unsupported_level_only_disables_volume_and_dim(self):
        for level in (13, -41, ProtocolError("unsupported")):
            with self.subTest(level=level):
                right = monitor("R", level)
                if isinstance(level, ProtocolError):
                    right.level.side_effect = level
                pair = Stereo(self.left, right)
                self.assertIsNone(pair.read()[1].level)
                for method, arg in [
                    ("set_level", -8),
                    ("step", 1),
                    ("set_dim", True),
                    ("set_dim", False),
                ]:
                    with self.assertRaisesRegex(StereoError, "supported level"):
                        getattr(pair, method)(arg)
                self.left.set_level.assert_not_called()
                right.set_level.assert_not_called()
                pair.set_mute(True)
                pair.set_input("RCA")
                for channel in pair.read():
                    self.assertTrue(channel.mute)
                    self.assertEqual(channel.input, "RCA")

    def test_malformed_or_timed_out_level_rejects_poll(self):
        for value in (None, True, 128, -129, "1", 0.5):
            with self.subTest(value=value):
                self.right.level.return_value = value
                with self.assertRaisesRegex(StereoError, "Invalid signed"):
                    self.stereo.read()
        self.right.level.side_effect = TimeoutError("timeout")
        with self.assertRaisesRegex(StereoError, "timeout"):
            self.stereo.read()

    def test_dim_poll_and_restore(self):
        self.stereo.set_dim(True)
        self.assertEqual(self.levels(), (-32, -36))
        self.stereo.read()
        self.stereo.set_dim(True)
        self.assertTrue(self.stereo.dimmed)
        self.stereo.set_dim(False)
        self.assertFalse(self.stereo.dimmed)
        self.assertEqual(self.levels(), (-8, -12))

    def test_dim_respects_headroom_and_new_ceiling(self):
        self.stereo.set_level(-26)
        self.stereo.set_dim(True)
        self.assertEqual(self.levels(), (-36, -40))
        self.stereo.ceiling = -30
        self.stereo.set_dim(False)
        self.assertEqual(self.levels(), (-30, -34))

    def test_external_change_discards_dim_restore(self):
        self.stereo.set_dim(True)
        self.right.level.return_value = -38
        self.stereo.set_dim(False)
        self.assertFalse(self.stereo.dimmed)
        self.assertEqual(self.levels(), (-32, -38))

    def test_failed_poll_discards_dim_restore(self):
        self.stereo.set_dim(True)
        self.left.input.side_effect = TimeoutError("No reply")
        with self.assertRaisesRegex(StereoError, "No reply"):
            self.stereo.read()
        self.left.input.side_effect = None
        self.stereo.set_dim(False)
        self.assertEqual(self.levels(), (-32, -36))

    def test_user_level_change_discards_dim_restore(self):
        self.stereo.set_dim(True)
        self.stereo.step(1)
        self.stereo.set_dim(False)
        self.assertEqual(self.levels(), (-31, -35))

    def test_unconfirmed_boost_rolls_back_other_channel(self):
        self.right.set_level.side_effect = None  # Ignore the write.
        with self.assertRaisesRegex(StereoError, "Right level.*read back"):
            self.stereo.step(1)
        self.assertEqual(self.levels(), (-8, -12))

    def test_timeout_after_writing_a_boost_rolls_back_both(self):
        def lose_ack(value):
            self.right.level.return_value = value
            if value == -11:
                raise TimeoutError("No ACK")

        self.right.set_level.side_effect = lose_ack
        with self.assertRaisesRegex(StereoError, "No ACK"):
            self.stereo.step(1)
        self.assertEqual(self.levels(), (-8, -12))

    def test_never_raise_after_partial_attenuation(self):
        self.left.set_level.side_effect = TimeoutError("No ACK")
        with self.assertRaisesRegex(StereoError, "Left level"):
            self.stereo.step(-1)
        self.assertEqual(self.levels(), (-8, -13))
        self.right.set_level.assert_called_once_with(-13)

    def test_wake_and_mute_do_not_require_level(self):
        self.left.level.side_effect = TimeoutError()
        self.stereo.set_sleep(True)
        self.stereo.set_sleep(False)
        self.stereo.set_mute(True)
        for speaker in (self.left, self.right):
            self.assertFalse(speaker.sleep())
            self.assertTrue(speaker.mute())
            speaker.level.assert_not_called()

    def test_input_voicing_and_identify(self):
        self.stereo.set_input("RCA")
        self.stereo.set_voicing("UNR")
        for channel in self.stereo.read():
            self.assertEqual((channel.input, channel.voicing), ("RCA", "UNR"))
        self.stereo.identify(1)
        self.left.identify.assert_not_called()
        self.right.identify.assert_called_once_with()

    def test_bad_controls_cannot_write(self):
        for method, value in [
            ("identify", -1),
            ("step", True),
            ("set_level", 2.5),
            ("set_sleep", 1),
            ("set_mute", "false"),
            ("set_input", "HDMI"),
            ("set_voicing", "EXT"),
            ("set_dim", None),
        ]:
            with self.subTest(method=method, value=value):
                with self.assertRaises(StereoError):
                    getattr(self.stereo, method)(value)
        for call in self.left.mock_calls + self.right.mock_calls:
            self.assertFalse(call[0].startswith("set_"))


if __name__ == "__main__":
    unittest.main()
