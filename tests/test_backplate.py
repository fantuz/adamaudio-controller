"""Independent wire fixtures for A7V backplate preflight, readback and failures."""

import unittest
from struct import pack, unpack

from adamcontroller import backplate
from adamcontroller.protocol import ProtocolError, StatusError
from adamcontroller.sample import _class, _text

# Numbers and bounds are specified independently from the production profile.
OBJECTS = {
    50397285: ("bass", "EQ Bass", "b", -2, 1),
    50397286: ("desk", "EQ Desk", "b", -2, 0),
    50397287: ("presence", "EQ Presence", "b", -1, 1),
    50397288: ("treble", "EQ Treble", "b", -1, 1),
    50397283: ("delay", "Delay", "B", 0, 100),
    50528377: ("brightness", "Front LED Brightness", "H", 0, 255),
    50528378: ("rear_leds", "Enable Rear Panel LEDs", "H", 0, 1),
    50528379: ("alternate", "Front LED alternative colours", "H", 0, 1),
}


class SimulatedDevice:
    """Only implements the allowed A7V controls. Any other command fails the test."""

    def __init__(self):
        self.values = backplate.demo_defaults()
        self.model = "A7V"
        self.serial = "sim-1"
        self.mode = "UNR"
        self.responses = {}
        self.writes = []
        self.calls = []
        self.after_write = None

    def identity(self):
        return self.model, self.serial

    def voicing(self):
        return self.mode

    def _call(self, obj, level, method, arg=b""):
        path = (obj, level, method)
        self.calls.append(path)
        if path in self.responses:
            value = self.responses[path]
            if isinstance(value, BaseException):
                raise value
            return value
        if path == (1, 3, 6):
            return 1, _text("ADAM Audio") + _text(self.model) + _text("sim")
        key, role, fmt, low, high = OBJECTS[obj]
        if (level, method) == (1, 1):
            return 1, _class({"b": "1.1.1.1.2", "B": "1.1.1.1.6", "H": "1.1.1.4"}[fmt])
        if (level, method) == (1, 5):
            return 1, _text("  " + role)
        if level == (4 if fmt == "H" else 5):
            if method == 1 and not arg:
                return 3, pack("!3" + fmt, self.values[key], low, high)
            if method == 2 and arg:
                self.writes.append((obj, arg))
                self.values[key] = unpack("!" + fmt, arg)[0]
                if self.after_write:
                    self.after_write(self)
                return 0, b""
        raise AssertionError(f"Unexpected command {path}")


