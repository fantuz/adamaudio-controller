"""One desktop-approved Demo target. Browser threads never access Qt or a speaker."""

import base64
import hashlib
import json
import re
import secrets
import socket
import socketserver
import threading
from collections import Counter, deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from http import HTTPStatus
from time import monotonic

from .automation import COMMAND_TTL, FRESH_SECONDS, valid_command
from .models import active_model
from .phone import _metadata, _private
from .phonecert import make_context
from .remotepage import PAGE
from .stereo import MAX_LEVEL, MIN_LEVEL

INVITE_SECONDS = 120
IDLE_SECONDS = 300
SESSION_SECONDS = 3600
MAX_CLIENTS = 4
_MAX_WORKERS = 8
_TARGETS = ("Desktop pair", "Studio pair", "Studio group", "Studio room")
_FLAGS = ("muted", "dimmed", "can_up", "can_down", "can_mute", "can_dim")


def _snapshot(data):
    """Allow only public labels, simulated state and capabilities on the wire."""
    if not (
        isinstance(data, dict)
        and data.get("mode") == "demo"
        and data.get("connected") is True
        and data.get("target") in _TARGETS
        and type(data.get("pair_count")) is int
        and data["pair_count"] > 0
        and all(type(data.get(k)) is bool for k in _FLAGS)
    ):
        return None
    model = data.get("model")
    public = dict(
        mode="demo",
        connected=True,
        model="mixed" if model == "mixed" else active_model(model) or "unknown",
        target=data["target"],
        pair_count=data["pair_count"],
    )
    public.update({k: data[k] for k in _FLAGS})
    for key in ("left_db", "right_db", "limit_db"):
        level = data.get(key)
        if level is not None and not (
            type(level) in (int, float) and MIN_LEVEL <= level * 2 <= MAX_LEVEL and level % 0.5 == 0
        ):
            return None
        public[key] = level
    return public


def _matches(candidate, expected):
    return bool(
        expected
        and isinstance(candidate, str)
        and candidate.isascii()
        and secrets.compare_digest(candidate, expected)
    )


def _allow(times, limit, now):
    while times and now - times[0] >= 1:
        times.popleft()
    if len(times) >= limit:
        return False
    times.append(now)
    return True


def _sequence(value):
    return type(value) is int and 1 <= value <= 2**31 - 1


@dataclass
class _Client:
    id: int
    token: str = field(repr=False)
    created: float
    seen: float
    permission: str = "pending"
    seq: int = 0
    result: str = "idle"
    revision: int = -1
    polled: float = 0
    traffic: deque = field(default_factory=deque)


@dataclass
class _Command:
    client: _Client
    queued: float
    action: str
    value: int | bool
    dispatched: bool = False


