"""Synthetic A Series profiles over OCP.1 on loopback, without physical monitors."""

import socket
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from struct import pack, unpack, unpack_from
from threading import Event

from adamcontroller import backplate
from adamcontroller.protocol import ProtocolError, Speaker
from adamcontroller.stereo import Stereo, StereoError

# Keep these expectations independent of the production tables. They describe
# the compatibility profile under test, not measurements of any other model.
GAIN = 0x01010002
MUTE = 0x02010015
SLEEP = 0x0303006C
INPUT = 0x0101000B
VOICING = 0x03010069
IDENTIFY = 0x0304000C
BRIGHTNESS = 0x03030079
# Role, wire format, minimum, maximum, initial value.
CONTROLS = {
    GAIN: ("Gain", "b", -120, 24, -12),
    MUTE: ("Mute", "H", 1, 5, 1),
    SLEEP: ("Sleep", "H", 0, 1, 0),
    INPUT: ("Input", "H", 0, 1, 1),
    VOICING: ("Voicing", "H", 0, 2, 2),
    IDENTIFY: ("Identify", "b", 0, 1, 0),
    0x03010065: ("EQ Bass", "b", -2, 1, 0),
    0x03010066: ("EQ Desk", "b", -2, 0, 0),
    0x03010067: ("EQ Presence", "b", -1, 1, 0),
    0x03010068: ("EQ Treble", "b", -1, 1, 0),
    0x03010063: ("Delay", "B", 0, 100, 0),
    BRIGHTNESS: ("Front LED Brightness", "H", 0, 255, 128),
    0x0303007A: ("Enable Rear Panel LEDs", "H", 0, 1, 1),
    0x0303007B: ("Front LED alternative colours", "H", 0, 1, 0),
}


def string(value):
    return pack("!H", len(value)) + value.encode("ascii")


def class_id(fmt, version=1):
    parts = {"b": (1, 1, 1, 1, 2), "B": (1, 1, 1, 1, 6), "H": (1, 1, 1, 4)}[fmt]
    return pack(f"!H{len(parts)}HH", len(parts), *parts, version)


class Device:
    def __init__(self, model):
        self.model = model
        self.serial = "SIMULATED"
        self.values = {key: spec[-1] for key, spec in CONTROLS.items()}
        self.overrides = {}
        self.writes = []

    def call(self, ono, level, method, arg):
        path = ono, level, method
        if path in self.overrides and not arg:
            return self.overrides[path]
        if path == (1, 3, 6) and not arg:
            return 1, string("ADAM Audio") + string(self.model) + string("Synthetic")
        if path == (1, 3, 3) and not arg:
            return 1, string(self.serial)
        if ono not in CONTROLS:
            raise AssertionError(f"Unexpected object {ono:#010x}")
        role, fmt, low, high, _ = CONTROLS[ono]
        if (level, method) == (1, 1) and not arg:
            return 1, class_id(fmt)
        if (level, method) == (1, 5) and not arg:
            return 1, string(role)
        if level == (4 if fmt == "H" else 5):
            if method == 1 and not arg:
                return 3, pack("!3" + fmt, self.values[ono], low, high)
            if method == 2 and arg:
                (value,) = unpack("!" + fmt, arg)
                if not low <= value <= high:
                    raise AssertionError(f"Out-of-range write to {role}")
                self.writes.append((ono, value))
                self.values[ono] = 0 if ono == IDENTIFY else value
                return 0, b""
        raise AssertionError(f"Unexpected command {path}")


