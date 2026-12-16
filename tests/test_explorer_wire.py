"""Inspect a synthetic OCA responder, checking the actual datagrams on loopback."""

import socket
import unittest
from concurrent.futures import ThreadPoolExecutor
from struct import pack, unpack_from
from time import monotonic

from adamcontroller.explorer import inspect_monitor
from adamcontroller.protocol import Speaker


def string(value):
    return pack("!H", len(value)) + value.encode("ascii")


def class_id(*fields):
    return pack("!H", len(fields)) + b"".join(pack("!H", n) for n in fields) + b"\x00\x01"


def monitor(browse):
    # Deliberately independent of the controller's method table and decoders.
    replies = {
        (1, 3, 1): pack("!H", 1),
        (1, 3, 3): string("TEST-R"),
        (1, 3, 4): string("A7V"),
        (1, 3, 6): string("ADAM Audio") + string("A7V") + string("Rev A"),
        (1, 3, 20): string("Rev A"),
        (3, 1, 1): class_id(1, 3, 3),
        (3, 3, 1): pack("!HIIIH", 1, 1, 2, 3, 1),
        (0x03050023, 3, 4): bytes.fromhex("80000000 00000001 12bec6c0 00000004"),
        (100, 1, 1): class_id(1, 1, 3),
        (100, 1, 5): string("Root"),
        (100, 3, 5): None,
        (100, 3, 6): None,
        (16842754, 5, 1): pack("!b", -16),
        (16842763, 4, 1): pack("!H", 1),
        (33619989, 4, 1): pack("!H", 1),
        (50397289, 4, 1): pack("!H", 2),
        (50528364, 4, 1): pack("!H", 0),
        **{(ono, 5, 1): b"\x00" for ono in range(50397285, 50397289)},
    }
    if browse:
        sensor = class_id(1, 1, 2, 2, 1)
        unknown = class_id(1, 1, 98)
        for method in (5, 6):
            parent = pack("!I", 100) if method == 6 else b""
            replies[100, 3, method] = (
                pack("!HI", 2, 701) + sensor + parent + pack("!I", 702) + unknown + parent
            )
        replies.update(
            {
                (701, 1, 1): sensor,
                (701, 1, 5): string("Input meter"),
                (701, 3, 1): b"\x01",
                (701, 4, 1): pack("!fff", -17.5, -90, 0),
                (701, 5, 1): b"\x06",
                (702, 1, 1): unknown,
                (702, 1, 5): string("Private control"),
            }
        )
    return replies


class ExplorerWireTests(unittest.TestCase):
    def inspect(self, browse=True, *, recursive=True, model="A7V"):
        allowed = monitor(browse)
        if not recursive:
            allowed[100, 3, 6] = None
        if model != "A7V":
            ids = {1} if model == "Other" else {1, 3, 100, 701, 702}
            allowed = {k: v for k, v in allowed.items() if k[0] in ids}
            allowed[1, 3, 6] = string("ADAM Audio") + string(model) + string("Rev B")
        seen = []
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
            peer.bind(("127.0.0.1", 0))
            peer.settimeout(0.03)
            speaker = Speaker(*peer.getsockname(), timeout=0.1)
            self.addCleanup(speaker.close)
            with ThreadPoolExecutor(max_workers=1) as worker:
                result = worker.submit(inspect_monitor, speaker)
                deadline = monotonic() + 8
                while monotonic() < deadline:
                    try:
                        packet, addr = peer.recvfrom(65535)
                    except TimeoutError:
                        if result.done():
                            break
                        continue
                    if packet == bytes.fromhex("3b 0001 0000000b 04 0001 001e"):
                        peer.sendto(packet, addr)
                        continue
                    size, handle, ono, level, method, args = unpack_from("!IIIHHB", packet, 10)
                    key = (ono, level, method)
                    firmware = key == (0x03050023, 3, 4)
                    if firmware:
                        self.assertEqual(unpack_from("!BHIBH", packet), (59, 1, 27, 1, 1))
                        self.assertEqual((size, args, packet[27:]), (18, 1, b"\x04"))
                    else:
                        self.assertEqual(unpack_from("!BHIBH", packet), (59, 1, 26, 1, 1))
                        self.assertEqual((size, args, len(packet)), (17, 0, 27))
                    seen.append(key)
                    payload = allowed.get(key)
                    count = 3 if key == (701, 4, 1) else int(payload is not None)
                    if firmware and payload:
                        count = 4
                    status = 8 if payload is None else 0  # OcaStatus.NotImplemented
                    data = payload or b""
                    body = pack("!IIBB", 10 + len(data), handle, status, count) + data
                    peer.sendto(pack("!BHIBH", 59, 1, 9 + len(body), 3, 1) + body, addr)
                self.assertEqual(set(seen) - allowed.keys(), set(), "Unexpected OCA methods")
                report = result.result(timeout=1)
                self.assertEqual(
                    [(ono, f"{level}.{method}") for ono, level, method in seen],
                    [(q.ono, q.method) for q in report.requests],
                )
                self.assertTrue({(1, 3, 3), (1, 3, 4), (1, 3, 6)} <= set(seen))
                if model == "A7V":
                    self.assertEqual(seen.count((0x03050023, 3, 4)), 1)
                    self.assertEqual(report.fields["Application firmware"], "2024-10-31 12:27:00")
                    self.assertEqual(report.fields["Firmware ID"], "0x12BEC6C0")
                    self.assertEqual(report.fields["Firmware components"], "#1  1.2.3")
                    self.assertIn((16842754, 5, 1), seen)
                    self.assertIn((100, 3, 6), seen)
                return report

    def test_meter_and_unknown_object(self):
        report = self.inspect()
        objects = {obj.ono: obj for obj in report.objects}
        self.assertEqual(objects[701].role, "Input meter")
        self.assertIn("-17.5", objects[701].reading)
        self.assertEqual(objects[701].law, "RMS")
        self.assertEqual(objects[702].class_id, "1.1.98")

    def test_fall_back_to_get_members(self):
        report = self.inspect(recursive=False)
        self.assertEqual(report.enumeration, "By block")
        self.assertEqual({obj.ono for obj in report.objects}, {701, 702})

    def test_unavailable_block_does_not_trigger_guessed_object_reads(self):
        report = self.inspect(browse=False)
        self.assertFalse(report.objects)
        self.assertEqual(report.fields["Ext trim"], "-8.0 dB")

    def test_conflicting_model_overrides_user_assigned_a7v_name(self):
        report = self.inspect(model="Other")
        self.assertEqual(report.fields["Model"], "Other")
        self.assertFalse(report.objects)

    def test_preview_devices_use_only_standard_getters_even_if_named_a7v(self):
        for model in ("A4V", "A44H", "A77H", "A8H", "Sub8 PRO", "Sub10 PRO"):
            with self.subTest(model=model):
                report = self.inspect(model=model)
                self.assertEqual(report.fields["Firmware components"], "#1  1.2.3")
                self.assertEqual(report.objects[0].law, "RMS")
                self.assertNotIn("Firmware ID", report.fields)
                self.assertNotIn("Ext trim", report.fields)
                self.assertEqual(report.firmware_check["comparison"], "unknown")
