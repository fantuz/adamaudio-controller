"""Short-lived, capture-only HTTPS service. No automation or hardware dependencies."""

import hashlib
import hmac
import ipaddress
import json
import math
import re
import secrets
import socket
import socketserver
import ssl
import threading
from collections import deque
from http import HTTPStatus
from statistics import median
from time import monotonic

from .pairingpage import CHECK_PAGE
from .phonepage import PAGE

_LIFETIME = 20 * 60
_CLOCK_AGE = 120
_MAX_BYTES = 35 * 48000 * 2
_PAIRING_ROUTES = ("/pair", "/task", "/display")
_NETWORKS = tuple(
    ipaddress.IPv4Network(net)
    for net in ("127.0.0.0/8", "192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8")
)


def _private(address):
    try:
        ip = ipaddress.IPv4Address(address)
    except ValueError:
        return False
    return any(ip in net for net in _NETWORKS)


def _timestamp(value):
    if type(value) not in (int, float) or not 0 <= value < 1e14:
        raise ValueError("Invalid monotonic timestamp.")
    return value


def _timing(probes):
    """Timestamps in ms. Network time never corrects microphone samples."""
    values = []
    for t0, t1, t2, t3 in probes:
        if t0 > t3 or t1 > t2:
            raise ValueError("Invalid timestamp order.")
        rtt = (t3 - t0) - (t2 - t1)
        if not -1 <= rtt <= 10000:  # Allow coarse browser clock rounding.
            raise ValueError("Invalid round trip.")
        offset = ((t1 - t0) + (t2 - t3)) / 2
        values.append((max(0, rtt), offset))
    if not values:
        return "TCP timing unavailable · use acoustic markers only"
    best, offset = min(values)
    center = median(rtt for rtt, _ in values)
    jitter = median(abs(rtt - center) for rtt, _ in values)
    summary = f"TCP · {len(values)} probes · best RTT {best:.1f} ms · jitter (MAD) {jitter:.1f} ms"
    # Each four-timestamp exchange brackets the clock offset if both one-way
    # paths are nonnegative. Ignore long queues, then intersect the intervals
    # instead of treating the fastest trip as symmetric. Mirror in phonepage.py.
    usable = [(d, x) for d, x in values if d <= center + max(2, 3 * jitter)]
    low = max(x - d / 2 for d, x in usable)
    high = min(x + d / 2 for d, x in usable)
    if low > high + 1:
        return summary + " · Clock disagreement · offset withheld · use acoustic markers only"
    if len(usable) < 3:
        source = "Limited timing · fastest trip"
        uncertainty = max(0.5, best / 2)
    else:
        source = f"Clock overlap {len(usable)}/{len(values)}"
        offset = (low + high) / 2
        uncertainty = max(0.5, (high - low) / 2)
    return (
        f"{summary} · {source} · desktop minus browser clock {offset:+.1f} ms "
        f"(±{uncertainty:.1f} ms path estimate)"
    )


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate field.")
    return obj


def _metadata(raw):
    data = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(data, dict):
        raise ValueError("Expected metadata object.")
    return data