class SeriesWireTests(unittest.TestCase):
    def serve(self, peer, device, stop):
        while not stop.is_set():
            try:
                packet, address = peer.recvfrom(1024)
            except TimeoutError:
                continue
            if packet == bytes.fromhex("3b 0001 0000000b 04 0001 001e"):
                peer.sendto(packet, address)
                continue
            self.assertEqual(unpack_from("!BHIBH", packet), (59, 1, len(packet) - 1, 1, 1))
            size, handle, ono, level, method, params = unpack_from("!IIIHHB", packet, 10)
            arg = packet[27:]
            self.assertEqual((size, params), (17 + len(arg), int(bool(arg))))
            count, data = device.call(ono, level, method, arg)
            reply = pack("!IIBB", 10 + len(data), handle, 0, count) + data
            peer.sendto(pack("!BHIBH", 59, 1, 9 + len(reply), 3, 1) + reply, address)

    @contextmanager
    def monitor(self, model):
        device = Device(model)
        stop = Event()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
            peer.bind(("127.0.0.1", 0))
            peer.settimeout(0.02)
            with ThreadPoolExecutor(max_workers=1) as worker:
                task = worker.submit(self.serve, peer, device, stop)
                try:
                    with closing(Speaker(*peer.getsockname())) as speaker:
                        yield device, speaker
                finally:
                    stop.set()
                    task.result(timeout=2)

    def test_each_profile_controls_and_restores_reported_state(self):
        for model in ("A4V", "A44H", "A7V", "A77H", "A8H", "A8H L", "A8H R"):
            with self.subTest(model=model), self.monitor(model) as (device, speaker):
                original = device.values.copy()
                stereo = Stereo(speaker)
                (channel,) = stereo.read()
                self.assertEqual((channel.model, channel.serial), (model, "SIMULATED"))
                self.assertEqual(
                    (channel.level, channel.input, channel.voicing), (-12, "XLR", "Ext")
                )
                self.assertFalse(device.writes)
                self.assertEqual(stereo.step(-1), (-13,))
                self.assertEqual(stereo.step(1), (-12,))
                stereo.set_mute(True)
                stereo.set_sleep(True)
                stereo.set_sleep(False)
                stereo.set_input("RCA")
                stereo.set_input("XLR")
                stereo.identify(0)
                stereo.set_brightness(32)
                stereo.set_brightness(128)
                stereo.set_voicing("Pure")
                stereo.set_voicing("UNR")
                self.assertEqual(
                    device.writes,
                    [
                        (GAIN, -13),
                        (GAIN, -12),
                        (MUTE, 5),
                        (SLEEP, 1),
                        (SLEEP, 0),
                        (INPUT, 0),
                        (INPUT, 1),
                        (IDENTIFY, 1),
                        (BRIGHTNESS, 32),
                        (BRIGHTNESS, 128),
                        (VOICING, 0),
                        (VOICING, 1),
                    ],
                )
                eq_led = dict(
                    bass=-2, desk=-1, presence=1, treble=-1, brightness=64, rear_leds=0, alternate=1
                )
                for mode, changes in (("UNR", eq_led), ("Ext", {"delay": 7})):
                    if mode == "Ext":
                        stereo.set_voicing(mode)
                    before = backplate.read(speaker)
                    expected = dict(expected_mode=mode, expected_model=model)
                    after = backplate.apply(speaker, channel.serial, before, changes, **expected)
                    self.assertEqual(after, before | changes)
                    restored = backplate.apply(speaker, channel.serial, after, before, **expected)
                    self.assertEqual(restored, before)
                stereo.set_mute(False)
                self.assertEqual(device.values, original)
                self.assertEqual(stereo.read(), (channel,))

    def test_session_locks_backs_up_and_restores_each_experimental_model(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from adamcontroller.history import History, history_serial
        from adamcontroller.session import Session

        with TemporaryDirectory() as folder:
            history = History(Path(folder) / "history.sqlite3")
            for model in ("A4V", "A44H", "A77H", "A8H L"):
                with self.subTest(model=model), self.monitor(model) as (device, speaker):
                    with closing(Session(history)) as session:
                        with patch("adamcontroller.session.Speaker", return_value=speaker):
                            state = session.execute("connect_single", ["127.0.0.1"])
                        self.assertEqual(state.subscriptions, (0,))
                        self.assertFalse(state.enabled)
                        with self.assertRaisesRegex(RuntimeError, "locked"):
                            session.execute("set_mute", True)
                        self.assertFalse(device.writes)
                        session.execute("enable")
                        session.execute("step", -1)
                        self.assertEqual(device.writes, [(GAIN, -13), (IDENTIFY, 1)])
                        before = session.execute("panel_read", 0).panel
                        changed = session.execute("panel_apply", (0, before, {"delay": 6})).panel
                        rows = history.list(history_serial(model, device.serial))
                        self.assertEqual(len(rows), 2)
                        self.assertEqual(history.list(device.serial), [])
                        result = session.execute("panel_restore", (0, changed, rows[-1].id))
                        self.assertEqual(result.panel, before)
                        session.execute("step", 1)
                        self.assertEqual(device.values[GAIN], -12)

    def test_a8h_pair_preserves_offsets_and_addresses_individual_channels(self):
        with self.monitor("A8H L") as (left, a), self.monitor("A8H R") as (right, b):
            right.serial = "SIMULATED-R"
            pair = Stereo(a, b)
            self.assertEqual(pair.trim_channel((1, -1)), (-12, -13))
            self.assertEqual(pair.step(-1), (-13, -14))
            pair.set_dim(True)
            self.assertEqual((left.values[GAIN], right.values[GAIN]), (-37, -38))
            pair.set_dim(False)
            self.assertEqual((left.values[GAIN], right.values[GAIN]), (-13, -14))
            pair.channel_mute((1, True))
            self.assertEqual((left.values[MUTE], right.values[MUTE]), (1, 5))
            pair.set_mute(False)
            self.assertEqual((left.values[MUTE], right.values[MUTE]), (1, 1))

    def test_incompatible_partner_blocks_both_writes(self):
        for models in (("A8H L", "A8H R"), ("A7V", "A4V")):
            with (
                self.subTest(models=models),
                self.monitor(models[0]) as (left, a),
                self.monitor(models[1]) as (right, b),
            ):
                right.serial = "SIMULATED-R"
                pair = Stereo(a, b)
                pair.read()
                right.overrides[INPUT, 1, 5] = (1, string("Unrelated switch"))
                with self.assertRaises(StereoError):
                    pair.set_input("RCA")
                self.assertFalse(left.writes)
                self.assertFalse(right.writes)

    def test_acknowledgement_with_stale_readback_fails_without_replaying_write(self):
        with self.monitor("A44H") as (device, speaker):
            device.overrides[INPUT, 4, 1] = (3, pack("!3H", 1, 0, 1))
            with self.assertRaises(StereoError):
                Stereo(speaker).set_input("RCA")
            self.assertEqual(device.writes, [(INPUT, 0)])

    def test_incompatible_metadata_blocks_the_first_write(self):
        cases = [
            ((GAIN, 5, 1), (3, pack("!3b", -12, -120, 10)), "step", -1),
            ((GAIN, 5, 1), (1, pack("!b", -12)), "step", -1),
            ((MUTE, 1, 1), (1, class_id("B")), "set_mute", True),
            ((SLEEP, 1, 5), (1, string("Input")), "set_sleep", True),
            ((INPUT, 1, 1), (1, class_id("H", version=2)), "set_input", "RCA"),
            ((VOICING, 4, 1), (3, pack("!3H", 2, 0, 3)), "set_voicing", "UNR"),
            ((IDENTIFY, 1, 5), (1, string("Unrelated LED")), "identify", 0),
            ((BRIGHTNESS, 1, 5), (1, string("Unrelated LED")), "set_brightness", 32),
        ]
        for path, response, operation, value in cases:
            with (
                self.subTest(path=path, response=response),
                self.monitor("A4V") as (device, speaker),
            ):
                device.overrides[path] = response
                with self.assertRaises((ProtocolError, StereoError)):
                    getattr(Stereo(speaker), operation)(value)
                self.assertFalse(device.writes)

    def test_panel_rechecks_metadata_after_preview(self):
        with self.monitor("A77H") as (device, speaker):
            before = backplate.read(speaker)
            device.overrides[0x03010063, 1, 5] = (1, string("Unrelated delay"))
            with self.assertRaises(ProtocolError):
                backplate.apply(speaker, "SIMULATED", before, {"delay": 7}, expected_model="A77H")
            self.assertFalse(device.writes)

    def test_replacement_with_same_serial_cannot_inherit_controls(self):
        with self.monitor("A8H L") as (device, speaker):
            stereo = Stereo(speaker)
            stereo.read()
            device.model = "A4V"
            with self.assertRaises(StereoError):
                stereo.set_mute(True)
            self.assertFalse(device.writes)

    def test_subwoofers_and_unknown_models_never_receive_control_writes(self):
        for model in ("Sub8 PRO", "Sub10 PRO", "A8H clone", "A4", "A7X"):
            with self.subTest(model=model), self.monitor(model) as (device, speaker):
                with self.assertRaises(StereoError):
                    Stereo(speaker).set_mute(True)
                self.assertFalse(device.writes)
