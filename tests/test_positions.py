"""Offline serial matching, persisted positions and session routing."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QSettings

from adamcontroller.positions import Positions, key
from adamcontroller.session import ControlOptions, Session, VirtualSpeaker
from adamcontroller.vendor import Device, Layout

LEFT = "TEST-LEFT-0001"
RIGHT = "TEST-RIGHT-0002"
PAIR = Positions(key(LEFT), key(RIGHT))


class PositionsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "positions.ini"

    def preferences(self):
        return QSettings(str(self.path), QSettings.Format.IniFormat)

    def test_round_trip_stores_only_hashes_and_clear_preserves_other_preferences(self):
        settings = self.preferences()
        settings.setValue("other", "retained")
        PAIR.save(settings)
        self.assertEqual(Positions.load(self.preferences()), PAIR)
        raw = self.path.read_bytes()
        for serial in (LEFT, RIGHT):
            self.assertNotIn(serial.encode(), raw)
            self.assertIn(key(serial).encode(), raw)
        Positions().save(settings)
        self.assertEqual(Positions.load(self.preferences()), Positions())
        self.assertEqual(self.preferences().value("other"), "retained")

    def test_ambiguous_and_damaged_preferences_are_ignored(self):
        settings = self.preferences()
        for value in ("invalid", "a/b", f"{key(LEFT)}/{key(LEFT)}", f"/{key(LEFT)}/"):
            settings.setValue("layout/positions", value)
            self.assertEqual(Positions.load(settings), Positions())
        with self.assertRaises(ValueError):
            Positions(key(LEFT), key(LEFT))
        for missing in (None, "", "  "):
            with self.assertRaises(ValueError):
                Positions().assign("Left", missing)

    def test_layout_order_is_independent_of_device_list_order(self):
        devices = {"Right": Device("Right", RIGHT, "", {}), "Left": Device("Left", LEFT, "", {})}
        positions = Positions.from_layout(Layout("Test", "stereo", "Flat", devices))
        self.assertEqual(positions, PAIR)
        self.assertEqual(positions.order((RIGHT, LEFT)), (1, 0))
        self.assertTrue(positions.matches((RIGHT, LEFT)))
        self.assertTrue(positions.matches((LEFT,)))
        self.assertFalse(positions.matches((RIGHT, "UNKNOWN")))
        self.assertEqual(positions.order((RIGHT, "UNKNOWN")), (0, 1))
        self.assertEqual(positions.side(LEFT.lower()), "Monitor")
        self.assertEqual(Positions.from_layout(None), Positions())

    def test_reassigning_moves_the_serial_and_leaves_a_partial_mapping(self):
        moved = PAIR.assign("Right", LEFT)
        self.assertEqual(moved.side(LEFT), "Right")
        self.assertEqual(moved.side(RIGHT), "Monitor")
        self.assertFalse(moved.matches((LEFT, RIGHT)))
        self.assertEqual(moved.order((LEFT, RIGHT)), (0, 1))
        moved.save(self.preferences())
        self.assertEqual(Positions.load(self.preferences()), moved)
        self.assertEqual(moved.assign("Left", RIGHT).order((LEFT, RIGHT)), (1, 0))


class PositionSessionTests(unittest.TestCase):
    # The first entered address belongs to the physical right speaker.
    addresses = ("192.0.2.12", "192.0.2.11")

    def setUp(self):
        self.right = VirtualSpeaker(RIGHT, -10)
        self.left = VirtualSpeaker(LEFT, -14)
        endpoints = dict(zip(self.addresses, (self.right, self.left)))
        factory = patch(
            "adamcontroller.session.Speaker", side_effect=lambda ip, port: endpoints[ip]
        )
        factory.start()
        self.addCleanup(factory.stop)
        self.session = Session()
        self.addCleanup(self.session.close)
        self.options = ControlOptions(positions=PAIR)

    def connect(self):
        return self.session.execute("connect", self.addresses, options=self.options)

    def test_reversed_pair_routes_mute_trim_and_feedback_to_correct_targets(self):
        self.left.identify = Mock()
        self.right.identify = Mock()
        self.left.subscribe_events = Mock(return_value=7)
        self.right.subscribe_events = Mock(return_value=5)
        connected = self.connect()
        self.assertEqual(connected.order, (1, 0))
        self.assertEqual(connected.subscriptions, (7, 5))
        self.assertEqual(tuple(c.serial for c in connected.channels), (LEFT, RIGHT))
        self.assertEqual(self.session.known_pair, (LEFT, RIGHT))
        self.assertFalse(connected.enabled)
        with self.assertRaisesRegex(RuntimeError, "locked"):
            self.session.execute("channel_mute", (0, True))
        self.session.execute("enable")
        self.session.execute("channel_mute", (0, True))
        self.assertTrue(self.left.mute())
        self.assertFalse(self.right.mute())
        result = self.session.execute("trim_channel", (1, -1))
        self.assertEqual((self.left.level(), self.right.level()), (-14, -11))
        self.assertEqual(result.confirmed, (1,))
        self.right.identify.assert_called_once_with()
        self.left.identify.assert_not_called()

    def test_partial_match_preserves_entered_order(self):
        self.left.serial = "NEW"
        result = self.connect()
        self.assertEqual(result.order, (0, 1))
        self.assertEqual(tuple(c.serial for c in result.channels), (RIGHT, "NEW"))
        self.assertFalse(result.enabled)

    def test_single_right_and_unknown_monitor_labels(self):
        for serial, expected in ((RIGHT, "Right"), ("OTHER", "Monitor")):
            self.right.serial = serial
            result = self.session.execute(
                "connect_single", self.addresses[:1], options=self.options
            )
            self.assertEqual(result.order, (0,))
            self.assertEqual(self.session.stereo.sides, (expected,))
            self.assertEqual(self.session.known_pair, (serial,))
            self.assertFalse(result.enabled)

    def test_replaced_monitor_during_initial_reorder_is_rejected_before_subscribing(self):
        # The replacement remains present if the error handler attempts recovery.
        self.left.identity = Mock(
            side_effect=[("A7V", LEFT), ("A7V", "REPLACEMENT"), ("A7V", "REPLACEMENT")]
        )
        self.left.subscribe_events = Mock(return_value=7)
        self.right.subscribe_events = Mock(return_value=7)
        results = []
        self.session.finished.connect(results.append)
        self.session.run("connect", self.addresses, 0, self.options)
        self.assertIn("changed", results[-1].error)
        self.assertFalse(results[-1].recovery)
        self.assertFalse(self.session.enabled)
        self.assertIsNone(self.session.known_pair)
        self.left.subscribe_events.assert_not_called()
        self.right.subscribe_events.assert_not_called()

    def test_replacement_after_connect_blocks_targeted_command_and_locks_control(self):
        self.connect()
        self.session.execute("enable")
        self.left.serial = "NEW"
        results = []
        self.session.finished.connect(results.append)
        self.session.run("channel_mute", (1, True), 0, self.options)
        self.assertIn("changed", results[-1].error)
        self.assertFalse(results[-1].recovery)
        self.assertFalse(self.session.enabled)
        self.assertFalse(self.left.mute() or self.right.mute())

    def test_subscription_failures_preserve_read_only_polling(self):
        self.left.subscribe_events = Mock(side_effect=TimeoutError())
        self.right.subscribe_events = Mock(side_effect=ValueError())
        results = []
        self.session.finished.connect(results.append)
        self.session.run("connect", self.addresses, 0, self.options)
        self.assertFalse(results[0].error)
        self.assertEqual(results[0].subscriptions, (0, 0))
        self.left.set_mute(True)
        poll = self.session.execute("poll")
        self.assertTrue(poll.channels[0].mute)
        self.assertFalse(poll.channels[1].mute)
        self.assertFalse(poll.enabled)

    def test_hint_failure_does_not_suppress_other_monitor_and_close_stops_delivery(self):
        self.left.take_events = Mock(side_effect=OSError())
        self.right.take_events = Mock(return_value={0x03010069, 0x03010063})
        self.connect()
        events = []
        self.session.changed.connect(lambda pair, changes: events.append((pair, changes)))
        self.session.drain_events()
        self.assertEqual(events, [((LEFT, RIGHT), frozenset({0x03010069, 0x03010063}))])
        self.session.close()
        self.session.drain_events()
        self.right.take_events.assert_called_once_with()
