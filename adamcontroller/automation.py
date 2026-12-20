"""Small, authenticated automation surface. Transport threads never touch Qt or speakers."""

import hmac
import json
import os
import re
import secrets
import socket
import socketserver
import threading
from collections import deque
from http import HTTPStatus
from time import monotonic

from .models import active_model
from .phonecert import make_context

HOST = "127.0.0.1"
FRESH_SECONDS = 7
COMMAND_TTL = 0.5


def http_base(target=""):
    """Leave single-pair URLs intact. Studio clients must name an exact opaque ID."""
    if not isinstance(target, str) or (target and not re.fullmatch("[a-f0-9]{32}", target)):
        raise ValueError("Select a valid Studio target.")
    return f"/v1/studio/{target}" if target else "/v1"


def access_token():
    token = os.getenv("ADAM_CONTROLLER_TOKEN")
    if token is None:
        return secrets.token_hex(24)
    if not re.fullmatch("[0-9a-f]{48}", token):
        raise ValueError("ADAM_CONTROLLER_TOKEN must contain 48 lowercase hexadecimal digits.")
    return token


def snapshot(pair, live, dimmed, sides):
    """Allowlist fields. Do not label an unassigned single speaker as Left."""
    models = {active_model(c.model) or "unknown" for c in pair}
    data = dict(
        mode="live" if live else "demo",
        model=models.pop() if len(models) == 1 else "mixed",
        connected=True,
        muted=all(c.mute for c in pair),
        dimmed=dimmed,
        left_db=None,
        right_db=None,
    )
    for side, channel in zip(sides, pair):
        if side in ("Left", "Right") and channel.voicing == "Ext" and channel.level is not None:
            data[side.lower() + "_db"] = channel.level / 2
    return data


def studio_snapshot(target, pairs):
    """Per-side levels are defined only when all selected pairs agree."""
    models = {p.model for p in pairs}
    left = {p.left for p in pairs}
    right = {p.right for p in pairs}
    return dict(
        target_id=target,
        pair_count=len(pairs),
        mode="demo",
        connected=True,
        model=models.pop() if len(models) == 1 else "mixed",
        muted=all(p.muted for p in pairs),
        dimmed=all(p.dimmed for p in pairs),
        left_db=left.pop() / 2 if len(left) == 1 else None,
        right_db=right.pop() / 2 if len(right) == 1 else None,
    )


def valid_command(action, value):
    if action == "step":
        return type(value) is int and value in (-1, 1)
    return action in ("mute", "dim") and type(value) is bool


class Gateway:
    """One expiring command slot shared by HTTP and OSC. One gateway per connection."""

    def __init__(self, controls=False, *, clock=monotonic, target="", members=(), ephemeral=False):
        self.http_base = http_base(target)
        self.osc_base = f"/adam/{target}" if target else "/adam"
        # An offline rehearsal never needs the user's service credential.
        self.ephemeral = ephemeral
        self.token = secrets.token_hex(24) if ephemeral else access_token()
        if target:
            # Pin even a preconfigured secret to the target and the selected pairs.
            key = bytes.fromhex(self.token)
            scope = json.dumps([self.http_base, members], separators=(",", ":")).encode("ascii")
            self.token = hmac.digest(key, scope, "sha256")[:24].hex()
        self.controls = controls
        self._clock = clock
        self._lock = threading.Lock()
        self._data = self._queued = None
        self._ready = self._closed = False
        self._read_at = 0
        self._traffic = deque()
        self._actions = deque()

    def publish(self, data, read_at, ready=False):
        with self._lock:
            self._data = data
            self._read_at = read_at
            self._ready = ready
            if not data or data["mode"] != "demo" or not ready:
                self._queued = None

    def close(self):
        with self._lock:
            self._closed = True
            self._queued = self._data = None

    @staticmethod
    def _permit(history, limit, now):
        while history and now - history[0] >= 1:
            history.popleft()
        if len(history) >= limit:
            return False
        history.append(now)
        return True

    def _authorized(self, token):
        return (
            isinstance(token, str) and token.isascii() and secrets.compare_digest(self.token, token)
        )

    def _status(self, now):
        age = now - self._read_at
        if self._closed or not self._data or not 0 <= age < FRESH_SECONDS:
            return 503, {"error": "no current readback"}
        return 200, dict(
            self._data,
            controls=self.controls
            and self._data["mode"] == "demo"
            and self._ready
            and self._queued is None,
            age_ms=int(age * 1000),
        )

    def feedback_status(self, token):
        """One internal snapshot per OSC tick. Client requests still use the shared budget."""
        with self._lock:
            if self._closed or not self._authorized(token):
                return 401, {}
            return self._status(self._clock())

    def request(self, token, action, value=None):
        if not self._authorized(token):
            return 401, {"error": "unauthorized"}
        with self._lock:
            now = self._clock()
            if not self._permit(self._traffic, 40, now):
                return 429, {"error": "rate limited"}
            code, data = self._status(now)
            if code != 200 or (action == "status" and value is None):
                return code, data
            if not valid_command(action, value):
                return 400, {"error": "invalid command"}
            if not self.controls or self._data["mode"] != "demo":
                return 403, {"error": "read only"}
            if not self._ready or self._queued:
                return 409, {"error": "busy"}
            if not self._permit(self._actions, 6, now):
                return 429, {"error": "command rate limited"}
            self._queued = (now, action, value)
            return 202, {"accepted": True}

    def take(self):
        """Called on the GUI thread. Never replay a delayed event or wait for a target."""
        with self._lock:
            queued, self._queued = self._queued, None
            now = self._clock()
            if (
                queued
                and self._ready
                and not self._closed
                and self._data
                and self._data["mode"] == "demo"
                and self.controls
                and 0 <= now - self._read_at < FRESH_SECONDS
                and 0 <= now - queued[0] < COMMAND_TTL
            ):
                self._ready = False
                return queued[1:]
        return None


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate key")
    return obj


