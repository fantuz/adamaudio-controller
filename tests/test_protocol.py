"""Exercise real UDP framing using only an ephemeral loopback endpoint."""

import socket
import unittest
from concurrent.futures import ThreadPoolExecutor
from struct import pack, unpack_from

from adamcontroller.protocol import ProtocolError, Speaker


def response(handle, data=b"", *, status=0, count=None):
    if count is None:
        count = int(bool(data))
    return pack("!IIBB", 10 + len(data), handle, status, count) + data


def frame(*replies):
    body = b"".join(replies)
    return bytes.fromhex("3b 0001") + pack("!IBH", 9 + len(body), 3, len(replies)) + body


class SpeakerTests(unittest.TestCase):
    def setUp(self):
        self.peer = self.enterContext(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        self.peer.bind(("127.0.0.1", 0))
        self.peer.settimeout(2)
        self.speaker = Speaker(*self.peer.getsockname())
        self.addCleanup(self.speaker.close)
        self.worker = self.enterContext(ThreadPoolExecutor(max_workers=1))
        self.handle = 0

    def command(self, obj, level, method, argument=b"", *, heartbeat=False):
        if not self.handle or heartbeat:
            beat, addr = self.peer.recvfrom(512)
            self.assertEqual(beat, bytes.fromhex("3b 0001 0000000b 04 0001 001e"))
            self.peer.sendto(beat, addr)
        self.handle += 1
        data, self.addr = self.peer.recvfrom(512)
        self.assertEqual(unpack_from("!BHIBH", data), (59, 1, len(data) - 1, 1, 1))
        self.assertEqual(
            unpack_from("!IIIHHB", data, 10),
            (17 + len(argument), self.handle, obj, level, method, int(bool(argument))),
        )
        self.assertEqual(data[27:], argument)

    def reply(self, *args, **kwargs):
        self.peer.sendto(frame(response(self.handle, *args, **kwargs)), self.addr)

    def test_identity_and_late_replies(self):
        result = self.worker.submit(self.speaker.identity)
        self.command(1, 3, 6)
        self.peer.sendto(b"noise", self.addr)
        self.peer.sendto(frame(response(650, status=5)), self.addr)
        self.reply(b"\x00\x0aADAM Audio\x00\x03A7V\x00\x03v1a")
        self.command(1, 3, 3)
        self.peer.sendto(frame(response(1, status=3), response(2, b"\x00\x05SN01\x00")), self.addr)
        self.assertEqual(result.result(), ("A7V", "SN01"))

    def test_identity_fallback_requires_unsupported_method(self):
        for code in (8, 11):
            result = self.worker.submit(self.speaker.identity)
            self.command(1, 3, 6)
            self.reply(status=code)
            self.command(1, 3, 4)
            self.reply(b"\x00\x03A7V")
            self.command(1, 3, 3)
            self.reply(b"\x00\x04SN01")
            self.assertEqual(result.result(), ("A7V", "SN01"))

    def test_bad_model_has_no_friendly_name_fallback(self):
        for payload in (b"\x00\x03A7V", b"\x00\x05Other\x00\x03A7V\x00\x00"):
            result = self.worker.submit(self.speaker.identity)
            self.command(1, 3, 6)
            self.reply(payload)
            with self.assertRaises(ProtocolError):
                result.result()

    def test_reads(self):
        for name, obj, level, data, expected in (
            ("level", 16842754, 5, b"\xd8", -40),
            ("level", 16842754, 5, b"\x01", 1),
            ("mute", 33619989, 4, b"\x00\x05", True),
            ("mute", 33619989, 4, b"\x00\x01", False),
            ("sleep", 50528364, 4, b"\x00\x01", True),
            ("sleep", 50528364, 4, b"\x00\x00", False),
            ("input", 16842763, 4, b"\x00\x00", "RCA"),
            ("input", 16842763, 4, b"\x00\x01", "XLR"),
            ("voicing", 50397289, 4, b"\x00\x00", "Pure"),
            ("voicing", 50397289, 4, b"\x00\x01", "UNR"),
            ("voicing", 50397289, 4, b"\x00\x02", "Ext"),
        ):
            with self.subTest(name=name, expected=expected):
                result = self.worker.submit(getattr(self.speaker, name))
                self.command(obj, level, 1)
                self.reply(data)
                self.assertEqual(result.result(), expected)

    def test_level_with_limits(self):
        result = self.worker.submit(self.speaker.level)
        self.command(16842754, 5, 1)
        self.reply(b"\xf4\xd8\x0c", count=3)
        self.assertEqual(result.result(), -12)

    def test_writes(self):
        for name, args, obj, level, argument in (
            ("set_level", (-40,), 16842754, 5, b"\xd8"),
            ("set_level", (12,), 16842754, 5, b"\x0c"),
            ("set_mute", (True,), 33619989, 4, b"\x00\x05"),
            ("set_mute", (False,), 33619989, 4, b"\x00\x01"),
            ("set_sleep", (True,), 50528364, 4, b"\x00\x01"),
            ("set_sleep", (False,), 50528364, 4, b"\x00\x00"),
            ("set_input", ("RCA",), 16842763, 4, b"\x00\x00"),
            ("set_input", ("XLR",), 16842763, 4, b"\x00\x01"),
            ("set_voicing", ("Pure",), 50397289, 4, b"\x00\x00"),
            ("set_voicing", ("UNR",), 50397289, 4, b"\x00\x01"),
            ("set_voicing", ("Ext",), 50397289, 4, b"\x00\x02"),
            ("identify", (), 50593804, 5, b"\x01"),
        ):
            with self.subTest(name=name, args=args):
                result = self.worker.submit(getattr(self.speaker, name), *args)
                self.command(obj, level, 2, argument)
                self.reply()
                self.assertIsNone(result.result())

    def test_invalid_arguments_send_nothing(self):
        for name, value in (
            ("set_level", -41),
            ("set_level", 13),
            ("set_level", 1.0),
            ("set_level", True),
            ("set_mute", "False"),
            ("set_sleep", 1),
            ("set_input", "unknown"),
            ("set_voicing", "unknown"),
        ):
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                getattr(self.speaker, name)(value)
        self.peer.setblocking(False)
        with self.assertRaises(BlockingIOError):
            self.peer.recv(512)

    def test_write_rejection(self):
        result = self.worker.submit(self.speaker.set_level, -2)
        self.command(16842754, 5, 2, b"\xfe")
        self.reply(status=6)
        with self.assertRaisesRegex(ProtocolError, "status 6"):
            result.result()

    def test_invalid_packets_and_unknown_states(self):
        for i, packet in enumerate(
            (
                frame(response(1, b"\x00\x01"))[:-1],
                frame(response(2)[:-1]),
                frame(pack("!IIBB", 99, 3, 0, 1)),
                frame(response(4, b"\x00", count=1)),
                frame(response(5, b"\x00\x02")),
                frame(response(6, b"\x00\x05", count=0)),
            )
        ):
            with self.subTest(i=i):
                result = self.worker.submit(self.speaker.mute)
                self.command(33619989, 4, 1)
                self.peer.sendto(packet, self.addr)
                with self.assertRaises(ProtocolError):
                    result.result()

    def test_timeout_and_new_session(self):
        result = self.worker.submit(self.speaker.input)
        self.command(16842763, 4, 1)
        self.peer.sendto(frame(response(2, b"\x00\x00")), self.addr)
        with self.assertRaises(TimeoutError):
            result.result(timeout=2)
        result = self.worker.submit(self.speaker.input)
        self.command(16842763, 4, 1, heartbeat=True)
        self.reply(b"\x00\x01")
        self.assertEqual(result.result(), "XLR")


if __name__ == "__main__":
    unittest.main()