class Remote:
    """A single command slot. The GUI verifies the simulated result before release."""

    def __init__(self, clock=monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._start = clock()
        self._closed = self._ready = False
        self._clients = {}
        self._invite = ""
        self._expires = 0
        self._last_id = self._revision = 0
        self._read_at = 0
        self._data = self._command = None
        self._events = deque(maxlen=128)
        self._counts = Counter()
        self._actions = deque()

    def _record(self, event, client_id=0):
        # Event names are fixed by code. No client strings, addresses or project labels.
        at = int((self._clock() - self._start) * 1000)
        self._events.append(dict(event=event, id=client_id, at_ms=at))
        self._counts[event] += 1

    def _complete(self, ok):
        client = self._command.client
        client.result = "confirmed" if ok else "failed"
        self._command = None
        self._revision += 1
        self._record(client.result, client.id)

    def _cancel_queued(self, client):
        cmd = self._command
        if cmd and cmd.client is client and not cmd.dispatched:
            self._complete(False)

    def _remove(self, client, event):
        self._cancel_queued(client)
        del self._clients[client.id]
        client.token = ""
        self._record(event, client.id)

    def _expire(self, now):
        if self._closed:
            return
        if self._invite and now >= self._expires:
            self._invite = ""
            self._record("invitation expired")
        for client in tuple(self._clients.values()):
            if now - client.seen >= IDLE_SECONDS or now - client.created >= SESSION_SECONDS:
                self._remove(client, "expired")
        cmd = self._command
        if cmd:
            age = now - cmd.queued
            if cmd.dispatched and not 0 <= age < FRESH_SECONDS:
                # Do not let a late completion confirm a different command.
                self._record("readback timeout", cmd.client.id)
                self._stop()
            elif not cmd.dispatched and (not 0 <= age < COMMAND_TTL or not self._fresh(now)):
                self._complete(False)

    def _fresh(self, now):
        return self._data is not None and 0 <= now - self._read_at < FRESH_SECONDS

    @property
    def closed(self):
        with self._lock:
            self._expire(self._clock())
            return self._closed

    def _stop(self):
        if self._closed:
            return
        if self._command:
            self._complete(False)
        self._closed = True
        self._clients.clear()
        self._invite = ""
        self._data = None
        self._record("stopped")

    def close(self):
        with self._lock:
            self._stop()

    @property
    def invitation_active(self):
        with self._lock:
            self._expire(self._clock())
            return bool(self._invite)

    def invite(self):
        with self._lock:
            now = self._clock()
            self._expire(now)
            if self._closed:
                raise RuntimeError("Start a new browser session.")
            if len(self._clients) >= MAX_CLIENTS:
                raise RuntimeError("Revoke one of the four browsers before inviting another.")
            self._invite = secrets.token_hex(24)
            self._expires = now + INVITE_SECONDS
            self._record("invited")
            return self._invite

    def _list(self, now):
        self._expire(now)
        return [
            dict(id=c.id, permission=c.permission, age_ms=int(1000 * (now - c.seen)))
            for c in self._clients.values()
        ]

    def clients(self):
        with self._lock:
            return self._list(self._clock())

    def permit(self, client_id, permission):
        with self._lock:
            self._expire(self._clock())
            if type(client_id) is not int or permission not in ("view", "control"):
                return False
            client = self._clients.get(client_id)
            if not client:
                return False
            if client.permission != permission:
                self._cancel_queued(client)
                client.permission = permission
                client.revision = -1
                self._record(permission, client_id)
            return True

    def revoke(self, client_id):
        with self._lock:
            self._expire(self._clock())
            if type(client_id) is not int or client_id not in self._clients:
                return False
            self._remove(self._clients[client_id], "revoked")
            return True

    def report(self):
        with self._lock:
            now = self._clock()
            return dict(
                format="adamcontroller/remote",
                schema=1,
                elapsed_ms=int((now - self._start) * 1000),
                clients=self._list(now),
                closed=self._closed,
                counts=dict(self._counts),
                events=[item.copy() for item in self._events],
            )

    def publish(self, data, ready=False, *, changed=False):
        """Mark changes to hidden members even if both summaries still say mixed."""
        with self._lock:
            now = self._clock()
            self._expire(now)
            if self._closed:
                return
            current = _snapshot(data)
            if data is not None and current is None:
                self._stop()
                return
            enabled = current is not None and ready is True
            if changed or current != self._data or enabled != self._ready or not self._fresh(now):
                self._revision += 1
                if self._command and not self._command.dispatched:
                    self._complete(False)
            self._data, self._ready, self._read_at = current, enabled, now

    def _pair(self, data, now):
        if data.keys() != {"invite"} or not _matches(data["invite"], self._invite):
            return 401, {}
        self._invite = ""
        self._last_id += 1
        c = _Client(self._last_id, secrets.token_hex(24), now, now)
        self._clients[c.id] = c
        self._record("paired", c.id)
        return 200, dict(token=c.token, id=c.id)

    def _status(self, c, data, now):
        if data:
            if data.keys() != {"cancel_through"} or not _sequence(data["cancel_through"]):
                return 400, {}
            # A lost reply can mean no arrival, queued, in flight or already applied.
            # Tombstone unseen sequences and cancel unsent actions only. Never replay.
            seq = data["cancel_through"]
            if seq >= c.seq:
                self._cancel_queued(c)
                if seq > c.seq and c.result != "pending":
                    c.seq, c.result = seq, "failed"
                    self._record("cancelled", c.id)
        visible = c.permission != "pending" and self._fresh(now)
        ready = visible and c.permission == "control" and self._ready and not self._command
        c.revision = self._revision if ready else -1
        c.polled = now
        result = self._data.copy() if visible else dict(mode="demo", connected=False)
        result.update(
            permission=c.permission,
            revision=self._revision if visible else 0,
            age_ms=int((now - self._read_at) * 1000) if visible else None,
            ready=ready,
            busy=visible and self._command is not None,
            seq=c.seq,
            result=c.result,
        )
        return 200, result

    def _queue(self, c, data, now):
        if c.permission != "control":
            return 403, {}
        if data.keys() != {"seq", "action", "value", "revision"}:
            return 400, {}
        seq, action, value = data["seq"], data["action"], data["value"]
        revision = data["revision"]
        if (
            not _sequence(seq)
            or not valid_command(action, value)
            or type(revision) is not int
            or not 0 <= revision <= 2**53 - 1
        ):
            return 400, {}
        if not self._fresh(now):
            return 503, {}
        # A newer status poll may have reached us without ever reaching the
        # browser. Check both the desktop state and the revision it displayed.
        if (
            seq <= c.seq
            or self._command
            or not self._ready
            or revision != self._revision
            or revision != c.revision
            or not 0 <= now - c.polled < FRESH_SECONDS
        ):
            return 409, {}
        capability = ("up" if value > 0 else "down") if action == "step" else action
        if not self._data["can_" + capability]:
            return 403, {}
        if not _allow(self._actions, 6, now):
            return 429, {}
        c.seq, c.result = seq, "pending"
        self._command = _Command(c, now, action, value)
        self._record(action, c.id)
        return 202, dict(seq=seq)

    def request(self, path, data, token=""):
        """Run exactly one browser operation under the same lock as GUI changes."""
        with self._lock:
            now = self._clock()
            self._expire(now)
            if self._closed:
                return 401, {}
            if not isinstance(data, dict):
                return 400, {}
            if path == "/pair":
                return self._pair(data, now)
            c = next((v for v in self._clients.values() if _matches(token, v.token)), None)
            if not c:
                return 401, {}
            if not _allow(c.traffic, 12, now):
                return 429, {}
            c.seen = now
            if path == "/leave" and not data:
                self._remove(c, "left")
                return 200, {}
            if path == "/status":
                return self._status(c, data, now)
            if path == "/command":
                return self._queue(c, data, now)
            return 404, {}

    def take(self):
        """Called by the GUI, before refreshing a snapshot after a possible pause."""
        with self._lock:
            self._expire(self._clock())
            cmd = self._command
            if cmd and not cmd.dispatched:
                cmd.dispatched = True
                self._ready = False
                return cmd.action, cmd.value
            return None

    def finish(self, ok):
        """Complete an in-flight command only after the GUI checks its readback."""
        with self._lock:
            self._expire(self._clock())
            if self._command and self._command.dispatched:
                self._complete(ok is True)


def _inline(tag):
    """Permit the embedded page's exact script and stylesheet, no external assets."""
    content = PAGE.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0].replace("\r\n", "\n")
    digest = hashlib.sha256(content.encode()).digest()
    return "'sha256-" + base64.b64encode(digest).decode("ascii") + "'"


