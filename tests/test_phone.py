"""Exercise the mobile listener over loopback TLS. No public addresses or audio devices."""

import hashlib
import http.client
import json
import ssl
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import urlsplit

import numpy as np

from adamcontroller.phone import PhoneServer, _timing
from adamcontroller.phonecert import make_context
from adamcontroller.phonepage import PAGE

HOST = "127.0.0.1"
TASK = dict(mode="Guided", side="Left", stage="Before", zone="Seat")


class PhonePairing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context, cls.pin = make_context(HOST)
        # A generated guest certificate. Pin each connection before sending any secrets.
        cls.client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        cls.client.check_hostname = False
        cls.client.verify_mode = ssl.CERT_NONE

    def setUp(self):
        self.service = PhoneServer(HOST, 0, self.context)
        self.addCleanup(self.service.stop)
        self.service.configure(TASK)
        self.service.start()
        self.address = urlsplit(self.service.url)
        self.invite = self.address.fragment
        self.token = self.invite

    def call(self, route, payload=None, *, meta=None, token=None, headers=None):
        fields = {"Origin": "https://" + self.address.netloc}
        method, body = "GET", None
        if payload is not None:
            method = "POST"
            fields["Authorization"] = "Bearer " + (self.token if token is None else token)
            if meta is not None:
                fields["Content-Type"] = "application/octet-stream"
                fields["X-Capture"] = json.dumps(meta)
                body = payload
            else:
                fields["Content-Type"] = "application/json"
                body = json.dumps(payload) if not isinstance(payload, bytes) else payload
        conn = http.client.HTTPSConnection(HOST, self.address.port, context=self.client, timeout=5)
        try:
            conn.connect()
            digest = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
            self.assertEqual(self.pin.lower().replace(":", ""), digest)
            conn.request(method, route, body, headers=fields | (headers or {}))
            response = conn.getresponse()
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            raw = response.read()
            return response.status, (
                raw if method == "GET" and response.status == 200 else json.loads(raw)
            )
        finally:
            conn.close()

    def pair(self):
        status, data = self.call("/pair", {})
        self.assertEqual(status, 200)
        self.token = data["session"]
        self.assertNotEqual(self.token, self.invite)
        self.assertEqual(self.service.url, "")
        self.assertIn("Paired", self.service.status())

    def audio(self, rate=48000, duration=5):
        status, data = self.call("/task", {})
        self.assertEqual(status, 200)
        pcm = (
            np.resize(np.array([-32768, 0, 1, 32767], dtype="<i2"), rate * duration)
            .astype("<i2")
            .tobytes()
        )
        meta = dict(
            ticket=data["ticket"],
            rate=rate,
            processing="off",
            times=[],
            sha256=hashlib.sha256(pcm).hexdigest(),
        )
        return pcm, meta

    def test_one_use_pairing_and_capture_only_routes(self):
        self.assertEqual(self.address.scheme, "https")
        status, page = self.call("/")
        self.assertEqual((status, len(page)), (200, len(PAGE)))
        self.assertNotIn(self.invite.encode(), page)
        self.assertNotIn(self.invite, self.service.status())
        self.assertEqual(self.call("/task", {})[0], 401)
        self.assertEqual(self.call("/pair", {}, token="wrong")[0], 401)
        self.pair()
        self.assertEqual(self.call("/pair", {}, token=self.invite)[0], 401)
        self.assertEqual(self.call("/task", {}, token=self.invite)[0], 401)
        self.assertEqual(self.call("/task", {})[1]["task"], TASK)
        self.assertEqual(self.call("/v1/command", {"action": "step", "value": 1})[0], 404)
        self.assertEqual(self.call("/play", {})[0], 404)
        self.assertEqual(self.call("/task", {"stage": "After"})[0], 400)
        self.assertIsNone(self.service.poll())

    def test_page_pair_and_task_have_independent_private_progress(self):
        self.assertEqual(self.call("/")[0], 200)
        self.assertIn("Pair with desktop", self.service.progress())
        self.assertEqual(self.call("/favicon.ico")[0], 404)
        self.assertIn("Pair with desktop", self.service.progress())
        self.service._observe("tls", 0)
        self.assertIn("HTTPS handshake failed", self.service.progress())
        self.assertEqual(self.call("/pair", {}, token="wrong")[0], 401)
        self.service._observe("tls", 0)
        self.assertIn("HTTP 401", self.service.progress())
        self.assertNotIn(self.invite, self.service.progress())
        self.pair()
        self.assertIn("accepted", self.service.progress())
        self.assertEqual(self.call("/task", {})[0], 200)
        self.assertIn("Measurement requested", self.service.progress())
        self.assertEqual(self.call("/pair", {}, token=self.invite)[0], 401)
        self.service._observe("tls", 0)
        self.assertIn("Measurement requested", self.service.progress())
        for private in (self.token, self.invite, self.address.netloc, TASK["zone"]):
            self.assertNotIn(private, self.service.progress())
        self.service.stop()
        self.assertEqual(self.service.progress(), "")

    def test_json_utf8_compatibility_without_loosening_other_checks(self):
        for suffix in (";charset=latin1", ";charset=utf-8;extra=1", ";charset=utf-16"):
            self.assertEqual(
                self.call("/pair", {}, headers={"Content-Type": "application/json" + suffix})[0],
                415,
            )
        self.assertIn("HTTP 415", self.service.progress())
        fields = {"Content-Type": 'application/json; charset="UTF-8"'}
        self.assertEqual(self.call("/pair", {}, headers=fields | {"Origin": "null"})[0], 403)
        self.assertEqual(self.call("/pair", "{}".encode("utf-16"), headers=fields)[0], 400)
        code, result = self.call("/pair", {}, headers=fields)
        self.assertEqual(code, 200)
        self.token = result["session"]
        self.assertEqual(
            self.call("/task", {}, headers={"Content-Type": "application/json;charset=utf-8"})[0],
            200,
        )
        self.assertEqual(self.call("/take", b"abc", meta={}, headers=fields)[0], 415)

    def test_display_receipt_tracks_only_latest_task_and_never_uploads(self):
        self.call("/")
        self.pair()
        _, first = self.call("/task", {})
        _, second = self.call("/task", {})
        self.assertNotEqual(first["receipt"], second["receipt"])
        self.assertNotIn("/display", self.service.connection_steps())
        data = {"receipt": second["receipt"]}
        self.assertEqual(self.call("/display", data, token=self.invite)[0], 401)
        self.assertEqual(self.call("/display", {"receipt": first["receipt"]})[0], 409)
        self.assertEqual(self.call("/display", {"receipt": second["ticket"]})[0], 409)
        self.assertEqual(self.call("/display", data), (200, {"display": True}))
        steps = self.service.connection_steps()
        self.assertGreaterEqual(steps["/display"], steps["/task"])
        self.assertNotIn(second["receipt"], repr(steps) + self.service.progress())
        self.assertEqual(self.call("/display", data)[0], 409)
        self.service.configure(TASK | {"stage": "After"})
        self.assertEqual(set(self.service.connection_steps()), {"/", "/pair"})
        clock = "adamcontroller.phone.monotonic"
        at = 4.002
        with patch(clock, return_value=at):
            _, receipt = self.call("/task", {})
            self.assertEqual(self.call("/display", {"receipt": receipt["receipt"]})[0], 200)
        with patch(clock, return_value=at + 59.999):
            self.assertIn("Phone displayed", self.service.progress())
        with patch(clock, return_value=at + 60):
            self.assertIn("Refresh", self.service.progress())
        with patch(clock, return_value=at):
            _, late = self.call("/task", {})
        with patch(clock, return_value=at + 60):
            status, _ = self.service._request(
                "/display", "Bearer " + self.token, {"receipt": late["receipt"]}
            )
        self.assertEqual(status, 409)
        self.assertIn("expired", self.service.progress())
        self.assertNotIn("/display", self.service.connection_steps())
        _, selection = self.call("/task", {})
        self.service.configure(TASK)
        self.assertEqual(self.call("/display", {"receipt": selection["receipt"]})[0], 409)
        self.assertIsNone(self.service.poll())
        self.service.stop()
        self.assertFalse(self.service.connection_steps())

    def test_host_origin_framing_and_json(self):
        self.assertEqual(self.call("/", headers={"Host": "other.invalid"})[0], 403)
        self.assertEqual(self.call("/pair", {}, headers={"Origin": "null"})[0], 403)
        self.assertEqual(self.call("/pair", {}, headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.call("/pair", b'{"x":1,"x":2}')[0], 400)
        self.assertEqual(self.call("/pair", b"[]")[0], 400)
        self.assertEqual(self.call("/pair", b"x" * 257)[0], 413)
        self.assertEqual(self.call("/pair?guest=1", {})[0], 404)
        self.pair()
        self.assertEqual(self.call("/clock", {"start": float("nan")})[0], 400)
        self.assertEqual(self.call("/clock", {"start": True})[0], 400)
        self.assertEqual(self.call("/take", b"test", meta={})[0], 400)

    def test_tcp_probes_and_exact_once_retry(self):
        self.pair()
        pcm, meta = self.audio()
        for i, elapsed in enumerate((44, 35, 17, 19, 20)):
            start = 1000 * i
            status, probe = self.call("/clock", {"start": start})
            self.assertEqual(status, 200)
            self.assertLessEqual(probe["receive"], probe["send"])
            meta["times"].append([probe["id"], start + elapsed + probe["send"] - probe["receive"]])
        with ThreadPoolExecutor(max_workers=2) as pool:
            ack = list(pool.map(lambda _: self.call("/take", pcm, meta=meta), range(2)))
        self.assertEqual(ack, [(200, {"accepted": meta["ticket"]})] * 2)
        self.assertEqual(self.call("/task", {})[0], 409)
        take = self.service.poll()
        self.assertEqual(take["task"], TASK)
        self.assertEqual((take["processing"], take["rate"]), ("off", 48000))
        self.assertIn("best RTT 17.0 ms", take["timing"])
        self.assertIn("jitter (MAD) 3.0 ms", take["timing"])
        self.assertEqual(set(take), {"task", "processing", "rate", "timing", "samples"})
        np.testing.assert_array_equal(take["samples"], np.frombuffer(pcm, "<i2") / 32768.0)
        self.assertEqual(self.call("/take", pcm, meta=meta), ack[0])
        self.assertIsNone(self.service.poll())
        self.assertNotEqual(self.call("/task", {})[1]["ticket"], meta["ticket"])
        self.assertEqual(self.call("/take", pcm, meta=meta | {"rate": 44100})[0], 409)

    def test_expired_clock_or_target_is_never_silently_substituted(self):
        self.pair()
        pcm, meta = self.audio()
        self.assertEqual(self.call("/take", pcm, meta=meta | {"times": [["stale", 1234]]})[0], 409)
        _, probe = self.call("/clock", {"start": 20})
        self.assertEqual(self.call("/take", pcm, meta=meta | {"times": [[probe["id"], 1]]})[0], 400)
        self.service.configure(TASK | {"side": "Right"})
        self.assertEqual(self.call("/take", pcm, meta=meta)[0], 409)
        self.assertIsNone(self.service.poll())
        pcm, meta = self.audio(rate=44100)
        self.assertEqual(self.call("/take", pcm, meta=meta | {"processing": "unknown"})[0], 200)
        take = self.service.poll()
        self.assertEqual(take["task"]["side"], "Right")
        self.assertEqual((take["rate"], take["processing"]), (44100, "unknown"))
        self.assertIn("unavailable", take["timing"])

    def test_damage_duration_and_drop_on_reconfigure(self):
        self.pair()
        self.service.configure(TASK | {"mode": "Roaming"})
        pcm, meta = self.audio()
        self.assertEqual(self.call("/take", pcm, meta=meta)[0], 422)
        for change in (
            {"rate": 96000},
            {"processing": "raw"},
            {"sha256": "incorrect"},
            {"side": "Right"},
        ):
            self.assertEqual(self.call("/take", pcm, meta=meta | change)[0], 400)
        self.assertEqual(self.call("/take", pcm[:-4], meta=meta)[0], 400)
        self.assertIsNone(self.service.poll())
        pcm, meta = self.audio(duration=34)
        self.assertEqual(self.call("/take", pcm, meta=meta | {"processing": "on"})[0], 200)
        self.service.configure(TASK)
        self.assertIsNone(self.service.poll())

    def test_expiry_shutdown_and_direct_address_restrictions(self):
        for ip in ("0.0.0.0", "::", "239.0.0.1", "198.51.100.1", "localhost"):
            with self.assertRaises(ValueError):
                PhoneServer(ip, 0, self.context)
        with self.assertRaises(ValueError):
            PhoneServer(HOST, 0, None)
        for task in (TASK | {"mode": "play"}, TASK | {"zone": "\n"}, TASK | {"token": 1}):
            with self.assertRaises(ValueError):
                self.service.configure(task)
        self.pair()
        pcm, meta = self.audio()
        self.assertEqual(self.call("/take", pcm, meta=meta)[0], 200)
        self.service._deadline = 0
        self.assertIsNone(self.service.poll())
        self.assertEqual(self.service._request("/task", "Bearer " + self.token, {})[0], 410)
        self.service.stop()
        self.service.stop()
        self.assertIsNone(self.service.poll())
        self.assertNotIn(self.token, self.service.status())
        with self.assertRaises(RuntimeError):
            self.service.start()

    def test_four_timestamps_remove_server_processing_time(self):
        summary = _timing([(20, 72, 76, 28), (100, 164, 165, 132)])
        self.assertIn("RTT 4.0 ms", summary)
        self.assertIn("+50.0 ms", summary)
        with self.assertRaises(ValueError):
            _timing([(100, 164, 165, 55)])