class _Handler(socketserver.BaseRequestHandler):
    """One short HTTP/1.x request, no persistent connection, proxies or chunked input."""

    def handle(self):
        try:
            try:
                code, data = self.read_request()
            except (ValueError, RecursionError):
                code, data = 400, {"error": "invalid request"}
            body = json.dumps(data, allow_nan=False).encode("ascii")
            headers = (
                f"HTTP/1.1 {code} {HTTPStatus(code).phrase}\r\n"
                f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
                "Cache-Control: no-store\r\nConnection: close\r\n"
                "X-Content-Type-Options: nosniff\r\n\r\n"
            )
            self.request.sendall(headers.encode("ascii") + body)
            if code >= 400:
                # Windows can reset a connection with an unread POST body and
                # discard the error reply. Finish sending before discarding
                # in-flight bytes. Never parse a second command or wait on EOF.
                self.request.shutdown(socket.SHUT_WR)
                started = monotonic()
                remaining = 4096
                while remaining:
                    timeout = 0.05 - (monotonic() - started)
                    if timeout <= 0:
                        break
                    self.request.settimeout(timeout)
                    chunk = self.request.recv(remaining)
                    if not chunk:
                        break
                    remaining -= len(chunk)
        except OSError:
            pass  # Closed or timed out. Never log credentials or request bodies.

    def read_request(self):
        deadline = monotonic() + 0.75

        def receive():
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError
            self.request.settimeout(remaining)
            part = self.request.recv(1024)
            if not part:
                raise ValueError
            return part

        buf = b""
        while b"\r\n\r\n" not in buf and len(buf) < 4096:
            buf += receive()
        raw, sep, body = buf.partition(b"\r\n\r\n")
        if not sep or len(raw) > 4096:
            raise ValueError
        lines = raw.decode("ascii").split("\r\n")
        method, path, version = lines[0].split(" ")
        if version not in ("HTTP/1.0", "HTTP/1.1"):
            raise ValueError
        fields = {}
        for line in lines[1:]:
            name, value = line.split(":", 1)
            name = name.lower()
            if name in fields or not re.fullmatch("[a-z0-9-]+", name):
                raise ValueError
            fields[name] = value.strip()
        port = self.server.server_address[1]
        if fields.get("host") not in (f"{HOST}:{port}", f"localhost:{port}") or any(
            key in fields for key in ("origin", "transfer-encoding", "expect")
        ):
            return 403, {"error": "local clients only"}
        auth = fields.get("authorization", "")
        if not auth.startswith("Bearer "):
            return 401, {"error": "unauthorized"}
        token = auth[7:]
        size = fields.get("content-length", "0")
        if not size.isdecimal() or len(size) > 3 or int(size) > 512:
            raise ValueError
        base = self.server.gateway.http_base
        if (method, path) == ("GET", base + "/status") and int(size) == 0 and not body:
            return self.server.gateway.request(token, "status")
        if (method, path) != ("POST", base + "/command"):
            return 404, {"error": "unknown route"}
        if fields.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
            return 415, {"error": "JSON required"}
        while len(body) < int(size):
            body += receive()
        if len(body) != int(size):
            raise ValueError
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
        if (
            not isinstance(data, dict)
            or data.keys() != {"action", "value"}
            or not valid_command(data["action"], data["value"])
        ):
            raise ValueError
        return self.server.gateway.request(token, data["action"], data["value"])


class _LocalHTTPS(socketserver.TCPServer):
    """Bound handshakes as well as request parsing. Never fall back to HTTP."""

    def finish_request(self, request, client_address):
        request.settimeout(0.75)
        try:
            with self.context.wrap_socket(request, server_side=True) as secure:
                super().finish_request(secure, client_address)
        except OSError:
            # A client without trust or a legacy HTTP client must not reach the API.
            pass


class HttpServer:
    def __init__(self, gateway, port=0):
        self.gateway = gateway
        self.port = port
        self._server = None

    def start(self, *, diagnostic=False):
        if self._server:
            raise RuntimeError("Already running.")
        prefix = "ADAM_STUDIO" if self.gateway.http_base.startswith("/v1/studio/") else "ADAM_CONTROLLER"
        if diagnostic:
            if self.port or self.gateway.controls or not self.gateway.ephemeral:
                raise ValueError("Diagnostics require a temporary read-only service on port zero.")
            cert = key = None
        else:
            cert, key = (os.getenv(prefix + suffix) for suffix in ("_HTTPS_CERT", "_HTTPS_KEY"))
        try:
            self.context, self.fingerprint = make_context(HOST, cert, key)
        except (OSError, ImportError, ValueError) as exc:
            raise RuntimeError(
                f"HTTPS not started. Check {prefix}_HTTPS_CERT and {prefix}_HTTPS_KEY."
                if cert or key
                else "HTTPS not started. Check TLS support and temporary storage."
            ) from exc
        server = _LocalHTTPS((HOST, self.port), _Handler, bind_and_activate=False)
        server.context = self.context
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                server.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                server.allow_reuse_address = True
            server.server_bind()
            server.server_activate()
            self.port = server.server_address[1]
            server.gateway = self.gateway
            self._thread = threading.Thread(
                target=server.serve_forever, args=(0.04,), name="Local automation HTTPS", daemon=True
            )
            self._thread.start()
        except BaseException:
            server.server_close()
            raise
        self._server = server
        return self

    def close(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._thread.join()
            self._server = None