_PROTECTION = (
    "Cache-Control: no-store\r\nConnection: close\r\n"
    "X-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\n"
    "Referrer-Policy: same-origin\r\nCross-Origin-Resource-Policy: same-origin\r\n"
    "Permissions-Policy: microphone=(), camera=(), geolocation=(), midi=()\r\n"
    "Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; "
    f"script-src {_inline('script')}; style-src {_inline('style')}\r\n\r\n"
)


class RemoteServer:
    """Same-origin browser service. Never shares a token or socket with automation."""

    def __init__(self, remote, host="127.0.0.1", port=0, cert="", key=""):
        if not isinstance(host, str) or not _private(host):
            raise ValueError("Choose a private IPv4 address on this computer.")
        if type(port) is not int or not (port == 0 or 1024 <= port <= 65535):
            raise ValueError("Use 0 for automatic selection or a port from 1024 to 65535.")
        if bool(cert) != bool(key) or (host != "127.0.0.1" and not cert):
            raise ValueError("Provide a trusted certificate and matching key for LAN access.")
        self.remote, self.host, self.port = remote, host, port
        try:
            self._context = make_context(host, cert, key)[0] if cert else None
        except OSError:
            raise ValueError("Check the certificate chain and matching key.") from None
        self._thread = None
        self.url = self._address = ""

    def start(self):
        if self._thread or self.remote.closed:
            raise RuntimeError("Create a new session to restart the browser remote.")
        listener = _Listener(self)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                listener.allow_reuse_address = True
            listener.server_bind()
            listener.server_activate()
            listener.timeout = 0.08
            self.port = listener.server_address[1]
            self._address = f"{self.host}:{self.port}"
            scheme = "https" if self._context else "http"
            self.url = f"{scheme}://{self._address}"
            self._thread = threading.Thread(
                target=self._listen, args=(listener,), name="Demo browser remote", daemon=True
            )
            self._thread.start()
        except BaseException:
            listener.server_close()
            self.url = ""
            self._thread = None
            raise
        return self

    def _listen(self, listener):
        with listener:
            try:
                while not self.remote.closed:
                    listener.handle_request()
            finally:
                self.remote.close()
                listener.interrupt()
                self.url = ""

    def close(self):
        self.remote.close()
        if self._thread:
            self._thread.join()


