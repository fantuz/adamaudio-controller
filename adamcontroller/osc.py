"""Small OSC 1.0 vocabulary on IPv4 loopback. The shared gateway owns all permissions."""

import math
import re
import socket
from collections import deque
from struct import pack, unpack
from threading import Event, Lock, Thread
from time import monotonic

_HOST = "127.0.0.1"
_LIMIT = 32  # Maximum calls into the shared gateway in a rolling second.
_WATCHERS = 4
_LEASE = 60
_INTERVAL = 0.25
_TOKEN = re.compile(rb"([0-9a-f]{48})\0{4}")


def _string(text):
    data = text.encode("ascii")
    return data + bytes(4 - len(data) % 4)


def _prefixes(base):
    # Require the exact address, type tags and padding. No wildcard or bundle expansion.
    return {
        action: _string(base + "/" + action) + _string(",s" if action == "status" else ",si")
        for action in ("status", "step", "mute", "dim", "watch")
    }


_PREFIXES = _prefixes("/adam")


def _decode(packet, prefixes=_PREFIXES):
    for action, prefix in prefixes.items():
        # A 48-digit OSC string takes 52 bytes, followed by an optional int32.
        expected = len(prefix) + (52 if action == "status" else 56)
        if len(packet) != expected or not packet.startswith(prefix):
            continue
        token = _TOKEN.match(packet, len(prefix))
        if token is None:
            return None
        value = None
        if action != "status":
            (value,) = unpack("!i", packet[token.end() :])
            if action == "watch":
                if not 0 <= value <= _LEASE:
                    return None
            elif action == "step":
                if value not in (-1, 1):
                    return None
            elif value in (0, 1):
                value = bool(value)
            else:
                return None
        return token[1].decode("ascii"), action, value
    return None


def _flag(value):
    if type(value) is not bool:
        raise ValueError("Expected a boolean status.")
    return pack("!i", value)


