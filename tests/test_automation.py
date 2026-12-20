"""Authenticated local API, timing and data minimization. Use only loopback for I/O."""

import errno
import http.client
import json
import os
import socket
import ssl
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from adamcontroller.automation import Gateway, HttpServer, _Handler, access_token, snapshot
from adamcontroller.listenerror import listen_error
from adamcontroller.stereo import Channel

LEFT = Channel("A7V", "private serial", -18, False, False, "XLR", "Ext")
RIGHT = replace(LEFT, serial="secret", level=-17)
SIDES = ("Left", "Right")
DEMO = snapshot((LEFT, RIGHT), False, False, SIDES)
LIVE = dict(DEMO, mode="live")


def verified_context(server):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=server.context.session_issuer_der)
    return context


def open_secure(server):
    return verified_context(server).wrap_socket(
        socket.create_connection(("127.0.0.1", server.port), timeout=2), server_hostname="127.0.0.1"
    )


def http_call(server, token, payload=None, *, path=None, headers=None):
    h = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    if headers:
        h.update(headers)
    method, route = ("GET", "/v1/status") if payload is None else ("POST", "/v1/command")
    con = http.client.HTTPSConnection("127.0.0.1", server.port, context=verified_context(server), timeout=3)
    try:
        con.request(method, path or route, payload, h)
        reply = con.getresponse()
        assert reply.getheader("Cache-Control") == "no-store"
        assert reply.getheader("Access-Control-Allow-Origin") is None
        return reply.status, json.loads(reply.read())
    finally:
        con.close()


class ListenErrorTests(unittest.TestCase):
    def test_service_port_cause_recovery_and_redaction(self):
        for code, reason in (
            (errno.EADDRINUSE, "is in use"),
            (10048, "is in use"),
            (errno.EACCES, "in use or blocked"),
            (10013, "in use or blocked"),
            (errno.EADDRNOTAVAIL, "address on this computer"),
            (10049, "address on this computer"),
            (errno.ENOBUFS, "could not open"),
        ):
            with self.subTest(code=code):
                message = listen_error("HTTP", 8765, OSError(code, "SECRET", "SECRET.pem"))
                self.assertTrue(message.startswith("Not started."))
                self.assertIn("HTTP port 8765", message)
                self.assertIn(reason, message)
                self.assertIn("Choose", message)
                self.assertNotIn("SECRET", message)
        error = OSError(errno.EINVAL, "SECRET")
        error.winerror = 10048
        message = listen_error("Phone HTTPS", 0, error)
        self.assertIn("Phone HTTPS automatic port is in use", message)
        self.assertNotIn("port 0", message)


class Readback(unittest.TestCase):
    def test_fields_and_units(self):
        self.assertEqual(
            DEMO,
            dict(
                mode="demo",
                model="A7V",
                connected=True,
                muted=False,
                dimmed=False,
                left_db=-9,
                right_db=-8.5,
            ),
        )
        self.assertNotIn("private", json.dumps(DEMO))

    def test_single_right_does_not_become_left(self):
        d = snapshot((RIGHT,), True, True, ("Right",))
        self.assertIsNone(d["left_db"])
        self.assertEqual(d["right_db"], -8.5)
        self.assertEqual(d["mode"], "live")
        self.assertTrue(d["dimmed"])

    def test_missing_or_inactive_trim_is_null(self):
        for ch in (
            replace(LEFT, level=None),
            replace(LEFT, voicing="Pure"),
            replace(LEFT, voicing="UNR"),
        ):
            self.assertIsNone(snapshot((ch,), True, False, SIDES)["left_db"])
        self.assertIsNone(snapshot((LEFT,), True, False, ("Monitor",))["left_db"])

    def test_mixed_and_unknown_models(self):
        ch = replace(RIGHT, model="Unknown model / secret", mute=True)
        self.assertEqual(snapshot((ch,), True, False, SIDES)["model"], "unknown")
        d = snapshot((LEFT, ch), True, False, SIDES)
        self.assertEqual(d["model"], "mixed")
        self.assertFalse(d["muted"])

    def test_generated_secret(self):
        with patch.dict(os.environ):
            os.environ.pop("ADAM_CONTROLLER_TOKEN", None)
            token = access_token()
            self.assertRegex(token, r"^[a-f0-9]{48}$")
            self.assertNotEqual(access_token(), token)

    def test_explicit_secret(self):
        key = "ADAM_CONTROLLER_TOKEN"
        with patch.dict(os.environ, {key: "f" * 48}):
            self.assertEqual(access_token(), "f" * 48)
            for bad in ("", "a" * 49, "g" * 48, "1" * 47, "a" * 48 + "\n"):
                os.environ[key] = bad
                with self.assertRaises(ValueError):
                    access_token()


