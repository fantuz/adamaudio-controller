"""Independent wire fixtures for A7V backplate preflight, readback and failures."""

import tempfile
import unittest
from pathlib import Path
from struct import pack, unpack
from unittest.mock import patch

from adamcontroller import backplate
from adamcontroller.history import History
from adamcontroller.protocol import ProtocolError, StatusError
from adamcontroller.sample import _class, _text
from adamcontroller.session import Session, VirtualSpeaker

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
            lambda d: setattr(d, "model", "A4V"),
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


class FixtureMonitor(SimulatedDevice, VirtualSpeaker):
    def __init__(self, serial):
        SimulatedDevice.__init__(self)
        VirtualSpeaker.__init__(self, serial, -6)


class SessionHistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = History(Path(tmp.name) / "history.sqlite3")
        self.session = Session(self.store)
        self.addCleanup(self.session.close)
        self.left, self.right = FixtureMonitor("Left"), FixtureMonitor("Right")
        self.run_action = self.session.execute
        with patch("adamcontroller.session.Speaker", side_effect=[self.left, self.right]):
            self.run_action("connect", ["192.0.2.10", "192.0.2.11"])
        self.run_action("enable")
        self.old = self.run_action("panel_read", 1).panel

    def edit(self, **values):
        return self.run_action("panel_apply", (1, self.old, values))

    def test_before_write_is_durable_and_restore_is_reversible(self):
        records = []

        def observe(device):
            independent = History(self.store.path)
            records.append(independent.list(device.serial)[0].reason)

        self.right.after_write = observe
        result = self.edit(brightness=66, alternate=1)
        self.assertEqual(records, ["Before edit"] * 2)
        changed, before = self.store.list("Right")
        self.assertEqual(before.values, self.old)
        self.assertEqual(changed.reason, "Verified edit")
        self.assertEqual(changed.values, result.panel)
        restored = self.run_action("panel_restore", (1, result.panel, before.id))
        self.assertEqual(restored.panel, self.old)
        self.assertEqual(records[2:], ["Before restore"] * 2)
        latest, undo, *_ = self.store.list("Right")
        self.assertEqual(latest.reason, "Verified restore")
        self.assertEqual(undo.values, result.panel)
        self.assertEqual(self.store.list("Left"), [])
        self.assertFalse(self.left.writes)
        self.assertEqual(self.right.level(), -6)
        self.assertEqual(self.right.voicing(), "UNR")

    def test_no_backups_for_identical_values_or_reads(self):
        self.edit(brightness=self.old["brightness"])
        self.run_action("panel_read", 1)
        self.assertFalse(self.store.list("Right"))
        self.assertFalse(self.right.writes)

    def test_no_write_if_prechange_snapshot_cannot_be_committed(self):
        with patch.object(self.store, "record", side_effect=OSError("Full")):
            with self.assertRaisesRegex(RuntimeError, "No change sent"):
                self.edit(desk=-1)
        self.assertFalse(self.right.writes)

    def test_after_write_storage_warning_never_replays_command(self):
        record = self.store.record

        def save(*args):
            if args[-1].startswith("Verified"):
                raise OSError("Full")
            return record(*args)

        with patch.object(self.store, "record", side_effect=save):
            result = self.edit(desk=-1)
        self.assertIn("Readback verified", result.history_warning)
        self.assertEqual(len(self.right.writes), 1)
        self.assertEqual(self.store.list("Right")[0].values, self.old)

    def test_partial_write_preserves_prechange_backup_and_locks(self):
        self.right.after_write = lambda d: d.values.update(brightness=99)
        self.session.run("panel_apply", (1, self.old, {"desk": -1}), 0)
        self.assertFalse(self.session.enabled)
        self.assertEqual(len(self.right.writes), 1)
        self.assertEqual([x.values for x in self.store.list("Right")], [self.old])

    def test_restore_checks_serial_mode_sleep_and_lock(self):
        target = dict(self.old, delay=42, alternate=1)
        wrong = self.store.record("Left", "Ext", target, "Manual snapshot")
        own = self.store.record("Right", "Ext", target, "Manual snapshot")
        with self.assertRaises(ValueError):
            self.run_action("panel_restore", (1, self.old, wrong.id))
        with self.assertRaisesRegex(ValueError, "Ext"):
            self.run_action("panel_restore", (1, self.old, own.id))
        self.right.set_sleep(True)
        with self.assertRaisesRegex(ValueError, "Refresh"):
            self.run_action("panel_restore", (1, self.old, own.id))
        self.run_action("lock")
        with self.assertRaisesRegex(RuntimeError, "locked"):
            self.run_action("panel_restore", (1, self.old, own.id))
        self.assertFalse(self.right.writes)

    def test_stale_live_baseline_and_mode_switch_after_backup(self):
        entry = self.store.record("Right", "UNR", dict(self.old, alternate=1), "Manual snapshot")
        self.right.values.update(desk=-1)
        with self.assertRaisesRegex(ValueError, "Settings changed"):
            self.run_action("panel_restore", (1, self.old, entry.id))
        self.right.values.update(self.old)
        record = self.store.record

        def switch_mode(*args):
            self.right.mode = "Ext"
            return record(*args)

        with patch.object(self.store, "record", side_effect=switch_mode):
            with self.assertRaisesRegex(ProtocolError, "Voicing changed"):
                self.run_action("panel_restore", (1, self.old, entry.id))
        self.assertFalse(self.right.writes)

    def test_shared_brightness_requires_both_backups(self):
        record = self.store.record

        def save(*args):
            if args[0] == "Right":
                raise OSError("Full")
            return record(*args)

        with patch.object(self.store, "record", side_effect=save):
            with self.assertRaisesRegex(RuntimeError, "No change sent"):
                self.run_action("set_brightness", 80)
        self.assertFalse(self.left.writes or self.right.writes)
        self.run_action("set_brightness", 80)
        for side in ("Left", "Right"):
            new, prior, *_ = self.store.list(side)
            self.assertEqual(new.values["brightness"], 80)
            self.assertEqual(prior.values["brightness"], 128)

    def test_demo_uses_isolated_temporary_history(self):
        self.run_action("demo")
        demo = self.session.history
        before = self.run_action("panel_read", 0).panel
        self.run_action("panel_apply", (0, before, {"delay": 1}))
        self.assertEqual(len(demo.list("DEMO-L")), 2)
        self.assertFalse(self.store.path.exists())
        self.session.close()
        self.assertFalse(demo.path.exists())
        self.assertIs(self.session.history, self.store)