class BackplateTests(unittest.TestCase):
    def setUp(self):
        self.device = SimulatedDevice()
        self.before = self.device.values.copy()

    def apply(self, **changes):
        return backplate.apply(self.device, "sim-1", self.before, changes)

    def test_check_metadata_then_poll_values_only(self):
        self.assertEqual(backplate.read(self.device), self.before)
        self.assertEqual(len(self.device.calls), 24)
        self.device.calls.clear()
        self.device.values["presence"] = -1
        self.assertEqual(backplate.read(self.device, validate=False)["presence"], -1)
        self.assertEqual(len(self.device.calls), 8)
        self.assertTrue(
            all(level in (4, 5) and index == 1 for _, level, index in self.device.calls)
        )
        self.assertFalse(self.device.writes)

    def test_read_only_noop(self):
        self.assertEqual(self.apply(**self.before), self.before)
        self.assertFalse(self.device.writes)

    def test_unsupported_metadata_or_bounds_prevent_every_write(self):
        for path, response in (
            ((50528379, 1, 1), (1, _class("1.1.1.4")[:-1] + b"\x02")),
            ((50528379, 1, 1), (1, _class("1.1.1.1.6"))),
            ((50528379, 1, 5), (1, _text("Other switch"))),
            ((50528379, 1, 5), (1, b"\xff")),
            ((50528379, 1, 5), StatusError(8)),
            ((50528379, 4, 1), (1, b"\x00\x00")),
            ((50528379, 4, 1), (3, b"\x00\x00\x01")),
            ((50528379, 4, 1), (3, pack("!3H", 0, 0, 255))),
            ((50528379, 4, 1), (3, pack("!3H", 2, 0, 1))),
            ((1, 3, 6), (1, _text("Other") + _text("A7V") + _text("sim"))),
            ((1, 3, 6), (1, _text("ADAM Audio") + _text("A4V") + _text("sim"))),
            ((1, 3, 6), StatusError(11)),
        ):
            with self.subTest(path=path, response=response):
                self.device.responses = {path: response}
                with self.assertRaises(ProtocolError):
                    self.apply(bass=-1)
                self.assertFalse(self.device.writes)

    def test_identity_and_stale_state(self):
        for model, serial in [("A4V", "sim-1"), ("A7V", ""), ("A7V", "sim-2")]:
            self.device.model, self.device.serial = model, serial
            with self.assertRaises(ProtocolError):
                self.apply(bass=-1)
        self.device.serial = "sim-1"
        self.device.values["brightness"] += 1
        with self.assertRaisesRegex(ProtocolError, "changed"):
            self.apply(bass=-1)
        self.assertFalse(self.device.writes)

    def test_schema_is_strict_before_communication(self):
        for values in (
            {"unknown": 0},
            {"delay": 101},
            {"desk": 1},
            {"rear_leds": True},
            {"bass": -3},
            {"brightness": 1.0},
            {"alternate": "1"},
        ):
            with self.assertRaises(ValueError):
                self.apply(**values)
        with self.assertRaises(ValueError):
            backplate.apply(self.device, "sim-1", {}, {"brightness": 7})
        self.assertFalse(self.device.calls)

    def test_eq_steps_and_limits(self):
        for mode in ("Pure", "UNR"):
            self.setUp()
            self.device.mode = mode
            result = self.apply(bass=-2, desk=-1, presence=1, treble=-1)
            self.assertEqual(
                self.device.writes,
                [
                    (50397285, b"\xfe"),
                    (50397286, b"\xff"),
                    (50397287, b"\x01"),
                    (50397288, b"\xff"),
                ],
            )
            self.assertEqual(result, self.device.values)
            self.assertEqual(self.before, backplate.demo_defaults())
        self.assertEqual(backplate.SPECS["bass"].display(-2), "-4 dB")
        self.assertEqual(backplate.SPECS["treble"].display(1), "+1.5 dB")

    def test_delay_and_led_encodings(self):
        self.device.mode = "Ext"
        result = self.apply(delay=100, brightness=255, alternate=1, rear_leds=0)
        self.assertEqual(
            self.device.writes,
            [
                (50397283, b"d"),
                (50528377, b"\x00\xff"),
                (50528378, b"\x00\x00"),
                (50528379, b"\x00\x01"),
            ],
        )
        self.assertEqual(result, self.device.values)
        self.assertEqual(backplate.SPECS["delay"].display(7), "0.7 ms")
        self.assertEqual(backplate.SPECS["rear_leds"].display(0), "Off")

    def test_incompatible_batch_fails_before_even_an_led_change(self):
        for mode, field in (
            ("Pure", "delay"),
            ("UNR", "delay"),
            ("Ext", "bass"),
            ("Other", "presence"),
        ):
            self.device.mode = mode
            with self.assertRaises(ValueError):
                self.apply(**{field: 1, "brightness": 14})
        self.assertFalse(self.device.writes)

    def test_failed_ack_readback_reassignment_or_external_change_stops_the_batch(self):
        def lost_ack(_):
            raise TimeoutError("No acknowledgement")

        def invalid_ack(device):
            device.responses[(50397286, 5, 2)] = (1, b"\x00")

        for hook in (
            lost_ack,
            lambda d: d.values.update(bass=0),
            lambda d: setattr(d, "serial", "sim-2"),
            lambda d: setattr(d, "mode", "Ext"),
            lambda d: d.values.update(desk=-2),
            invalid_ack,
        ):
            with self.subTest(hook=hook):
                self.setUp()
                self.device.after_write = hook
                with self.assertRaisesRegex(ProtocolError, "partial"):
                    self.apply(bass=-1, desk=-1, treble=1)
                self.assertEqual(self.device.writes, [(50397285, b"\xff")])

    def test_final_readback_catches_external_edit_to_another_field(self):
        self.device.after_write = lambda d: d.values.update(brightness=100)
        with self.assertRaisesRegex(ProtocolError, "Final monitor state"):
            self.apply(treble=1)
        self.assertEqual(self.device.writes, [(50397288, b"\x01")])