class PhoneServer:
    """A single authenticated browser, one bounded mailbox and rotating take IDs."""

    def __init__(self, host, port, context, *, check_only=False):
        if not isinstance(host, str) or not _private(host):
            raise ValueError("Choose a private IPv4 address on this computer.")
        if type(port) is not int or not (port == 0 or 1 <= port <= 65535):
            raise ValueError("Choose a valid TCP port.")
        if not isinstance(context, ssl.SSLContext) or context.protocol != ssl.PROTOCOL_TLS_SERVER:
            raise ValueError("A TLS server certificate is required.")
        self._context = context
        self.check_only = check_only
        self._steps = {}
        self._receipt = ""
        self._host, self._port = host, port
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._workers = threading.BoundedSemaphore(4)
        self._thread = None
        self._deadline = 0
        self._address = ""
        self._invite = self._session = ""
        self._progress = ""
        self._task = self._pending = self._last = None
        self._ticket = ""
        self._clocks = {}
        self._traffic = deque()

    def _now(self):
        """Session clock. Offline rehearsals override it only on their own instance."""
        return monotonic()

    def _issue_invitation(self):
        self._invite = secrets.token_hex(24)
        self._deadline = self._now() + _LIFETIME

    def start(self):
        if self._thread or self._stop.is_set():
            raise RuntimeError("Create a new session to restart pairing.")
        listener = _Listener((self._host, self._port), _Handler, bind_and_activate=False)
        try:
            listener.owner = self
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.server_bind()
            listener.server_activate()
            listener.timeout = 0.15
            port = listener.server_address[1]
            self._address = self._host if port == 443 else f"{self._host}:{port}"
            self._issue_invitation()
            self._thread = threading.Thread(target=self._listen, args=(listener,), daemon=True)
            self._thread.start()
        except BaseException:
            listener.server_close()
            self._clear()
            raise
        return self

    def _listen(self, listener):
        try:
            with listener:
                while not self._stop.is_set() and self._now() < self._deadline:
                    listener.handle_request()
        finally:
            self._clear()

    def _clear(self):
        with self._lock:
            self._stop.set()
            self._deadline = 0
            self._session = self._invite = self._ticket = ""
            self._receipt = ""
            self._steps.clear()
            self._progress = ""
            self._task = self._pending = self._last = None
            self._clocks.clear()

    def stop(self):
        self._clear()
        if self._thread and self._thread.is_alive():
            self._thread.join()

    @property
    def url(self):
        with self._lock:
            if self._invite and self._now() < self._deadline:
                return f"https://{self._address}/#{self._invite}"
            return ""

    def configure(self, task):
        if (
            not isinstance(task, dict)
            or task.keys() != {"mode", "side", "zone", "stage"}
            or task["mode"] not in ("Check", "Guided", "Roaming")
            or task["stage"] not in ("Before", "After")
            or task["side"] not in ("Left", "Right")
            or not isinstance(task["zone"], str)
            or not 1 <= len(task["zone"].strip()) <= 100
        ):
            raise ValueError("Choose a stage, measurement, zone and side.")
        with self._lock:
            self._task = task.copy()
            self._ticket = secrets.token_hex(16)
            self._pending = None
            self._reset_display()
            if self._session:
                self._progress = "Selection changed. Refresh the measurement on your phone."

    def _reset_display(self):
        # An earlier selection or retry must never confirm the current display.
        self._receipt = ""
        self._steps.pop("/task", None)
        self._steps.pop("/display", None)

    def status(self):
        with self._lock:
            left = math.ceil(self._deadline - self._now())
            if left <= 0:
                return "Session ended" if self._stop.is_set() else "Not started"
            state = "Paired" if self._session else "Waiting for one phone"
            if self._pending:
                state = "Take received"
            return f"{state} · {left // 60}:{left % 60:02} left"

    def progress(self):
        """A single local pairing hint. Never keep request content or client details."""
        with self._lock:
            if self._receipt and self._now() >= self._steps["/task"] + 60:
                return "Display confirmation timed out. Wake the phone and refresh the selection."
            if "/display" in self._steps and self._now() >= self._steps["/display"] + 60:
                return "Previous display receipt is over a minute old. Refresh on the phone."
            return self._progress

    def connection_steps(self):
        """Page, pairing and latest selection attempt. No credentials or content."""
        with self._lock:
            return dict(self._steps)

    def _observe(self, route, status):
        with self._lock:
            if self._stop.is_set():
                return
            if status == 200 and route in ("/", "/pair"):
                self._steps.setdefault(route, round(self._now(), 3))
            if self._session:
                # A stale tab or another QR scan must not replace a successful pairing.
                if route == "/pair" and status == 200 and "/task" not in self._steps:
                    self._progress = (
                        "Pairing accepted. If the phone did not receive it, stop and start again."
                    )
            elif route == "/pair":
                hint = {
                    401: "Scan the current code.",
                    403: "Use the original HTTPS address.",
                    415: "Reopen the recorder in your browser.",
                }.get(status, "Stop and start a new invitation.")
                self._progress = f"Pairing failed (HTTP {status}). {hint}"
            elif route == "/" and status == 200:
                self._progress = (
                    "Check page requested. Tap Pair with desktop."
                    if self.check_only
                    else "Recorder page requested. Tap Pair with desktop before enabling the mic."
                )
            elif route == "tls" and not self._progress.startswith("Pairing failed"):
                # The browser opens a fresh TLS connection for each POST, even
                # when the initial GET succeeded. Preserve a specific HTTP error.
                self._progress = "HTTPS handshake failed. Check certificate trust on the phone."

    def poll(self):
        with self._lock:
            capture, self._pending = self._pending, None
            if not capture or self._now() >= self._deadline:
                return None
        import numpy as np

        pcm = capture.pop("pcm")
        capture["samples"] = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        return capture

    def _authorized(self, route, token):
        key = self._invite if route == "/pair" else self._session
        return bool(key and hmac.compare_digest(token, "Bearer " + key))

    def _request(self, route, token, data, pcm=b""):
        if self.check_only and route not in _PAIRING_ROUTES:
            return 404, {}
        arrival = self._now() * 1000
        with self._lock:
            if self._now() >= self._deadline:
                return 410, {}
            if not self._authorized(route, token):
                return 401, {}
            if route == "/pair" and not data:
                self._session, self._invite = secrets.token_hex(24), ""
                return 200, {"session": self._session}
            if route == "/task" and not data:
                if not self._task or self._pending:
                    return 409, {}
                self._reset_display()
                # A delayed upload for the old page must not invalidate a fresh display.
                # Exact retries of already delivered takes are acknowledged separately.
                self._ticket = secrets.token_hex(16)
                self._clocks.clear()
                self._steps["/task"] = self._now()
                self._receipt = secrets.token_hex(16)
                self._progress = (
                    "Measurement requested. Waiting for the phone to display the selection."
                )
                return 200, dict(task=self._task, ticket=self._ticket, receipt=self._receipt)
            if route == "/display" and data.keys() == {"receipt"}:
                if not self._receipt or data["receipt"] != self._receipt:
                    return 409, {}
                self._receipt = ""
                now = self._now()
                if now >= self._steps["/task"] + 60:
                    self._progress = "Display request expired. Refresh on your phone."
                    return 409, {}
                self._steps["/display"] = now
                self._progress = (
                    "Phone displayed the selection. Compare both screens."
                    + (" Audio disabled." if self.check_only else "")
                )
                return 200, {"display": True}
            if route == "/clock" and data.keys() == {"start"}:
                start = _timestamp(data["start"])
                nonce = secrets.token_hex(8)
                if len(self._clocks) >= 32:
                    del self._clocks[next(iter(self._clocks))]
                sent = self._now() * 1000
                self._clocks[nonce] = (start, arrival, sent)
                return 200, {"id": nonce, "receive": arrival, "send": sent}
            if route == "/take":
                return self._receive(data, pcm)
            return 400, {}

    def _receive(self, data, pcm):
        if data.keys() != {"ticket", "rate", "processing", "sha256", "times"}:
            return 400, {}
        ticket, rate, times = data["ticket"], data["rate"], data["times"]
        if (
            not isinstance(ticket, str)
            or not re.fullmatch("[a-f0-9]{32}", ticket)
            or type(rate) is not int
            or rate not in (44100, 48000)
            or data["processing"] not in ("off", "unknown", "on")
            or not isinstance(times, list)
            or len(times) > 8
            or len(pcm) % 2
            or hashlib.sha256(pcm).hexdigest() != data["sha256"]
        ):
            return 400, {}
        # Lost acknowledgement: an exact retry must never create a duplicate take.
        if data == self._last:
            return 200, {"accepted": ticket}
        if not self._task or ticket != self._ticket or self._pending:
            return 409, {}
        lo, hi = (24, 35) if self._task["mode"] == "Roaming" else (4, 10)
        if not lo * rate * 2 <= len(pcm) <= hi * rate * 2:
            return 422, {}
        probes = {}
        for item in times:
            if not isinstance(item, list) or len(item) != 2 or not isinstance(item[0], str):
                return 400, {}
            nonce, stop = item
            probe = self._clocks.get(nonce)
            if not probe or nonce in probes or self._now() - probe[2] / 1000 > _CLOCK_AGE:
                self._reset_display()
                self._progress = "Timing expired or invalid. Refresh and record a new take."
                return 409, {}
            probes[nonce] = (*probe, _timestamp(stop))
        timing = _timing(probes.values())
        self._pending = {
            "task": self._task,
            "pcm": pcm,
            "rate": rate,
            "timing": timing,
            "processing": data["processing"],
        }
        self._last = data
        self._ticket = secrets.token_hex(16)
        self._reset_display()
        self._progress = "Take received. Refresh the next measurement after review."
        self._clocks.clear()
        return 200, {"accepted": ticket}


