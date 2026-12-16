"""Offline EV1 framing, idle drains and interleaving with requests over loopback."""

import select
import socket
import unittest
from concurrent.futures import ThreadPoolExecutor
from struct import pack, unpack_from
from time import monotonic
from unittest.mock import patch

from adamcontroller.events import EMITTERS, notification_sources, subscription
from adamcontroller.protocol import Speaker

VOICING = 0x03010069
INPUT = 0x0101000B
LEVEL = 0x01010002


def packet(kind, *messages):
    body = b"".join(messages)
    return pack("!BHIBH", 59, 1, len(body) + 9, kind, len(messages)) + body


def notification(ono=VOICING, value=b"\x00\x01"):
    # Null subscriber method, two arguments, empty context, PropertyChanged.
    data = bytes(8) + b"\x02\0\0" + pack("!IHHHH", ono, 1, 1, 4, 1) + value + b"\x01"
    return packet(2, pack("!I", 4 + len(data)) + data)


class EventEncodingTests(unittest.TestCase):
    def test_a7v_subscription(self):
        args = bytes.fromhex("03010069 0001 0001 00000000 00000000 0000 01 0000")
        self.assertEqual(subscription(VOICING), args)
        self.assertEqual(subscription(VOICING, remove=True), args[:16])
        with self.assertRaises(ValueError):
            subscription(1)

    def test_events_are_invalidations_only(self):
        for emitter in EMITTERS:
            data = notification(emitter, b"\xfe")
            self.assertEqual(notification_sources(data), {emitter})
        batch = packet(2, notification()[10:], notification(1)[10:], notification(INPUT)[10:])
        self.assertEqual(notification_sources(batch), {VOICING, INPUT})
        self.assertEqual(notification_sources(notification(0x03050023)), set())

    def test_malformed_notification_has_no_effect(self):
        valid = notification()
        for i in range(len(valid)):
            self.assertFalse(notification_sources(valid[:i]))
        for index in (0, 2, 6, 7, 9, 13, 19, 22, 24, 30, 32, 34, 36):
            broken = bytearray(valid)
            if index == 34:
                broken[index] = 0  # Reserved property definition level.
            else:
                broken[index] ^= 1
            with self.subTest(index=index):
                self.assertFalse(notification_sources(bytes(broken)))
        # An incomplete second notification invalidates the whole batch.
        self.assertFalse(notification_sources(packet(2, valid[10:], b"x")))
        self.assertFalse(notification_sources(packet(2, valid[10:] + b"x")))
        self.assertFalse(notification_sources(notification(value=b"")))


class SpeakerEventsTests(unittest.TestCase):
    def setUp(self):
        self.peer = self.enterContext(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        self.peer.bind(("127.0.0.1", 0))
        self.peer.settimeout(2)
        self.speaker = Speaker(*self.peer.getsockname())
        self.addCleanup(self.speaker.close)
        self.worker = self.enterContext(ThreadPoolExecutor(max_workers=1))

    def read_request(self, *, removal=False):
        raw, self.addr = self.peer.recvfrom(512)
        if raw[7] == 4:
            raw, self.addr = self.peer.recvfrom(512)
        self.assertEqual(unpack_from("!BHIBH", raw), (59, 1, len(raw) - 1, int(not removal), 1))
        size, self.handle, obj, level, method, argc = unpack_from("!IIIHHB", raw, 10)
        self.assertEqual(size, len(raw) - 10)
        return obj, level, method, argc, raw[27:]

    def respond(self, data=b"", status=0):
        msg = pack("!IIBB", len(data) + 10, self.handle, status, int(bool(data))) + data
        self.peer.sendto(packet(3, msg), self.addr)

    def subscribe(self, reject=None):
        result = self.worker.submit(self.speaker.subscribe_events)
        for obj in EMITTERS:
            self.assertEqual(self.read_request(), (4, 3, 1, 5, subscription(obj)))
            self.respond(status=5 if obj == reject else 0)
        self.assertEqual(result.result(), 7 if reject is None else 6)

    def expect_idle_events(self, expected):
        # A successful loopback send need not be readable yet, especially on
        # macOS. As in the session timer, allow a burst to span several drains.
        seen = set()
        deadline = monotonic() + 2
        while True:
            ready, _, _ = select.select(
                [self.speaker._sock], [], [], max(0, deadline - monotonic())
            )
            self.assertTrue(ready, f"Timed out waiting for {expected - seen}")
            seen.update(self.speaker.take_events())
            if seen >= expected or monotonic() >= deadline:
                break
        self.assertEqual(seen, expected)

    def test_idle_burst_and_cleanup(self):
        self.subscribe()
        self.assertEqual(self.speaker.subscribe_events(), 7)
        self.assertFalse(self.speaker.take_events())
        timeout = self.speaker._sock.gettimeout()
        for event in (notification(), notification(), notification(INPUT), b"noise"):
            self.peer.sendto(event, self.addr)
        self.expect_idle_events({"voicing", "input"})
        self.assertFalse(self.speaker.take_events())
        self.assertEqual(self.speaker._sock.gettimeout(), timeout)
        self.speaker.close()
        removals = {self.read_request(removal=True) for _ in range(7)}
        self.assertEqual(
            removals,
            {(4, 3, 2, 2, subscription(obj, remove=True)) for obj in EMITTERS},
        )
        self.assertFalse(self.speaker.take_events())
        self.assertEqual(self.speaker.event_count, 0)

    def test_interleaved_event_keeps_authoritative_readback(self):
        self.subscribe()
        read = self.worker.submit(self.speaker.level)
        self.assertEqual(self.read_request(), (LEVEL, 5, 1, 0, b""))
        self.peer.sendto(notification(LEVEL, b"\x03"), self.addr)
        self.peer.sendto(notification(INPUT), self.addr)
        self.respond(b"\xf8")
        self.assertEqual(read.result(), -8)
        self.assertEqual(self.speaker.take_events(), {"level", "input"})
        self.assertFalse(self.speaker.take_events())

    def test_rejected_source_cannot_raise_event(self):
        self.subscribe(reject=VOICING)
        self.peer.sendto(notification(), self.addr)
        self.expect_idle_events(set())
        self.peer.sendto(notification(INPUT), self.addr)
        self.expect_idle_events({"input"})

    def test_unsupported_and_lost_reply_leave_reading_available(self):
        for status in (11, None):
            with self.subTest(status=status):
                attempt = self.worker.submit(self.speaker.subscribe_events)
                self.assertEqual(self.read_request()[:4], (4, 3, 1, 5))
                if status is not None:
                    self.respond(status=status)
                self.assertEqual(attempt.result(timeout=1), 0)
                read = self.worker.submit(self.speaker.input)
                self.assertEqual(self.read_request(), (INPUT, 4, 1, 0, b""))
                self.respond(b"\0\1")
                self.assertEqual(read.result(), "XLR")

    def test_subscription_budget_and_malformed_ack(self):
        with patch.object(self.speaker, "_call", return_value=(1, b"x")) as call:
            self.assertEqual(self.speaker.subscribe_events(), 0)
            self.assertEqual(call.call_count, 1)
        with (
            patch("adamcontroller.protocol.monotonic", side_effect=[0, 1.45, 1.51]),
            patch.object(self.speaker, "_call", return_value=(0, b"")) as call,
        ):
            self.assertEqual(self.speaker.subscribe_events(), 1)
            self.assertAlmostEqual(call.call_args.kwargs["timeout"], 0.05)
            self.assertEqual(call.call_count, 1)


if __name__ == "__main__":
    unittest.main()
