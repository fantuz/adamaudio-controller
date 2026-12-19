"""Independent wire fixtures and real UDP exchanges on 127.0.0.1 only."""

import hmac
import socket
import unittest
from struct import pack
from threading import Event, current_thread
from unittest.mock import Mock, patch

from adamcontroller.automation import Gateway as SharedGateway
from adamcontroller.osc import OscServer, _decode, _Feedback

TOKEN = "0123456789abcdef" * 3
KEY = TOKEN.encode() + bytes(4)
STATUS = b"/adam/status\0\0\0\0,s\0\0" + KEY
STEP = b"/adam/step\0\0,si\0" + KEY
MUTE = b"/adam/mute\0\0,si\0" + KEY
DIM = b"/adam/dim\0\0\0,si\0" + KEY
WATCH = b"/adam/watch\0,si\0" + KEY
WATCH_NAME = b"watch\0\0\0"
STATE = b"/adam/state\0"
RESULT = b"/adam/result\0\0\0\0,si\0"


class Gateway:
    def __init__(self):
        self.calls = []
        self.state = dict(
            mode="demo",
            model="A7V",
            connected=True,
            left_db=-9.0,
            right_db=-8.5,
            muted=False,
            dimmed=False,
            controls=True,
            age_ms=23.25,
            private="never send this",
        )

    def request(self, token, action, value=None):
        self.calls.append((action, value, current_thread()))
        if not hmac.compare_digest(token, TOKEN):
            return 401, {"error": "private"}
        if action == "status":
            return 200, self.state
        if self.state["mode"] != "demo" or not self.state["controls"]:
            return 403, {"error": "private"}
        return 202, {"accepted": True}


class StrictWireFormat(unittest.TestCase):
    def test_exact_shapes(self):
        for message, key, value in (
            (STATUS, "status", None),
            (STEP + pack("!i", -1), "step", -1),
            (MUTE + pack("!i", 0), "mute", False),
            (DIM + pack("!i", 1), "dim", True),
            (WATCH + pack("!i", 60), "watch", 60),
            (WATCH + pack("!i", 0), "watch", 0),
        ):
            self.assertEqual(len(message), 72)
            decoded = _decode(message)
            self.assertEqual(decoded, (TOKEN, key, value))
            self.assertIs(type(decoded[2]), type(value))

    def test_all_truncations_and_trailing_data(self):
        for message in (STATUS, STEP + pack("!i", 1), WATCH + pack("!i", 1)):
            for i in range(len(message)):
                self.assertIsNone(_decode(message[:i]))
            self.assertIsNone(_decode(message + bytes(4)))
            self.assertIsNone(_decode(message + message))

    def test_watch_has_only_a_bounded_integer_lease(self):
        for bad in (-1, 61, 9000, 2**31 - 1, -(2**31)):
            self.assertIsNone(_decode(WATCH + pack("!i", bad)))
        self.assertIsNone(_decode(WATCH.replace(b",si", b",sf") + pack("!f", 1)))
        self.assertIsNone(_decode(WATCH + pack("!ii", 1, 9000)))

    def test_exact_address_and_type_tags_only(self):
        for packet in (
            STATUS.replace(b"status", b"STATUS"),
            STATUS.replace(b"status", b"sta*us"),
            STATUS.replace(b"/adam/", b"/test/"),
            STATUS.replace(b",s\0\0", b",si\0"),
            STEP.replace(b",si", b",sf") + pack("!f", 1),
            MUTE.replace(b",si", b",sT") + bytes(4),
            DIM.replace(b",si", b",is") + bytes(4),
            b"#bundle\0" + bytes(64),
        ):
            self.assertEqual(len(packet), 72)
            self.assertIsNone(_decode(packet))

    def test_every_null_and_padding_byte_must_be_zero(self):
        for packet in (STATUS, STEP + pack("!i", -1)):
            for i, b in enumerate(packet):
                if b == 0:
                    self.assertIsNone(_decode(packet[:i] + b"x" + packet[i + 1 :]))

    def test_token_is_exactly_48_lowercase_hex_digits(self):
        for bad in (b"Z", b"A", b"g", b"\0", b"\xff", b"/", b" "):
            self.assertIsNone(_decode(STATUS[:20] + bad + STATUS[21:]))
        self.assertIsNone(_decode(STATUS[:-5] + bytes(5)))
        self.assertIsNone(_decode(STATUS[:-4] + b"a" + bytes(3)))

    def test_only_signed_unit_steps(self):
        for bad in (0, 2, -2, 2**31 - 1, -(2**31)):
            self.assertIsNone(_decode(STEP + pack("!i", bad)))
        self.assertIsNone(_decode(STEP + pack("<i", 1)))

    def test_boolean_actions_only_accept_zero_and_one(self):
        for header in MUTE, DIM:
            for bad in (2, -1, 127, 2**31 - 1, -(2**31)):
                self.assertIsNone(_decode(header + pack("!i", bad)))

    def test_invalid_ports_before_socket_creation(self):
        with patch("socket.socket", side_effect=AssertionError):
            for bad in -1, 65536, "9000", True, None, 9000.5:
                with self.assertRaises(ValueError):
                    OscServer(Gateway(), bad)
            server = OscServer(Gateway())
            server.close()