class _Listener(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True

    def verify_request(self, request, client_address):
        if not _private(client_address[0]):
            return False
        now, traffic = monotonic(), self.owner._traffic
        while traffic and now - traffic[0] >= 1:
            traffic.popleft()
        if len(traffic) >= 32:
            return False
        traffic.append(now)
        return self.owner._workers.acquire(blocking=False)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.owner._workers.release()

    def handle_error(self, request, client_address):
        # Never print a network identifier, authorization header or recording.
        pass


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        owner = self.server.owner
        self.route = None
        connected = False
        try:
            self.request.settimeout(4)
            with owner._context.wrap_socket(self.request, server_side=True) as stream:
                connected = True
                try:
                    status, result = self._read(stream, owner)
                except (ValueError, RecursionError, OverflowError):
                    status, result = 400, {}
                if self.route:
                    owner._observe(self.route, status)
                is_page = result is PAGE or result is CHECK_PAGE
                mime = "text/html" if is_page else "application/json"
                body = result if is_page else json.dumps(result).encode("ascii")
                mic = "()" if owner.check_only else "(self)"
                headers = (
                    f"HTTP/1.1 {status} {HTTPStatus(status).phrase}\r\n"
                    f"Content-Type: {mime}; charset=utf-8\r\nContent-Length: {len(body)}\r\n"
                    "Connection: close\r\nCache-Control: no-store\r\nReferrer-Policy: same-origin\r\n"
                    "X-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\n"
                    f"Permissions-Policy: microphone={mic}, camera=(), geolocation=()\r\n"
                    "Content-Security-Policy: default-src 'none'; script-src 'unsafe-inline' blob:; "
                    "style-src 'unsafe-inline'; connect-src 'self'; worker-src blob:; "
                    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'\r\n\r\n"
                )
                stream.settimeout(4)
                stream.sendall(headers.encode("ascii") + body)
                if status >= 400:
                    # A rejected POST may still have a separate request-body TLS
                    # record in flight. On Windows, closing with unread bytes
                    # can reset TCP before the client receives our error status.
                    # Drain a bounded prefix only. Never parse a second request.
                    deadline = monotonic() + 0.1
                    remaining = 16384
                    while remaining and (timeout := deadline - monotonic()) > 0:
                        stream.settimeout(timeout)
                        chunk = stream.recv(remaining)
                        if not chunk:
                            break
                        remaining -= len(chunk)
        except ssl.SSLError:
            if not connected:
                owner._observe("tls", 0)
        except OSError:
            pass

    def _read(self, stream, owner):
        deadline = monotonic() + 4

        def read(size):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError
            stream.settimeout(remaining)
            chunk = stream.recv(size)
            if not chunk:
                raise ValueError
            return chunk

        buf = bytearray()
        while b"\r\n\r\n" not in buf and len(buf) < 8192:
            buf.extend(read(2048))
        head, sep, body = buf.partition(b"\r\n\r\n")
        if not sep or len(head) > 8192:
            raise ValueError
        first, *lines = head.decode("ascii").split("\r\n")
        method, path, protocol = first.split(" ")
        if (method, path) in (("GET", "/"), ("POST", "/pair"), ("POST", "/task")):
            self.route = path
        if protocol != "HTTP/1.1":
            return 400, {}
        fields = {}
        for line in lines:
            key, value = line.split(":", 1)
            key = key.lower()
            if key in fields or not re.fullmatch("[a-z0-9-]+", key):
                return 400, {}
            fields[key] = value.strip()
        if (
            fields.get("host") != owner._address
            or fields.get("origin", "https://" + owner._address) != "https://" + owner._address
            or any(name in fields for name in ("expect", "transfer-encoding", "content-encoding"))
        ):
            return 403, {}
        size = fields.get("content-length", "0")
        if not re.fullmatch("[0-9]{1,8}", size):
            return 400, {}
        size = int(size)
        if method == "GET" and path == "/" and not size and not body:
            return 200, CHECK_PAGE if owner.check_only else PAGE
        if owner.check_only and path not in _PAIRING_ROUTES:
            return 404, {}
        if method != "POST" or path not in (*_PAIRING_ROUTES, "/clock", "/take"):
            return 404, {}
        token = fields.get("authorization", "")
        with owner._lock:
            if not owner._authorized(path, token):
                return 401, {}
        upload = path == "/take"
        if size > (_MAX_BYTES if upload else 256):
            return 413, {}
        kind = fields.get("content-type", "").lower()
        if upload and kind != "application/octet-stream":
            return 415, {}
        if not upload and not re.fullmatch(
            r'application/json(?:[ \t]*;[ \t]*charset[ \t]*=[ \t]*(?:utf-8|"utf-8"))?', kind
        ):
            return 415, {}
        deadline = monotonic() + (18 if upload else 3)
        while len(body) < size:
            body.extend(read(min(65536, size - len(body))))
        if len(body) != size:
            return 400, {}
        if upload:
            data = _metadata(fields.get("x-capture", ""))
            return owner._request(path, token, data, bytes(body))
        return owner._request(path, token, _metadata(body.decode("utf-8")))
