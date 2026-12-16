"""Exercise real wire clients against the lab. All endpoints are 127.0.0.1."""

import json
import select
import socket
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
from time import monotonic
from unittest.mock import patch

from adamcontroller import backplate, cli
from adamcontroller.explorer import inspect_monitor
from adamcontroller.lab import Faults, LabServer
from adamcontroller.protocol import Speaker, StatusError
from adamcontroller.stereo import Stereo, StereoError
from adamcontroller.tcpreader import TcpReader


class LabTests(unittest.TestCase):
    def test_monitor_inventory_and_independent_state(self):
        for model in ("A4V", "A44H", "A7V", "A77H", "A8H"):
            with self.subTest(model=model), LabServer(model) as lab:
                self.assertEqual(lab.address, f"127.0.0.1:{lab.port}")
                self.assertEqual(lab._sock.getsockname(), ("127.0.0.1", lab.port))
                with closing(Speaker("127.0.0.1", lab.port)) as monitor:
                    snapshot = inspect_monitor(monitor)
                    self.assertEqual(snapshot.fields["Model"], model)
                    self.assertEqual(snapshot.fields["Model version"], "Synthetic lab")
                    self.assertTrue(snapshot.fields["Serial"].startswith("LAB-"))
                    self.assertEqual(snapshot.enumeration, "Recursive")
                    self.assertEqual(lab.snapshot()["writes"], 0)
                    (channel,) = Stereo(monitor).read()
                    before = backplate.read(monitor)
                    changed = backplate.apply(
                        monitor,
                        channel.serial,
                        before,
                        {"delay": 10, "brightness": 24},
                        expected_model=model,
                    )
                    self.assertEqual(changed, before | {"delay": 10, "brightness": 24})
                    self.assertEqual(lab.snapshot()["writes"], 2)

    def test_sub_pro_read_only_and_repeated_inspection(self):
        for model in ("Sub8 PRO", "Sub10 PRO"):
            with self.subTest(model=model), LabServer(model) as lab:
                self.assertEqual(lab.address, f"tcp://127.0.0.1:{lab.port}")
                for _ in range(3):
                    with closing(TcpReader("127.0.0.1", lab.port)) as reader:
                        s = inspect_monitor(reader)
                        self.assertEqual(s.fields["Model"], model)
                        self.assertEqual(s.transport, "tcp")
                        self.assertIn("-6.5 dB", s.objects[0].setting)
                        self.assertEqual(s.firmware_check["comparison"], "unknown")
                        with self.assertRaises(StatusError) as ctx:
                            reader._call(501, 4, 2)
                        self.assertEqual(ctx.exception.status, 15)
                with self.assertRaises(ValueError):
                    lab.external("level", 1)
                self.assertEqual(lab.snapshot()["writes"], 0)
            self.assertFalse(lab._worker.is_alive())

    def test_lost_ack_applies_one_write_and_timeout_applies_nothing(self):
        with LabServer() as lab, closing(Speaker("127.0.0.1", lab.port, timeout=0.15)) as monitor:
            lab.configure(offline=True)
            with self.assertRaises(TimeoutError):
                monitor.set_mute(True)
            self.assertEqual(lab.snapshot()["writes"], 0)
            lab.configure(offline=False, lose_ack=True)
            self.assertFalse(monitor.mute())
            with self.assertRaises(TimeoutError):
                monitor.set_mute(True)
            self.assertTrue(monitor.mute())
            self.assertFalse(lab.snapshot()["faults"].lose_ack)
            self.assertEqual(lab.snapshot()["writes"], 1)
            self.assertEqual(lab.snapshot()["dropped"], 2)
            monitor.set_mute(False)
            self.assertFalse(monitor.mute())

    def test_latency_and_unsupported_controls(self):
        with LabServer("A4V") as lab, closing(Speaker("127.0.0.1", lab.port)) as monitor:
            lab.configure(latency_ms=50)
            then = monotonic()
            self.assertFalse(monitor.mute())
            self.assertGreaterEqual(monotonic() - then, 0.04)
            lab.configure(latency_ms=0, unsupported="input")
            with self.assertRaises(StereoError):
                Stereo(monitor).set_input("RCA")
            self.assertEqual(lab.snapshot()["writes"], 0)
            lab.configure(unsupported="")
            Stereo(monitor).set_input("RCA")
            self.assertEqual(lab.snapshot()["values"]["input"], 0)

    def test_replacement_and_external_change_invalidate_stale_control(self):
        with LabServer() as lab, closing(Speaker("127.0.0.1", lab.port)) as monitor:
            pair = Stereo(monitor)
            (channel,) = pair.read()
            self.assertEqual(monitor.subscribe_events(), 7)
            lab.external("voicing", 1)
            self.assertTrue(select.select([monitor._sock], [], [], 2)[0])
            self.assertEqual(monitor.take_events(), {"voicing"})
            with self.assertRaises(StereoError):
                pair.step(1)
            lab.replace_identity()
            self.assertNotEqual(lab.snapshot()["serial"], channel.serial)
            with self.assertRaises(StereoError):
                pair.set_mute(True)
            self.assertEqual(lab.snapshot()["writes"], 0)

    def test_firmware_scenarios_reuse_device_and_never_write(self):
        with (
            patch("adamcontroller.updates._index_path", return_value=None),
            LabServer() as lab,
            closing(Speaker("127.0.0.1", lab.port)) as monitor,
        ):
            for choice, expected in (
                ("older", "older"),
                ("reference", "match"),
                ("newer", "newer"),
                ("missing", "unknown"),
            ):
                lab.configure(firmware=choice)
                s = inspect_monitor(monitor)
                self.assertEqual(s.firmware_check["comparison"], expected)
                self.assertEqual("Firmware ID" in s.fields, choice != "missing")
                self.assertEqual("Firmware components" in s.fields, choice != "missing")
            self.assertEqual(lab.snapshot()["writes"], 0)

    def test_rapid_pair_steps_and_repeated_connections(self):
        with LabServer("A7V") as left, LabServer("A8H") as right:
            right.external("level", -20)
            for _ in range(25):
                with (
                    closing(Speaker("127.0.0.1", left.port)) as a,
                    closing(Speaker("127.0.0.1", right.port)) as b,
                ):
                    self.assertEqual(a.subscribe_events(), 7)
                    pair = Stereo(a, b)
                    for delta in (-1, -1, 1, 1):
                        pair.step(delta)
                    self.assertEqual(pair.levels(pair.read()), (-18, -20))
            self.assertEqual(left.snapshot()["writes"], 100)
            self.assertEqual(right.snapshot()["writes"], 100)
            self.assertEqual(left.snapshot()["dropped"] + right.snapshot()["dropped"], 0)

    def test_malformed_commands_and_invalid_settings_do_not_mutate(self):
        with LabServer() as lab, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
            for data in (b"", b"\x3b" * 500, bytes(4097)):
                peer.sendto(data, ("127.0.0.1", lab.port))
            for key, value in (("level", -41), ("mute", 2), ("sleep", True), ("other", 0)):
                with self.assertRaises(ValueError):
                    lab.external(key, value)
            for fault in ({"latency_ms": -1}, {"unsupported": "other"}, {"firmware": "arbitrary"}):
                with self.assertRaises(ValueError):
                    lab.configure(**fault)
            self.assertEqual(lab.snapshot()["faults"], Faults())
            with closing(Speaker("127.0.0.1", lab.port)) as monitor:
                self.assertEqual(monitor.level(), -18)
            self.assertFalse(lab.snapshot()["writes"])

    def test_cli_bound_duration_and_no_bind_address_override(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(cli.main(["lab", "A4V", "Sub10 PRO", "--seconds", "1", "--json"]), 0)
        rows = json.loads(output.getvalue())
        self.assertEqual([r["model"] for r in rows], ["A4V", "Sub10 PRO"])
        self.assertTrue(rows[0]["address"].startswith("127.0.0.1:"))
        self.assertTrue(rows[1]["address"].startswith("tcp://127.0.0.1:"))
        with redirect_stderr(StringIO()), patch("socket.socket", side_effect=AssertionError):
            for args in (["--bind", "0.0.0.0"], ["--seconds", "0"], ["A4V"] * 3, ["BadModel"]):
                self.assertEqual(cli.main(["lab", *args]), 2)