class _Listener(socketserver.ThreadingMixIn, socketserver.TCPServer):
    """Bound work before creating a thread. Interrupt reads and join workers at stop."""

    def __init__(self, owner):
        self.owner = owner
        self._workers = threading.BoundedSemaphore(_MAX_WORKERS)
        self._traffic = deque()
        self._lock = threading.Lock()
        self._streams = set()
        super().__init__((owner.host, owner.port), _Handler, bind_and_activate=False)

    def verify_request(self, request, client_address):
        return _private(client_address[0]) and _allow(self._traffic, 64, monotonic())

    def process_request(self, request, client_address):
        if not self._workers.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._workers.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._workers.release()

    def handle_error(self, request, client_address):
        # Don't log credentials, request contents or peer identifiers.
        pass

    @contextmanager
    def stream(self, request):
        context = self.owner._context
        request.settimeout(3)
        if context:
            request = context.wrap_socket(request, server_side=True, do_handshake_on_connect=False)
        with request:
            with self._lock:
                if self.owner.remote.closed:
                    raise ConnectionAbortedError
                self._streams.add(request)
            try:
                if context:
                    request.do_handshake()
                yield request
            finally:
                with self._lock:
                    self._streams.discard(request)

    def interrupt(self):
        with self._lock:
            for stream in self._streams:
                try:
                    stream.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


class _Handler(socketserver.BaseRequestHandler):
    """One bounded request per connection. No proxy, preflight, chunking or cookies."""

    def handle(self):
        try:
            with self.server.stream(self.request) as stream:
                try:
                    status, result = self._read(stream)
                except (ValueError, RecursionError, OverflowError):
                    status, result = 400, {}
                mime = "text/html" if result is PAGE else "application/json"
                body = PAGE.encode() if result is PAGE else json.dumps(result).encode()
                headers = (
                    f"HTTP/1.1 {status} {HTTPStatus(status).phrase}\r\n"
                    f"Content-Type: {mime}; charset=utf-8\r\nContent-Length: {len(body)}\r\n"
                    + _PROTECTION
                )
                stream.settimeout(2)
                stream.sendall(headers.encode("ascii") + body)
                if status >= 400:
                    # Windows can reset the connection when a rejected body is still
                    # arriving in another packet. Drain a short prefix without parsing.
                    end, budget = monotonic() + 0.1, 8192
                    while budget and (remaining := end - monotonic()) > 0:
                        stream.settimeout(remaining)
                        part = stream.recv(budget)
                        if not part:
                            break
                        budget -= len(part)
        except OSError:
            pass

    def _read(self, stream):
        deadline = monotonic() + 2

        def read(size):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError
            stream.settimeout(remaining)
            part = stream.recv(size)
            if not part:
                raise ValueError
            return part

        raw = bytearray()
        while b"\r\n\r\n" not in raw and len(raw) < 8192:
            raw.extend(read(2048))
        head, sep, body = raw.partition(b"\r\n\r\n")
        if not sep or len(head) > 8192:
            return 400, {}
        line, *fields = head.decode("ascii").split("\r\n")
        method, path, protocol = line.split(" ")
        if protocol != "HTTP/1.1":
            return 400, {}
        headers = {}
        for header in fields:
            name, value = header.split(":", 1)
            name = name.lower()
            if name in headers or not re.fullmatch("[a-z0-9-]+", name):
                return 400, {}
            headers[name] = value.strip()
        owner = self.server.owner
        if (
            headers.get("host") != owner._address
            or headers.get("origin", owner.url if method == "GET" else "") != owner.url
            or any(k in headers for k in ("transfer-encoding", "content-encoding", "expect"))
        ):
            return 403, {}
        size = headers.get("content-length", "0")
        if not re.fullmatch("[0-9]{1,8}", size):
            return 400, {}
        size = int(size)
        if method == "GET" and path == "/" and not size and not body:
            return 200, PAGE
        if method != "POST" or path not in ("/pair", "/command", "/status", "/leave"):
            return 404, {}
        if size > 512:
            return 413, {}
        if headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
            return 415, {}
        authorization = headers.get("authorization", "")
        if path == "/pair":
            if authorization:
                return 401, {}
        elif not authorization.startswith("Bearer "):
            return 401, {}
        while len(body) < size:
            body.extend(read(size - len(body)))
        if len(body) != size:
            return 400, {}
        return owner.remote.request(path, _metadata(body), authorization[7:])
