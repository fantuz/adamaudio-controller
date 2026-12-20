"""Deterministic Demo broker checks and local browser protocol tests. No devices."""

import base64
import hashlib
import http.client
import ipaddress
import json
import socket
import socketserver
import ssl
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from adamcontroller.remote import Remote, RemoteServer, _Listener
from adamcontroller.remotepage import PAGE

HOST = "127.0.0.1"
DEMO = dict(
    mode="demo",
    connected=True,
    model="A7V",
    left_db=-9,
    right_db=-8.5,
    muted=False,
    dimmed=False,
    target="Desktop pair",
    pair_count=1,
    limit_db=0,
    can_up=True,
    can_down=True,
    can_mute=True,
    can_dim=True,
)
UP = dict(action="step", value=1, seq=1)


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.revisions = {}
        self.r = Remote(lambda: self.now)
        self.r.publish(DEMO, True)

    def pair(self, permission="control"):
        code, client = self.r.request("/pair", {"invite": self.r.invite()})
        self.assertEqual(code, 200)
        if permission:
            self.assertTrue(self.r.permit(client["id"], permission))
        return client["token"]

    def status(self, token, **fields):
        code, response = self.r.request("/status", fields, token)
        self.assertEqual(code, 200)
        self.revisions[token] = response["revision"]
        return response

    def send(self, token, **fields):
        data = UP | {"revision": self.revisions.get(token, 0)} | fields
        return self.r.request("/command", data, token)[0]

    def test_invitation_rotation_expiry_capacity_and_no_id_reuse(self):
        old, new = self.r.invite(), self.r.invite()
        self.assertNotEqual(old, new)
        self.assertEqual(self.r.request("/pair", {"invite": old})[0], 401)
        self.assertTrue(self.r.invitation_active)
        self.now += 120
        self.assertFalse(self.r.invitation_active)
        self.assertEqual(self.r.request("/pair", {"invite": new})[0], 401)
        tokens = [self.pair() for _ in range(4)]
        self.assertEqual(len(set(tokens)), 4)
        with self.assertRaises(RuntimeError):
            self.r.invite()
        self.assertTrue(self.r.revoke(3))
        self.assertFalse(self.r.revoke(3))
        self.assertEqual(self.r.request("/status", {}, tokens[2])[0], 401)
        self.assertNotIn(self.pair(), tokens)
        self.assertEqual([c["id"] for c in self.r.clients()], [1, 2, 4, 5])
        self.assertFalse(self.r.permit(3, "view"))
        self.assertFalse(self.r.permit(True, "control"))
        self.assertFalse(self.r.permit(1, "admin"))
        self.assertFalse(self.r.revoke(True))

    def test_idle_and_absolute_expiry(self):
        idle, active = self.pair(), self.pair()
        self.now += 150
        self.assertEqual(self.r.clients()[0]["age_ms"], 150_000)
        self.status(active)
        self.now += 150
        self.assertEqual(self.r.request("/status", {}, idle)[0], 401)
        for _ in range(22):
            self.status(active)
            self.now += 150
        self.assertEqual(self.r.request("/status", {}, active)[0], 401)
        self.assertEqual(self.r.report()["counts"]["expired"], 2)

    def test_per_client_approval_downgrade_leave_and_stop(self):
        a, b = self.pair(None), self.pair("view")
        self.assertNotIn("left_db", self.status(a))
        self.assertEqual(self.status(a)["permission"], "pending")
        self.assertEqual(self.status(b)["right_db"], -8.5)
        for token in (a, b):
            self.assertFalse(self.status(token)["ready"])
            self.assertEqual(self.send(token), 403)
        self.r.permit(1, "control")
        self.assertEqual(self.send(a), 409)  # Needs its own fresh control snapshot.
        self.assertTrue(self.status(a)["ready"])
        self.assertEqual(self.send(a), 202)
        self.assertTrue(self.status(b)["busy"])
        self.r.permit(1, "view")
        self.assertIsNone(self.r.take())
        self.assertEqual(self.status(a)["result"], "failed")
        self.assertEqual(self.r.request("/leave", {}, a), (200, {}))
        self.assertEqual(self.r.request("/status", {}, a)[0], 401)
        self.assertEqual(len(self.r.clients()), 1)
        self.r.invite()
        self.r.close()
        self.r.close()
        self.assertFalse(self.r.invitation_active)
        self.assertEqual(self.r.clients(), [])
        self.assertEqual(self.r.request("/status", {}, b)[0], 401)
        with self.assertRaises(RuntimeError):
            self.r.invite()

    def test_revoke_and_close_discard_unsent_commands(self):
        for i in (1, 2):
            a = self.pair()
            self.status(a)
            self.assertEqual(self.send(a), 202)
            if i == 1:
                self.r.revoke(i)
            else:
                self.r.close()
            self.assertIsNone(self.r.take())
        self.assertEqual(self.r.report()["counts"]["failed"], 2)

    def test_snapshot_and_report_have_only_public_fields_and_are_defensive_copies(self):
        a = self.pair()
        given = DEMO | dict(model="SECRET", ip="SECRET", serial="SECRET", extra=a)
        self.r.publish(given, True)
        given["left_db"] = 5
        state = self.status(a)
        self.assertEqual(state["model"], "unknown")
        self.assertEqual(state["left_db"], -9)
        state["left_db"] = 6
        self.assertEqual(self.status(a)["left_db"], -9)
        invite = self.r.invite()
        public = json.dumps([state, self.r.clients(), self.r.report()])
        for secret in ("SECRET", a, invite):
            self.assertNotIn(secret, public)
        report = self.r.report()
        report["events"][-1]["event"] = "changed"
        report["clients"].clear()
        report["counts"].clear()
        self.assertEqual(self.r.report()["events"][-1]["event"], "invited")
        self.assertEqual(len(self.r.clients()), 1)
        self.assertEqual(self.r.report()["counts"]["paired"], 1)
        for target in ("Studio pair", "Studio group", "Studio room"):
            self.r.publish(DEMO | dict(target=target, model="mixed", left_db=None), True)
            state = self.status(a)
            self.assertEqual(
                (state["target"], state["model"], state["left_db"]), (target, "mixed", None)
            )

    def test_live_or_malformed_snapshot_ends_session(self):
        for changes in (
            dict(mode="live"),
            dict(connected=1),
            dict(target="SECRET"),
            dict(muted=0),
            dict(left_db=float("nan")),
            dict(limit_db=float("inf")),
            dict(left_db=-20.5),
            dict(right_db=6.5),
            dict(limit_db=0.25),
            dict(pair_count=True),
        ):
            with self.subTest(changes=changes):
                broker = Remote()
                broker.publish(DEMO, True)
                broker.invite()
                broker.publish(DEMO | changes, True)
                broker.publish(DEMO, True)
                self.assertTrue(broker.closed)
                self.assertFalse(broker.invitation_active)

    def test_unchanged_studio_summary_cannot_mask_member_changes(self):
        a = self.pair()
        mixed = DEMO | dict(target="Studio room", model="mixed", pair_count=2, left_db=None)
        self.r.publish(mixed, True)
        self.status(a)
        self.r.publish(mixed, True, changed=True)
        self.assertEqual(self.send(a), 409)
        self.status(a)
        self.assertEqual(self.send(a), 202)
        self.r.publish(mixed, True, changed=True)
        self.assertIsNone(self.r.take())
        state = self.status(a)
        self.assertEqual(state["result"], "failed")
        self.r.publish(mixed, True)
        self.assertEqual(self.send(a, seq=2), 202)
        self.r.publish(mixed, True)
        self.assertEqual(self.r.take(), ("step", 1))

    def test_unreceived_poll_does_not_authorize_click_from_an_old_screen(self):
        a = self.pair()
        displayed = self.status(a)
        self.r.publish(DEMO | dict(muted=True), True)
        _, lost = self.r.request("/status", {}, a)
        self.assertNotEqual(displayed["revision"], lost["revision"])
        self.assertEqual(self.send(a), 409)
        self.assertIsNone(self.r.take())
        state = self.status(a, cancel_through=1)
        self.assertTrue(state["muted"])
        self.assertEqual(state["result"], "failed")
        self.assertEqual(self.send(a, seq=2), 202)
        self.assertEqual(self.r.take(), ("step", 1))

    def test_changed_or_unavailable_state_and_action_capabilities(self):
        a = self.pair()
        self.status(a)
        self.r.publish(DEMO | dict(left_db=-8.5), True)
        self.assertEqual(self.send(a), 409)
        self.status(a)
        self.assertEqual(self.send(a), 202)
        self.r.publish(None)
        self.assertIsNone(self.r.take())
        state = self.status(a)
        self.assertFalse(state["connected"])
        self.assertNotIn("right_db", state)
        self.assertEqual(self.send(a, seq=2), 503)
        self.r.publish(DEMO, False)
        self.assertFalse(self.status(a)["ready"])
        self.assertEqual(self.send(a, seq=2), 409)
        self.now += 1
        self.r.publish(DEMO | dict(can_mute=False, can_dim=False, can_up=False), True)
        self.status(a)
        self.assertEqual(self.send(a, seq=2, action="dim", value=False), 403)
        self.assertEqual(self.send(a, seq=2, action="mute", value=True), 403)
        self.assertEqual(self.send(a, seq=2), 403)
        self.assertEqual(self.send(a, seq=2, value=-1), 202)
        self.assertEqual(self.r.take(), ("step", -1))

    def test_strict_sequence_value_and_action_schema(self):
        a = self.pair()
        for invalid in (
            dict(revision=True),
            dict(revision=1.0),
            dict(revision=-1),
            dict(revision=2**53),
            dict(seq=True),
            dict(seq=0),
            dict(seq=2**31),
            dict(seq=1.0),
            dict(seq="1"),
            dict(value=True),
            dict(value=-2),
            dict(value=1.0),
            dict(value=[]),
            dict(action="mute", value=1),
            dict(action="dim", value=0),
            dict(action="identify", value=True),
            dict(action=["step"]),
            dict(target="live"),
        ):
            self.now += 1
            self.r.publish(DEMO, True)
            self.assertTrue(self.status(a)["ready"])
            self.assertEqual(self.send(a, **invalid), 400)
            self.assertIsNone(self.r.take())
        self.assertEqual(self.r.request("/status", {"cancel_through": False}, a)[0], 400)
        self.assertEqual(self.r.request("/command", UP, "é")[0], 401)
        self.assertEqual(self.r.request("/command", UP, None)[0], 401)

    def test_staleness_checked_at_poll_queue_and_dispatch(self):
        a = self.pair()
        self.status(a)
        self.now += 7
        state = self.status(a)
        self.assertFalse(state["ready"])
        self.assertNotIn("left_db", state)
        self.assertEqual(self.send(a), 503)
        self.r.publish(DEMO, True)
        self.status(a)
        self.now += 4
        self.r.publish(DEMO, True)
        self.now += 3
        self.assertEqual(self.send(a), 409)  # Snapshot refreshed, browser poll too old.
        self.status(a)
        self.assertEqual(self.send(a), 202)
        self.now += 0.5
        self.assertIsNone(self.r.take())
        self.assertEqual(self.status(a)["result"], "failed")
        self.now += 3.25
        self.status(a)
        self.assertEqual(self.send(a, seq=2), 202)
        self.now += 0.25
        self.assertIsNone(self.r.take())  # State now seven seconds old.
        self.assertEqual(self.status(a)["result"], "failed")

    def test_lost_ack_cancel_before_arrival_queued_dispatched_and_complete(self):
        a = self.pair()
        self.assertEqual(self.status(a, cancel_through=1)["result"], "failed")
        self.assertEqual(self.send(a), 409)
        self.assertEqual(self.send(a, seq=2), 202)
        self.assertEqual(self.status(a, cancel_through=2)["result"], "failed")
        self.assertIsNone(self.r.take())
        self.assertEqual(self.send(a, action="mute", value=True, seq=3), 202)
        self.r.finish(True)  # A completion cannot confirm an undispatched command.
        self.assertEqual(self.r.take(), ("mute", True))
        self.assertEqual(self.status(a, cancel_through=3)["result"], "pending")
        self.r.publish(DEMO | dict(muted=True), True)
        self.r.finish(True)
        state = self.status(a, cancel_through=3)
        self.assertEqual((state["seq"], state["result"], state["muted"]), (3, "confirmed", True))
        self.assertEqual(self.send(a, seq=3), 409)

    def test_inflight_revocation_does_not_free_slot_or_report_success_to_peer(self):
        a, b = self.pair(), self.pair()
        self.status(a)
        self.status(b)
        self.assertEqual(self.send(a, action="dim", value=True), 202)
        self.assertEqual(self.r.take(), ("dim", True))
        self.r.revoke(1)
        self.assertEqual(self.send(b), 409)
        self.assertTrue(self.status(b)["busy"])
        self.r.publish(DEMO, True)
        self.r.finish(False)
        self.assertEqual(self.send(b), 409)  # Read the current state before trying again.
        self.assertEqual(self.status(b)["result"], "idle")
        self.assertEqual(self.send(b), 202)
        self.assertEqual(self.r.take(), ("step", 1))
        self.now += 7
        self.r.finish(True)
        self.assertTrue(self.r.closed)
        self.assertEqual(self.r.report()["counts"]["readback timeout"], 1)
        self.assertEqual(self.r.report()["counts"]["failed"], 2)

    def test_rate_limits_are_per_browser_and_global_and_recover(self):
        a, b = self.pair(), self.pair()
        for _ in range(12):
            self.status(a)
        self.assertEqual(self.r.request("/status", {}, a)[0], 429)
        self.assertTrue(self.status(b)["ready"])
        self.now += 1
        for i in range(6):
            token = (a, b)[i % 2]
            self.status(token)
            self.assertEqual(self.send(token, seq=i + 1), 202)
            self.assertIsNotNone(self.r.take())
            self.r.publish(DEMO, True)
            self.r.finish(False)
        self.assertEqual(self.status(a)["result"], "failed")
        self.assertEqual(self.send(a, seq=7), 429)
        self.now += 1
        self.status(a)
        self.assertEqual(self.send(a, seq=8), 202)

    def test_four_competing_controllers_only_one_queued(self):
        clients = [self.pair() for _ in range(4)]
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(self.status, clients))
            codes = list(pool.map(self.send, clients))
            self.assertEqual(sorted(codes), [202, 409, 409, 409])
            self.assertEqual(self.r.take(), ("step", 1))
            self.assertIsNone(self.r.take())
            self.r.publish(DEMO | dict(left_db=-8.5, right_db=-8), True)
            self.r.finish(True)
            for token, code in zip(clients, codes, strict=True):
                self.assertEqual(self.send(token, seq=2), 409)
                result = self.status(token)["result"]
                self.assertEqual(result, "confirmed" if code == 202 else "idle")

    def test_ten_thousand_commands_four_sessions_no_replay_or_drift(self):
        clients = [self.pair() for _ in range(4)]
        left, right = DEMO["left_db"], DEMO["right_db"]
        for i in range(10_000):
            self.now += 0.25
            a, seq, step = clients[i % 4], i // 4 + 1, (-1 if i % 2 else 1)
            self.assertTrue(self.status(a)["ready"])
            self.assertEqual(self.send(a, seq=seq, value=step), 202)
            self.assertEqual(self.send(a, seq=seq, value=step), 409)
            self.assertEqual(self.r.take(), ("step", step))
            self.assertIsNone(self.r.take())
            left, right = left + step * 0.5, right + step * 0.5
            self.r.publish(DEMO | dict(left_db=left, right_db=right), True)
            self.r.finish(True)
            state = self.status(a)
            self.assertEqual((state["seq"], state["result"]), (seq, "confirmed"))
            self.assertEqual((state["left_db"], state["right_db"]), (left, right))
            self.assertEqual(self.send(a, seq=seq, value=step), 409)
        self.assertEqual((left, right), (-9, -8.5))
        report = self.r.report()
        self.assertEqual(len(report["clients"]), 4)
        self.assertEqual(len(report["events"]), 128)
        self.assertEqual(report["counts"]["step"], 10_000)
        self.assertEqual(report["counts"]["confirmed"], 10_000)
        self.assertNotIn("failed", report["counts"])
        for token in clients:
            self.assertNotIn(token, json.dumps(report))


