"""OCP.1 byte-stream tests on loopback. No physical devices or vendor files."""

import socket
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from struct import pack, unpack

from adamcontroller.explorer import inspect_monitor
from adamcontroller.protocol import ProtocolError
from adamcontroller.tcpreader import TcpReader, inspection_endpoint


def string(text):
    return pack("!H", len(text)) + text.encode("ascii")


def response(handle, count, data, status=0):
    body = pack("!IIBB", 10 + len(data), handle, status, count) + data
    return pack("!BHIBH", 59, 1, 9 + len(body), 3, 1) + body


def recv_exact(peer, length):
    data = bytearray()
    while len(data) < length:
        part = peer.recv(length - len(data))
        if not part:
            raise AssertionError("Stream ended before the next request")
        data.extend(part)
    return data


class StreamTests(unittest.TestCase):
    def setUp(self):
        listener = self.enterContext(closing(socket.socket()))
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(2)
        self.reader = self.enterContext(closing(TcpReader(*listener.getsockname(), timeout=1)))
        self.peer = self.enterContext(closing(listener.accept()[0]))
        self.peer.settimeout(2)
        self.beat = bytes.fromhex("3b 0001 0000000b 04 0001 001e")
        self.assertEqual(recv_exact(self.peer, 12), self.beat)
        self.worker = self.enterContext(ThreadPoolExecutor(max_workers=1))

    def request(self, handle, obj, level, method):
        frame = recv_exact(self.peer, 27)
        self.assertEqual(
            unpack("!BHIBHIIIHHB", frame),
            (59, 1, 26, 1, 1, 17, handle, obj, level, method, 0),
        )

    def test_tcp_subwoofer_getters_fragmented_and_coalesced_replies(self):
        future = self.worker.submit(inspect_monitor, self.reader)
        root = bytes.fromhex("0003 0001 0001 0003 0001")
        gain = bytes.fromhex("0004 0001 0001 0001 0005 0001")
        # The device name is deliberately misleading. Only the model governs queries.
        queries = [
            (1, 3, 4, 1, string("A7V")),
            (1, 3, 6, 1, string("ADAM Audio") + string("Sub8 PRO") + string("v1")),
            (1, 3, 3, 1, string("PRIVATE")),
            (1, 3, 1, 1, pack("!H", 1)),
            (1, 3, 20, 0, b""),
            (3, 3, 1, 1, pack("!HIIIH", 1, 1, 0, 3, 0)),
            (100, 1, 1, 1, root),
            (100, 3, 6, 1, pack("!HI", 1, 701) + gain + pack("!I", 100)),
            (701, 1, 5, 1, string("Private role")),
            (701, 4, 1, 3, pack("!fff", -5.5, -10, 10)),
        ]
        for handle, (obj, level, method, count, payload) in enumerate(queries, 1):
            self.request(handle, obj, level, method)
            frame = response(handle, count, payload, 0 if count else 8)
            self.peer.sendall(self.beat + response(999, 0, b"") + frame[:4])
            self.peer.sendall(frame[4:])
        s = future.result(timeout=2)
        self.assertEqual(len(s.requests), len(queries))
        self.assertEqual(s.transport, "tcp")
        self.assertEqual(s.objects[0].setting, "-5.5 dB (range -10 to 10)")
        self.assertEqual(s.firmware_check["comparison"], "unknown")
        self.assertNotIn("PRIVATE", str(s.export()))
        self.assertNotIn("Private role", str(s.export()))
        self.assertFalse(s.a7v_controls)

    def test_impossible_header_aborts_without_waiting_for_body(self):
        future = self.worker.submit(inspect_monitor, self.reader)
        self.request(1, 1, 3, 4)
        self.peer.sendall(pack("!BHIBH", 59, 1, 0xFFFFFFFF, 3, 1))
        report = future.result(timeout=2)
        self.assertEqual([q.result for q in report.requests], ["Invalid"])
        self.assertIn("interrupted", report.notices[0])

    def test_classical_filter_is_read_only_on_the_wire(self):
        # An unrelated object number and a misleading role must not influence the decoder.
        future = self.worker.submit(inspect_monitor, self.reader)
        block = bytes.fromhex("0003 0001 0001 0003 0001")
        classical = bytes.fromhex("0004 0001 0001 0001 0009 0003")
        frequency = bytes.fromhex("0004 0001 0001 0001 0008 0003")
        members = (
            pack("!HI", 2, 880) + classical + pack("!II", 100, 881) + frequency + pack("!I", 100)
        )
        queries = [
            (1, 3, 4, 1, string("Test device")),
            (1, 3, 6, 1, string("ADAM Audio") + string("Sub10 PRO") + string("v1")),
            (1, 3, 3, 1, string("PRIVATE")),
            (1, 3, 1, 1, pack("!H", 1)),
            (1, 3, 20, 0, b""),
            (3, 3, 1, 0, b""),
            (100, 1, 1, 1, block),
            (100, 3, 6, 1, members),
            (880, 1, 5, 1, string("High-pass")),
            (880, 4, 1, 3, pack("!fff", 72.5, 35, 160)),
            (880, 4, 3, 1, b"\x02"),
            (880, 4, 5, 1, b"\x04"),
            (880, 4, 7, 3, pack("!HHH", 4, 1, 6)),
            (880, 2, 1, 1, b"\x01"),
            (881, 1, 5, 1, string("Frequency")),
            (881, 4, 1, 3, pack("!fff", 95, 20, 180)),
        ]
        for handle, (obj, level, method, count, payload) in enumerate(queries, 1):
            self.request(handle, obj, level, method)
            self.peer.sendall(response(handle, count, payload, 0 if count else 8))
        snapshot = future.result(timeout=2)
        self.assertEqual(len(snapshot.requests), len(queries))
        self.assertEqual(snapshot.subwoofer["decoded"], 6)
        settings = snapshot.objects[0].setting
        for part in ("72.5 Hz", "Low-pass", "Linkwitz-Riley", "Order 4", "Enabled"):
            self.assertIn(part, settings)
        self.assertNotIn("High-pass", str(snapshot.export()))
        self.assertIn("95 Hz", snapshot.objects[1].setting)

    def test_truncated_reply_and_closed_stream(self):
        future = self.worker.submit(self.reader._call, 1, 3, 4)
        self.request(1, 1, 3, 4)
        self.peer.sendall(response(1, 1, b"partial")[:-1])
        self.peer.shutdown(socket.SHUT_WR)
        with self.assertRaises(ProtocolError):
            future.result(timeout=2)

    def test_timeout_does_not_reuse_a_partial_frame(self):
        self.reader._timeout = 0.1
        self.peer.sendall(b"\x3b")
        s = inspect_monitor(self.reader)
        self.assertEqual([q.result for q in s.requests], ["Timeout"])

    def test_explicit_port_required_for_tcp(self):
        self.assertEqual(inspection_endpoint("tcp://192.0.2.1:4321"), ("tcp", "192.0.2.1", 4321))
        self.assertEqual(inspection_endpoint("192.0.2.1"), ("udp", "192.0.2.1", 49494))
        for addr in ("192.0.2.1", "192.0.2.1:", "192.0.2.1:0", "224.0.0.1:80", "name:42"):
            with self.subTest(addr=addr), self.assertRaises(ValueError):
                inspection_endpoint("tcp://" + addr)