class Policy(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.g = Gateway(True, clock=lambda: self.now)
        self.g.publish(DEMO, self.now, True)

    def call(self, action="status", value=None):
        return self.g.request(self.g.token, action, value)[0]

    def test_read_only_is_default(self):
        g = Gateway(clock=lambda: 0)
        g.publish(DEMO, 0, True)
        self.assertFalse(g.request(g.token, "status")[1]["controls"])
        self.assertEqual(g.request(g.token, "step", 1)[0], 403)

    def test_live_read_only_even_if_enabled(self):
        self.g.publish(LIVE, self.now, True)
        self.assertEqual(self.call(), 200)
        for a, v in (("mute", False), ("dim", True), ("step", 1)):
            self.assertEqual(self.call(a, v), 403)
        self.assertIsNone(self.g.take())

    def test_authentication(self):
        for bad in ("", "secret", "¡", None, 123):
            self.assertEqual(self.g.request(bad, "status")[0], 401)
        self.assertIsNone(self.g.take())

    def test_missing_stale_and_future_data(self):
        self.g.publish(None, self.now)
        self.assertEqual(self.call(), 503)
        for delta in (7, 8, -1):
            self.g.publish(DEMO, self.now - delta, True)
            self.assertEqual(self.call(), 503)
            self.assertEqual(self.call("step", 1), 503)

    def test_status_age_and_immutability(self):
        self.now += 0.25
        code, data = self.g.request(self.g.token, "status")
        self.assertEqual((code, data["age_ms"]), (200, 250))
        data.clear()
        self.assertEqual(self.call(), 200)

    def test_accepted_does_not_apply_more_than_once(self):
        self.assertEqual(self.call("step", -1), 202)
        self.assertFalse(self.g.request(self.g.token, "status")[1]["controls"])
        self.assertEqual(self.call("mute", True), 409)
        self.assertEqual(self.g.take(), ("step", -1))
        self.assertIsNone(self.g.take())
        self.assertEqual(self.call("step", 1), 409)

    def test_no_replay_after_pause(self):
        self.assertEqual(self.call("step", 1), 202)
        self.now += 0.5
        self.assertIsNone(self.g.take())
        self.assertIsNone(self.g.take())

    def test_stop_revokes_authorization_and_drops_queue(self):
        self.assertEqual(self.call("dim", True), 202)
        self.g.close()
        self.g.publish(DEMO, self.now, True)
        self.assertIsNone(self.g.take())
        self.assertEqual(self.call(), 503)

    def test_disconnected_or_busy_cancels_pending(self):
        for data, ready in ((None, True), (LIVE, True), (DEMO, False)):
            self.g.publish(DEMO, self.now, True)
            self.assertEqual(self.call("mute", True), 202)
            self.g.publish(data, self.now, ready)
            self.assertIsNone(self.g.take())

    def test_unrecognized_commands_and_types(self):
        for a, v in (
            ("step", True),
            ("step", 0),
            ("step", 2),
            ("step", 1.0),
            ("dim", 1),
            ("mute", 0),
            ("sleep", True),
            ("set_level", 12),
            ("enable", True),
        ):
            self.assertEqual(self.call(a, v), 400)
        self.assertIsNone(self.g.take())

    def test_rate_limits_recover(self):
        for _ in range(6):
            self.assertEqual(self.call("step", 1), 202)
            self.g.take()
            self.g.publish(DEMO, self.now, True)
        self.assertEqual(self.call("step", 1), 429)
        for _ in range(33):
            self.assertEqual(self.call(), 200)
        self.assertEqual(self.call(), 429)
        self.now += 1
        self.assertEqual(self.call("mute", False), 202)


class LocalHTTP(unittest.TestCase):
    def setUp(self):
        self.gateway = Gateway(True, clock=lambda: 42)
        self.gateway.publish(DEMO, 42, True)
        self.server = HttpServer(self.gateway).start()
        self.addCleanup(self.server.close)
        self.token = self.gateway.token

    def call(self, *args, **kwargs):
        return http_call(self.server, self.token, *args, **kwargs)

    def test_real_status(self):
        self.assertEqual(self.server._server.server_address[0], "127.0.0.1")
        self.assertEqual(self.call(), (200, dict(DEMO, controls=True, age_ms=0)))

    def test_real_command(self):
        self.assertEqual(self.call(b'{"action":"mute","value":false}'), (202, {"accepted": True}))
        self.assertEqual(self.gateway.take(), ("mute", False))

    def test_bad_bearer(self):
        for value in ("", "Bearer invalid", "Bearer", "Basic " + self.token):
            self.assertEqual(self.call(headers={"Authorization": value})[0], 401)
        self.assertEqual(self.call(path="/v1/status?token=" + self.token)[0], 404)

    def test_browser_and_rebinding(self):
        for h in (
            {"Host": "example.org"},
            {"Origin": "null"},
            {"Origin": "http://localhost"},
            {"Transfer-Encoding": "identity"},
            {"Expect": "100-continue"},
        ):
            self.assertEqual(self.call(headers=h)[0], 403)

    def test_wrong_type(self):
        self.assertEqual(self.call(b"{}", headers={"Content-Type": "text/plain"})[0], 415)

    def test_rejected_body_after_headers_has_bounded_drain(self):
        # Model a separate client send for the body, still pending at rejection.
        for size, kind, expected in ((513, "application/json", 400), (2, "text/plain", 415)):
            request = Mock()
            header = (
                f"POST /v1/command HTTP/1.1\r\nHost: 127.0.0.1:{self.server.port}\r\n"
                f"Authorization: Bearer {self.token}\r\nContent-Type: {kind}\r\n"
                f"Content-Length: {size}\r\n\r\n"
            ).encode()
            request.recv.side_effect = [header, b"x" * size, b"y" * (4096 - size)]
            # Hold the clock still at a value where adding 50 ms to an
            # absolute deadline would round the interval slightly upwards.
            with patch("adamcontroller.automation.monotonic", return_value=250.0):
                _Handler(request, ("127.0.0.1", 0), self.server._server)
            self.assertIn(f"HTTP/1.1 {expected}".encode(), request.sendall.call_args.args[0])
            request.shutdown.assert_called_once_with(socket.SHUT_WR)
            self.assertEqual(request.recv.call_args_list[-1].args, (4096 - size,))
            self.assertLessEqual(request.settimeout.call_args.args[0], 0.05)
            self.assertIsNone(self.gateway.take())

    def test_error_reply_survives_peer_that_does_not_close(self):
        with open_secure(self.server) as peer:
            peer.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\nHOST: localhost\r\n\r\n")
            self.assertIn(b"400", peer.recv(64))
            self.assertEqual(self.call()[0], 200)
            self.assertIsNone(self.gateway.take())

    def test_malformed_json_or_extra_fields(self):
        for payload in (
            b"{",
            b"\xff",
            b"[]",
            b"null",
            b'{"action":"mute","value":false,"id":1}',
            b'{"action":"step","value":1,"value":-1}',
            b'{"action":"status","value":null}',
            b'{"action":"step","value":true}',
            b'{"action":"step","value":1.0}',
            b" " * 513,
        ):
            self.assertEqual(self.call(payload)[0], 400)
        self.assertIsNone(self.gateway.take())

    def test_duplicate_header(self):
        with open_secure(self.server) as s:
            s.sendall(b"GET /v1/status HTTP/1.1\r\nHost: localhost\r\nHOST: localhost\r\n\r\n")
            self.assertIn(b"400", s.recv(64))

    def test_unavailable_and_locked(self):
        self.gateway.publish(None, 42)
        self.assertEqual(self.call()[0], 503)
        self.gateway.publish(LIVE, 42)
        self.assertEqual(self.call(b'{"action":"step","value":1}')[0], 403)

    def test_busy_listener_and_close(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            with socket.socket() as second:
                second.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                with self.assertRaises(OSError):
                    second.bind(("127.0.0.1", self.server.port))
        with self.assertRaises(OSError):
            HttpServer(self.gateway, self.server.port).start()
        self.server.close()
        self.server.close()
        self.assertFalse(self.server._thread.is_alive())