class BrowserTests(unittest.TestCase):
    def start(self, **kwargs):
        self.r = Remote()
        self.r.publish(DEMO, True)
        self.server = RemoteServer(self.r, **kwargs).start()
        self.addCleanup(self.server.close)
        self.invite = {"invite": self.r.invite()}

    def call(self, path, data=None, token="", *, headers=None, context=None):
        method = "GET" if data is None else "POST"
        fields = {}
        if method == "POST":
            fields = {"Content-Type": "application/json", "Origin": self.server.url}
            if token:
                fields["Authorization"] = f"Bearer {token}"
            if not isinstance(data, bytes):
                data = json.dumps(data)
        if context is None:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_verify_locations(cadata=self.server._context.session_issuer_der)
        conn = http.client.HTTPSConnection(HOST, self.server.port, context=context, timeout=5)
        try:
            fields.update(headers or {})
            conn.request(
                method, path, data, headers={k: v for k, v in fields.items() if v is not None}
            )
            reply = conn.getresponse()
            self.assertEqual(reply.getheader("Cache-Control"), "no-store")
            self.assertIsNone(reply.getheader("Access-Control-Allow-Origin"))
            self.assertIsNone(reply.getheader("Set-Cookie"))
            raw = reply.read()
            if method == "GET" and reply.status == 200:
                self.assertEqual(reply.getheader("X-Frame-Options"), "DENY")
                self.assertEqual(reply.getheader("Referrer-Policy"), "same-origin")
                self.assertIn("microphone=()", reply.getheader("Permissions-Policy"))
                policy = reply.getheader("Content-Security-Policy")
                for rule in ("default-src 'none'", "connect-src 'self'", "frame-ancestors 'none'"):
                    self.assertIn(rule, policy)
                self.assertNotIn("unsafe-inline", policy)
                for tag in ("style", "script"):
                    fragment = raw.split(f"<{tag}>".encode())[1].split(f"</{tag}>".encode())[0]
                    expected = base64.b64encode(hashlib.sha256(fragment).digest()).decode()
                    self.assertIn(f"{tag}-src 'sha256-{expected}'", policy)
                return reply.status, raw.decode()
            return reply.status, json.loads(raw)
        finally:
            conn.close()

    def test_loopback_pair_once_then_approved_command_and_verified_status(self):
        self.start()
        self.assertEqual(self.server.url, f"https://{HOST}:{self.server.port}")
        self.assertEqual(self.call("/"), (200, PAGE))
        self.assertNotIn(self.invite["invite"], PAGE)
        with ThreadPoolExecutor(4) as pool:
            replies = list(pool.map(lambda _: self.call("/pair", self.invite), range(4)))
        self.assertEqual(sorted(code for code, _ in replies), [200, 401, 401, 401])
        paired = next(data for code, data in replies if code == 200)
        token = paired["token"]
        self.assertRegex(token, "^[a-f0-9]{48}$")
        self.assertNotEqual(token, self.invite["invite"])
        self.assertEqual(self.call("/status", {}, self.invite["invite"])[0], 401)
        self.assertEqual(self.call("/status", {}, token)[1]["permission"], "pending")
        self.assertEqual(self.call("/command", UP, token)[0], 403)
        self.r.permit(paired["id"], "control")
        reading = self.call("/status", {}, token)[1]
        self.assertTrue(reading["ready"])
        self.assertEqual(self.call("/command", UP, token)[0], 400)
        step = UP | {"revision": reading["revision"]}
        self.assertEqual(self.call("/command", step, token), (202, {"seq": 1}))
        self.assertEqual(self.r.take(), ("step", 1))
        self.assertEqual(self.call("/status", {}, token)[1]["result"], "pending")
        self.r.publish(DEMO | dict(left_db=-8.5, right_db=-8), True)
        self.r.finish(True)
        state = self.call("/status", {}, token)[1]
        self.assertEqual((state["left_db"], state["result"]), (-8.5, "confirmed"))
        self.assertEqual(self.call("/leave", {}, token), (200, {}))
        self.assertEqual(self.call("/status", {}, token)[0], 401)

    def test_reject_foreign_origins_headers_bad_framing_and_unrelated_routes(self):
        self.start()
        self.assertEqual(self.call("/", headers={"Host": "example.invalid"})[0], 403)
        self.assertEqual(self.call("/?token=abc")[0], 404)
        self.assertEqual(self.call("/pair", self.invite, "bad")[0], 401)
        for field, value, status in (
            ("Origin", None, 403),
            ("origin", self.server.url, 400),
            ("Origin", "null", 403),
            ("Origin", "https://example.invalid", 403),
            ("Host", "localhost", 403),
            ("Transfer-Encoding", "chunked", 403),
            ("Content-Encoding", "gzip", 403),
            ("Content-Length", "-1", 400),
            ("Content-Type", "text/plain", 415),
        ):
            with self.subTest(field=field, value=value):
                reply = self.call("/pair", self.invite, headers={field: value})
                self.assertEqual(reply, (status, {}))
        for payload in (b'{"invite":"a","invite":"b"}', b"[]", b"{", b"\xff"):
            self.assertEqual(self.call("/pair", payload), (400, {}))
        self.assertEqual(self.call("/pair", b"x" * 513), (413, {}))
        self.assertTrue(self.r.invitation_active)
        payload = json.dumps(self.invite).encode().ljust(512)
        token = self.call("/pair", payload)[1]["token"]
        for path in ("/status?token=a", "/play", "/v1/command", "/permit", "/scene"):
            self.assertEqual(self.call(path, {}, token)[0], 404)
        self.assertEqual(self.call("/command", UP)[0], 401)
        self.assertIsNone(self.r.take())

    def test_connection_and_worker_reservations_release_on_failure(self):
        # Hold workers deterministically with the thread launcher stubbed. The adjacent
        # loopback tests exercise real thread startup, disconnects and shutdown.
        peer = (HOST, 12345)
        with _Listener(RemoteServer(Remote())) as listener:
            with patch("adamcontroller.remote.monotonic", return_value=1) as clock:
                self.assertFalse(listener.verify_request(None, ("198.51.100.4", 12345)))
                for _ in range(64):
                    self.assertTrue(listener.verify_request(None, peer))
                self.assertFalse(listener.verify_request(None, peer))
                clock.return_value = 2
                self.assertTrue(listener.verify_request(None, peer))
            with (
                patch.object(socketserver.ThreadingMixIn, "process_request") as launch,
                patch.object(socketserver.ThreadingMixIn, "process_request_thread"),
                patch.object(listener, "shutdown_request") as reject,
            ):
                launch.side_effect = RuntimeError("simulated thread failure")
                with self.assertRaises(RuntimeError):
                    listener.process_request(None, peer)
                launch.reset_mock(side_effect=True)
                for _ in range(9):
                    listener.process_request(None, peer)
                self.assertEqual(launch.call_count, 8)
                reject.assert_called_once()
                for _ in range(8):
                    listener.process_request_thread(None, peer)
                listener.process_request(None, peer)
                listener.process_request_thread(None, peer)
                self.assertEqual(launch.call_count, 9)

    def test_shutdown_during_partial_request_and_port_in_use(self):
        self.start()
        with self.assertRaises(OSError):
            RemoteServer(Remote(), port=self.server.port).start()
        with socket.create_connection((HOST, self.server.port), timeout=5) as slow:
            slow.sendall(b"POST /pair HTTP/1.1\r\n")
            self.assertEqual(self.call("/")[0], 200)
            self.server.close()
        self.assertTrue(self.r.closed)
        self.assertEqual(self.server.url, "")
        self.assertFalse(self.r.invitation_active)
        with self.assertRaises(RuntimeError):
            self.server.start()

    def test_loopback_and_private_lan_require_tls(self):
        for host in ("10.1.2.3", "192.168.0.5"):
            self.assertIsNotNone(RemoteServer(Remote(), host=host)._context.session_issuer_der)
        for host in ("", "0.0.0.0", "localhost", "::1", "198.51.100.1"):
            with self.assertRaises(ValueError):
                RemoteServer(Remote(), host=host)
        for port in (-1, True, 443, "8080", 65536):
            with self.assertRaises(ValueError):
                RemoteServer(Remote(), port=port)
        with self.assertRaises(ValueError):
            RemoteServer(Remote(), cert="missing-key")
        with self.assertRaises(ValueError):
            RemoteServer(Remote(), key="missing-cert")

    def test_verified_tls_loopback_and_wrong_address_rejected_before_binding(self):
        # Trust only this temporary test identity, only in the test's client context.
        private = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Loopback")])
        now = datetime.now(timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .issuer_name(name)
            .subject_name(name)
            .public_key(private.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(minutes=5))
            .add_extension(
                x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(HOST))]), False
            )
            .sign(private, hashes.SHA256())
        )
        with tempfile.TemporaryDirectory() as folder:
            pem, key = Path(folder, "cert.pem"), Path(folder, "key.pem")
            pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            key.write_bytes(
                private.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            with self.assertRaisesRegex(ValueError, "cover"):
                RemoteServer(Remote(), host="10.0.0.1", cert=pem, key=key)
            self.start(cert=pem, key=key)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_verify_locations(cafile=str(pem))
        self.assertEqual(self.server.url, f"https://{HOST}:{self.server.port}")
        self.assertEqual(self.call("/", context=context), (200, PAGE))
        self.assertEqual(self.call("/pair", self.invite, context=context)[0], 200)