def _float(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Expected a finite numeric status.")
    return pack("!f", value)


def _state(status, base):
    # Only send the explicitly listed fields. A missing trim has no numeric substitute.
    mode, model = status["mode"], status["model"]
    if mode not in ("demo", "live") or not re.fullmatch(r"[A-Za-z0-9 -]{1,24}", model):
        raise ValueError("Invalid mode or model.")
    tags = ",sis"
    body = _string(mode) + _flag(status["connected"]) + _string(model)
    for key in ("left_db", "right_db"):
        if status[key] is None:
            tags += "N"
        else:
            tags += "f"
            body += _float(status[key])
    for key in ("muted", "dimmed", "controls"):
        body += _flag(status[key])
    return _string(base + "/state") + _string(tags + "iiif") + body + _float(status["age_ms"])


def _reply(action, code, payload, base):
    if code == 200 and action == "status":
        return _state(payload, base)
    # Do not echo credentials, free-form error messages, identifiers or endpoints.
    if (
        code in (400, 403, 409, 429, 503)
        or (code == 200 and action == "watch")
        or (code == 202 and action in ("step", "mute", "dim") and payload.get("accepted") is True)
    ):
        return _string(base + "/result") + _string(",si") + _string(action) + pack("!i", code)
    return None


class _Feedback:
    """One short-lived set of leases owned exclusively by this server's UDP worker."""

    def __init__(self, gateway, base):
        self.gateway, self.base = gateway, base
        self.peers = {}
        self._token = None
        self._next = 0

    def watch(self, peer, token, seconds, now):
        # An opt-in, renewal or cancellation costs a normal authenticated status request.
        code, data = self.gateway.request(token, "status")
        if seconds == 0 and code in (200, 503):
            self.peers.pop(peer, None)
            if not self.peers:
                self._token = None
            return _reply("watch", 200, {}, self.base)
        if code != 200:
            return _reply("watch", code, data, self.base)
        if self._token != token:
            self.peers.clear()
        if peer not in self.peers and len(self.peers) >= _WATCHERS:
            return _reply("watch", 429, {}, self.base)
        packet = _state(data, self.base)
        if not self.peers:
            self._next = now + _INTERVAL
        self._token = token
        # Compare the exact wire state except the final age_ms float.
        self.peers[peer] = (now + seconds, packet[:-4])
        return packet

    def tick(self, sock, stop, now):
        for peer, (until, _) in list(self.peers.items()):
            if now >= until:
                del self.peers[peer]
        if not self.peers:
            self._token = None
            return
        if now < self._next:
            return
        self._next = now + _INTERVAL
        code, data = self.gateway.feedback_status(self._token)
        if code == 200:
            packet = _state(data, self.base)
            signature = packet[:-4]
        elif code == 503:
            packet = _reply("watch", 503, {}, self.base)
            signature = None  # Announce loss of freshness once, then wait for a fresh sample.
        else:
            self.peers.clear()
            self._token = None
            return
        for peer, (until, previous) in list(self.peers.items()):
            if previous == signature or stop.is_set():
                continue
            try:
                sock.sendto(packet, peer)
            except OSError:
                del self.peers[peer]
            else:
                self.peers[peer] = (until, signature)
        if not self.peers:
            self._token = None


class OscServer:
    """Opt-in receiver with one serial worker, no action queue and no LAN destination."""

    def __init__(self, gateway, port=0):
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("Choose an OSC port between 0 and 65535.")
        self._gateway = gateway
        self._base = getattr(gateway, "osc_base", "/adam")
        self._prefixes = _prefixes(self._base)
        self._max_size = max(map(len, self._prefixes.values())) + 56
        self._port = self.port = port
        self._lock = Lock()
        self._worker = None

    def start(self):
        with self._lock:
            if self._worker is not None:
                raise RuntimeError("OSC is already running.")
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8192)
                sock.bind((_HOST, self._port))
                sock.settimeout(0.05)
                self.port = sock.getsockname()[1]
                stop = Event()
                worker = Thread(target=self._serve, args=(sock, stop), name="OSC", daemon=True)
                worker.start()
            except Exception:
                sock.close()
                raise
            self._sock, self._stop, self._worker = sock, stop, worker
        return self

    def close(self):
        with self._lock:
            if self._worker is None:
                return
            self._stop.set()
            self._worker.join(timeout=0.5)
            self._sock.close()
            self._worker = None

    def _serve(self, sock, stop):
        admitted = deque()
        feedback = _Feedback(self._gateway, self._base)
        received = 0
        while not stop.is_set():
            if feedback.peers:
                try:
                    feedback.tick(sock, stop, monotonic())
                except Exception:
                    # Invalid snapshots cannot take down request processing or resume old leases.
                    feedback = _Feedback(self._gateway, self._base)
            try:
                # One extra byte distinguishes overlong datagrams from a valid prefix.
                packet, peer = sock.recvfrom(self._max_size + 1)
            except TimeoutError:
                continue
            except OSError:
                # Includes oversized UDP packets on Windows and closed client ports.
                stop.wait(0.005)
                continue
            if peer[0] != _HOST or peer[1] in (0, self.port) or stop.is_set():
                continue
            received += 1
            if received % 32 == 0 and stop.wait(0.001):
                break
            request = _decode(packet, self._prefixes)
            if request is None:
                continue
            now = monotonic()
            while admitted and now - admitted[0] >= 1:
                admitted.popleft()
            if len(admitted) >= _LIMIT:
                continue
            admitted.append(now)
            try:
                token, action, value = request
                if action == "watch":
                    response = feedback.watch(peer, token, value, now)
                else:
                    code, payload = self._gateway.request(*request)
                    response = _reply(action, code, payload, self._base)
                if response and not stop.is_set():
                    sock.sendto(response, peer)
            except Exception:
                # Fail closed for this packet. No retries, credential logs or error text.
                continue