class LoopbackOSC(unittest.TestCase):
    def setUp(self):
        self.gateway = Gateway()
        self.server = OscServer(self.gateway).start()
        self.addCleanup(self.server.close)
        self.client = self.new_client()

    def new_client(self):
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(client.close)
        client.settimeout(2)
        client.connect(("127.0.0.1", self.server.port))
        return client

    def exchange(self, packet, client=None):
        client = client or self.client
        client.send(packet)
        return client.recv(1024)

    def silent(self, packet):
        self.client.settimeout(0.12)
        try:
            with self.assertRaises(TimeoutError):
                self.exchange(packet)
        finally:
            self.client.settimeout(2)

    def test_status_is_typed_redacted_and_uses_worker(self):
        expected = (
            STATE
            + b",sisffiiif\0\0demo\0\0\0\0"
            + pack("!i", 1)
            + b"A7V\0"
            + pack("!ffiiif", -9, -8.5, 0, 0, 1, 23.25)
        )
        self.assertEqual(self.exchange(STATUS), expected)
        self.assertEqual(self.gateway.calls, [("status", None, self.server._worker)])
        self.assertIsNot(self.gateway.calls[0][2], current_thread())

    def test_one_missing_level_preserves_other_side(self):
        self.gateway.state.update(left_db=None, model="mixed", muted=True, dimmed=True)
        expected = (
            STATE
            + b",sisNfiiif\0\0demo\0\0\0\0"
            + pack("!i", 1)
            + b"mixed\0\0\0"
            + pack("!fiiif", -8.5, 1, 1, 1, 23.25)
        )
        self.assertEqual(self.exchange(STATUS), expected)
        self.gateway.state.update(left_db=-9.0, right_db=None)
        self.assertIn(b",sisfNiiif\0\0", self.exchange(STATUS))

    def test_no_levels_never_invents_zero_db(self):
        self.gateway.state.update(
            left_db=None, right_db=None, connected=False, controls=False, model="unknown"
        )
        expected = (
            STATE
            + b",sisNNiiif\0\0demo\0\0\0\0"
            + pack("!i", 0)
            + b"unknown\0"
            + pack("!iiif", 0, 0, 0, 23.25)
        )
        self.assertEqual(self.exchange(STATUS), expected)

    def test_all_control_values_mapped_and_never_implicitly_repeated(self):
        for header, action, padded, values in (
            (STEP, "step", b"step\0\0\0\0", (-1, 1)),
            (MUTE, "mute", b"mute\0\0\0\0", (True, False)),
            (DIM, "dim", b"dim\0", (False, True)),
        ):
            for value in values:
                reply = self.exchange(header + pack("!i", value))
                self.assertEqual(reply, RESULT + padded + pack("!i", 202))
                last = self.gateway.calls[-1]
                self.assertEqual(last[:2], (action, value))
                self.assertIs(type(last[1]), type(value))
        self.assertEqual(len(self.gateway.calls), 6)

    def test_token_changes_and_gateway_errors_do_not_leak(self):
        self.silent(STATUS.replace(KEY, b"f" * 48 + bytes(4)))
        self.assertEqual(len(self.gateway.calls), 1)
        for code in 400, 403, 409, 429, 503:
            with patch.object(
                self.gateway, "request", return_value=(code, {"error": "private " + TOKEN})
            ):
                self.assertEqual(self.exchange(STATUS), RESULT + b"status\0\0" + pack("!i", code))
        self.assertTrue(self.exchange(STATUS).startswith(STATE))

    def test_each_action_obeys_current_gateway_lock(self):
        for mode in "demo", "live":
            self.gateway.state.update(mode=mode, controls=False)
            reply = self.exchange(STEP + pack("!i", 1))
            self.assertEqual(reply, RESULT + b"step\0\0\0\0" + pack("!i", 403))
            self.assertIn(mode.encode(), self.exchange(STATUS))

    def test_malformed_and_oversized_packets_cannot_reach_gateway(self):
        for packet in (
            STATUS + b"\0",
            STATUS + bytes(1024),
            STATUS[:-1],
            STEP + pack("!i", 5),
            bytes(72),
        ):
            self.client.send(packet)
        self.assertTrue(self.exchange(STATUS).startswith(STATE))
        self.assertEqual(len(self.gateway.calls), 1)

    def test_bad_gateway_status_does_not_stop_receiver(self):
        for changes in (dict(left_db=float("nan")), dict(model="bad\x00field"), dict(controls=1)):
            with patch.dict(self.gateway.state, changes):
                self.silent(STATUS)
        with patch.object(self.gateway, "request", side_effect=TimeoutError("private")):
            self.silent(STATUS)
        self.assertTrue(self.exchange(STATUS).startswith(STATE))

    def test_rate_budget_shared_between_clients_and_resets(self):
        second = self.new_client()
        with patch("adamcontroller.osc.monotonic", return_value=0) as clock:
            for _ in range(16):
                for client in (self.client, second):
                    self.assertTrue(self.exchange(STATUS, client).startswith(STATE))
            self.silent(STEP + pack("!i", -1))
            self.assertEqual(len(self.gateway.calls), 32)
            clock.return_value = 1.01
            self.assertTrue(self.exchange(STATUS).startswith(STATE))
            self.assertTrue(all(call[0] == "status" for call in self.gateway.calls))

    def test_binding_is_synchronous_exclusive_and_released(self):
        port = self.server.port
        self.assertGreater(port, 0)
        self.assertEqual(self.server._sock.getsockname(), ("127.0.0.1", port))
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as second:
                second.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                with self.assertRaises(OSError):
                    second.bind(("127.0.0.1", port))
        replacement = OscServer(self.gateway, port)
        self.addCleanup(replacement.close)
        with self.assertRaises(OSError):
            replacement.start()
        with self.assertRaises(RuntimeError):
            self.server.start()
        worker = self.server._worker
        self.server.close()
        self.server.close()
        self.assertFalse(worker.is_alive())
        replacement.start()
        self.assertEqual(replacement.port, port)
        self.assertTrue(self.exchange(STATUS).startswith(STATE))

    def test_no_traffic_during_idle_and_reuse_after_close(self):
        self.assertFalse(Event().wait(0.07))
        self.assertFalse(self.gateway.calls)
        self.server.close()
        self.server.start()
        client = self.new_client()
        self.assertTrue(self.exchange(STATUS, client).startswith(STATE))

    def test_simulated_non_loopback_source_never_calls_gateway(self):
        # No packet is sent outside loopback. A fake socket exercises the peer filter.
        sock = Mock()
        stop = Event()
        peers = iter((("192.0.2.1", 1000), ("127.0.0.1", self.server.port), ("127.0.0.1", 0)) * 2)
        packets = iter([STATUS] * 3 + [WATCH + pack("!i", 60)] * 3)

        def receive(_size):
            peer = next(peers, None)
            if peer is None:
                stop.set()
                raise TimeoutError
            return next(packets), peer

        sock.recvfrom.side_effect = receive
        self.server._serve(sock, stop)
        self.assertFalse(self.gateway.calls)
        sock.sendto.assert_not_called()

    def test_shutdown_during_status_suppresses_reply(self):
        sock = Mock()
        sock.recvfrom.return_value = (
            STATUS,
            ("127.0.0.1", 1234 if self.server.port != 1234 else 1235),
        )
        stop = Event()

        def stopped(*_args):
            stop.set()
            return 200, self.gateway.state

        with patch.object(self.gateway, "request", side_effect=stopped):
            self.server._serve(sock, stop)
        sock.sendto.assert_not_called()


class SharedGatewayOSC(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        with patch.dict("os.environ", ADAM_CONTROLLER_TOKEN=TOKEN):
            self.gateway = SharedGateway(controls=True, clock=lambda: self.now)
        self.addCleanup(self.gateway.close)
        self.server = OscServer(self.gateway).start()
        self.addCleanup(self.server.close)
        self.client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(self.client.close)
        self.client.settimeout(2)
        self.client.connect(("127.0.0.1", self.server.port))
        self.state = dict(
            mode="demo",
            model="A7V",
            connected=True,
            left_db=-9.0,
            right_db=-9.0,
            muted=False,
            dimmed=False,
        )
        self.gateway.publish(self.state, self.now, ready=True)

    def result(self, message, padded_action, expected):
        self.client.send(message)
        self.assertEqual(self.client.recv(1024), RESULT + padded_action + pack("!i", expected))

    def test_demo_commands_share_one_expiring_slot(self):
        self.result(MUTE + pack("!i", 1), b"mute\0\0\0\0", 202)
        self.result(DIM + pack("!i", 0), b"dim\0", 409)
        self.assertEqual(self.gateway.take(), ("mute", True))
        self.assertIsNone(self.gateway.take())
        self.gateway.publish(self.state, self.now, ready=True)
        self.result(STEP + pack("!i", 1), b"step\0\0\0\0", 202)
        self.now += 0.5
        self.assertIsNone(self.gateway.take())

    def test_live_and_stale_snapshots_never_allow_commands(self):
        self.gateway.publish(dict(self.state, mode="live"), self.now, ready=True)
        self.client.send(STATUS)
        self.assertIn(b"live\0\0\0\0", self.client.recv(1024))
        self.result(DIM + pack("!i", 1), b"dim\0", 403)
        self.now += 7
        self.result(STATUS, b"status\0\0", 503)
        self.result(DIM + pack("!i", 1), b"dim\0", 503)
        self.assertIsNone(self.gateway.take())

    def test_wrong_token_cannot_fill_slot(self):
        self.client.send(MUTE.replace(KEY, b"0" * 48 + bytes(4)) + pack("!i", 1))
        self.result(DIM + pack("!i", 1), b"dim\0", 202)
        self.assertEqual(self.gateway.take(), ("dim", True))
        self.assertIsNone(self.gateway.take())

    def silence(self):
        self.client.settimeout(0.15)
        try:
            with self.assertRaises(TimeoutError):
                self.client.recv(1024)
        finally:
            self.client.settimeout(2)

    def test_watch_live_redaction_changes_and_cancellation(self):
        with patch("adamcontroller.osc.monotonic", side_effect=lambda: self.now):
            state = dict(self.state, mode="live", private=TOKEN, left_db=None)
            self.gateway.publish(state, self.now, ready=True)
            self.client.send(WATCH + pack("!i", 30))
            start = self.client.recv(1024)
            self.assertIn(b",sisNfiiif\0\0live", start)
            self.assertNotIn(TOKEN.encode(), start)
            self.now += 0.25
            self.silence()  # Age alone never generates a packet.
            self.gateway.publish(dict(state, muted=True), self.now)
            self.now += 0.25
            update = self.client.recv(1024)
            self.assertTrue(update.startswith(STATE))
            self.assertEqual(update[-16:-4], pack("!iii", 1, 0, 0))
            self.assertNotIn(TOKEN.encode(), update)
            self.result(WATCH + pack("!i", 0), WATCH_NAME, 200)
            self.gateway.publish(state, self.now)
            self.now += 1
            self.silence()
            self.assertIsNone(self.gateway.take())

    def test_bad_token_and_stop_leave_no_lease_on_same_port(self):
        with patch("adamcontroller.osc.monotonic", side_effect=lambda: self.now):
            self.client.send(WATCH.replace(KEY, b"0" * 48 + bytes(4)) + pack("!i", 30))
            self.silence()
            self.gateway.publish(dict(self.state, left_db=-5), self.now)
            self.now += 1
            self.silence()
            self.client.send(WATCH + pack("!i", 30))
            self.assertTrue(self.client.recv(1024).startswith(STATE))
            self.server.close()
            replacement = OscServer(self.gateway, self.server.port).start()
            self.addCleanup(replacement.close)
            self.gateway.publish(self.state, self.now)
            self.now += 1
            self.client.send(STATUS)
            self.assertTrue(self.client.recv(1024).startswith(STATE))
            self.silence()

    def test_watch_is_scoped_to_studio_target_and_members(self):
        target = "a" * 32
        with patch.dict("os.environ", ADAM_CONTROLLER_TOKEN=TOKEN):
            first = SharedGateway(target=target, members=("old",))
            active = SharedGateway(target=target, members=("new",), clock=lambda: self.now)
        self.addCleanup(first.close)
        self.addCleanup(active.close)
        server = OscServer(active).start()
        self.addCleanup(server.close)
        active.publish(self.state, self.now)
        self.client.connect(("127.0.0.1", server.port))
        address = b"/adam/" + target.encode() + b"/watch" + bytes(4)
        valid = address + b",si\0" + active.token.encode() + bytes(4) + pack("!i", 15)
        for packet in (
            WATCH + pack("!i", 15),
            valid.replace(target.encode() + b"/", b"b" * 32 + b"/"),
            valid.replace(active.token.encode(), first.token.encode()),
        ):
            self.client.send(packet)
            self.silence()
        self.client.send(valid)
        initial = self.client.recv(1024)
        prefix = active.osc_base.encode() + b"/state"
        self.assertTrue(initial.startswith(prefix))
        active.publish(dict(self.state, dimmed=True), self.now)
        changed = self.client.recv(1024)
        self.assertTrue(changed.startswith(prefix))
        self.assertNotIn(active.token.encode(), changed)

    def test_feedback_capacity_rate_renewal_and_exact_expiry(self):
        feed = _Feedback(self.gateway, "/adam")
        peers = [("127.0.0.1", port) for port in range(5000, 5005)]
        sock, stop = Mock(), Event()
        for peer in peers[:4]:
            self.assertTrue(feed.watch(peer, TOKEN, 1, self.now).startswith(STATE))
        self.assertEqual(
            feed.watch(peers[4], TOKEN, 1, self.now), RESULT + WATCH_NAME + pack("!i", 429)
        )
        self.assertTrue(feed.watch(peers[0], TOKEN, 2, self.now).startswith(STATE))
        with patch.object(
            self.gateway, "feedback_status", wraps=self.gateway.feedback_status
        ) as read:
            for i in range(1, 33):
                self.gateway.publish(dict(self.state, right_db=-i), self.now)
                feed.tick(sock, stop, self.now + i / 32)
            self.assertEqual(read.call_count, 4)
        self.assertEqual(sock.sendto.call_count, 3 * 4 + 1)
        self.assertEqual(sock.sendto.call_args.args[1], peers[0])
        self.assertIn(pack("!ff", -9, -32), sock.sendto.call_args.args[0])
        self.assertNotIn(TOKEN, repr(feed.peers))
        feed.tick(sock, stop, self.now + 2)
        self.assertFalse(feed.peers)
        self.assertEqual(len(self.gateway._traffic), 6)

    def test_watch_stale_once_recovery_and_revocation(self):
        peer = ("127.0.0.1", 5000)
        feed = _Feedback(self.gateway, "/adam")
        sock, stop = Mock(), Event()
        feed.watch(peer, TOKEN, 60, self.now)
        self.now += 7
        feed.tick(sock, stop, self.now)
        feed.tick(sock, stop, self.now + 1)
        stale = RESULT + WATCH_NAME + pack("!i", 503)
        sock.sendto.assert_called_once_with(stale, peer)
        self.assertEqual(feed.watch(peer, TOKEN, 60, self.now), stale)
        self.gateway.publish(self.state, self.now, ready=True)
        feed.tick(sock, stop, self.now + 2)
        self.assertTrue(sock.sendto.call_args.args[0].startswith(STATE))
        self.gateway.close()
        feed.tick(sock, stop, self.now + 3)
        self.assertFalse(feed.peers)
        self.assertEqual(sock.sendto.call_count, 2)

    def test_watch_cancellation_requires_original_socket_and_current_token(self):
        owner, other = ("127.0.0.1", 5000), ("127.0.0.1", 5001)
        feed = _Feedback(self.gateway, "/adam")
        sock, stop = Mock(), Event()
        feed.watch(owner, TOKEN, 60, self.now)
        self.assertIsNone(feed.watch(owner, "0" * 48, 0, self.now))
        feed.watch(other, TOKEN, 0, self.now)
        self.gateway.publish(dict(self.state, muted=True), self.now)
        feed.tick(sock, stop, self.now + 1)
        self.assertEqual(sock.sendto.call_args.args[1], owner)
        self.gateway.token = "0" * 48
        self.gateway.publish(self.state, self.now)
        feed.tick(sock, stop, self.now + 2)
        self.assertFalse(feed.peers)
        self.assertEqual(sock.sendto.call_count, 1)
