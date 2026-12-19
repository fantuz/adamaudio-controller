"""Synchronous AES70/OCP.1 client for one ADAM A-Series monitor.

The wire mappings are based on observations published by dmach/pacontrol,
irudoy/sd-plugins and Perhan35/hass-adam-audio-control. This client only
uses unicast UDP. Use a separate Speaker per monitor and serialize its calls.
"""

import math
import socket
from ipaddress import IPv4Address
from struct import Struct
from time import monotonic, perf_counter

from . import events
from .networkhealth import Traffic
from .oca import decode_class, decode_model, decode_string

_HEADER = Struct("!BHIBH")
_REQUEST = Struct("!IIIHHB")
_REPLY = Struct("!IIBB")
_UINT16 = Struct("!H")
_INT8 = Struct("!b")

_MANAGER = 1
_LEVEL = 0x01010002
_INPUT = 0x0101000B
_MUTE = 0x02010015
_VOICING = 0x03010069
_SLEEP = 0x0303006C
_LED = 0x0304000C
_BRIGHTNESS = 0x03030079
_INPUTS = ("RCA", "XLR")
_VOICINGS = ("Pure", "UNR", "Ext")

# Candidate A Series layouts. A new model must independently confirm the
# definition, role and raw range for the specific control being changed.
_SERIES_CONTROLS = {
    "level": (_LEVEL, ("Gain", "Ext trim"), "b", ((-120, 24), (-40, 12))),
    "mute": (_MUTE, ("Mute",), "H", ((1, 5),)),
    "input": (_INPUT, ("Input", "Input Select"), "H", ((0, 1),)),
    "voicing": (_VOICING, ("Voicing",), "H", ((0, 2),)),
    "sleep": (_SLEEP, ("Sleep",), "H", ((0, 1),)),
    "identify": (_LED, ("Identify",), "b", ((0, 1),)),
    "brightness": (_BRIGHTNESS, ("Front LED Brightness",), "H", ((0, 255),)),
}


def endpoint(text):
    host, _, port = text.strip().partition(":")
    ip = IPv4Address(host)
    if ip.is_multicast or ip.is_unspecified or int(ip) == 0xFFFFFFFF:
        raise ValueError("Enter a single speaker's IPv4 address.")
    port = int(port or 49494)
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    return str(ip), port


def distinct_targets(addresses):
    """Two ports on the loopback simulator are separate peers, unlike a physical IP."""
    if not addresses or len(set(addresses)) != len(addresses):
        return False
    hosts = [ip for ip, _ in addresses]
    if any(IPv4Address(ip).is_loopback for ip in hosts):
        return all(ip == "127.0.0.1" for ip in hosts)
    return len(set(hosts)) == len(hosts)


class ProtocolError(OSError):
    """The speaker rejected a command or returned an invalid response."""


class StatusError(ProtocolError):
    """An explicit OCA failure reply, distinct from a malformed response."""

    def __init__(self, status: int):
        super().__init__(f"Monitor returned OCA status {status}")
        self.status = status


def _packet(kind: int, body: bytes) -> bytes:
    # OCP.1's size excludes the first (sync) byte.
    return _HEADER.pack(0x3B, 1, _HEADER.size - 1 + len(body), kind, 1) + body


def _response(data: bytes, wanted: int) -> tuple[int, bytes] | None:
    """Match a handle, ignoring heartbeats, notifications and late replies."""
    if len(data) < _HEADER.size:
        return None
    sync, version, length, kind, count = _HEADER.unpack_from(data)
    if (sync, version, kind) != (0x3B, 1, 3):
        return None
    if length != len(data) - 1 or not count:
        raise ProtocolError("Invalid OCA response header")
    pos = _HEADER.size
    match = None
    for _ in range(count):
        if len(data) - pos < _REPLY.size:
            raise ProtocolError("Truncated OCA response")
        size, handle, status, params = _REPLY.unpack_from(data, pos)
        if not _REPLY.size <= size <= len(data) - pos:
            raise ProtocolError("Invalid OCA response length")
        if handle == wanted:
            if status:
                raise StatusError(status)
            if match is not None:
                raise ProtocolError("Duplicate OCA response handle")
            match = params, data[pos + _REPLY.size : pos + size]
        pos += size
    if pos != len(data):
        raise ProtocolError("Trailing bytes in OCA response")
    return match


class Speaker:
    """One monitor. Setters check the acknowledgement, callers verify state."""

    def __init__(self, ip: str, port: int = 49494, timeout: float = 0.7):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Expected a positive timeout")
        self.ip = str(IPv4Address(ip))
        self.timeouts = self.read_retries = 0
        self.traffic = Traffic()
        self.port = port
        self._timeout = timeout
        self._handle = 0
        self._heartbeat_due = 0.0
        self._subscriptions: set[int] = set()
        self._pending_events: set[int] = set()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # The OS only forwards packets from this monitor's address/port.
            self._sock.connect((self.ip, self.port))
        except Exception:
            self._sock.close()
            raise

    def close(self) -> None:
        try:
            self.clear_events()
        finally:
            self._sock.close()

    @property
    def event_count(self) -> int:
        return len(self._subscriptions)

    def subscribe_events(self) -> int:
        """Register on an already verified A7V session. Always retain fallback polling."""
        # Several sequential acknowledgements can span more than 450 ms on
        # the Windows desktop. Stop early on an unsupported or silent peer.
        deadline = monotonic() + 1.5
        for obj in events.EMITTERS:
            if obj in self._subscriptions:
                continue
            timeout = min(0.35, self._timeout, deadline - monotonic())
            if timeout <= 0:
                break
            try:
                ack = self._call(
                    events.MANAGER, 3, 1, events.subscription(obj), params=5, timeout=timeout
                )
            except StatusError as exc:
                if exc.status in (8, 11):
                    break
                continue
            except OSError:
                break
            if ack != (0, b""):
                break
            self._subscriptions.add(obj)
        return self.event_count

    def clear_events(self) -> None:
        """Best-effort session cleanup using commands that request no response."""
        self._pending_events.clear()
        while self._subscriptions:
            obj = self._subscriptions.pop()
            args = events.subscription(obj, remove=True)
            try:
                self._sock.send(_packet(0, self._request(events.MANAGER, 3, 2, args, 2)))
            except OSError:
                # An unavailable monitor will expire this session on its own.
                self._subscriptions.clear()

    def _collect_events(self, data: bytes) -> None:
        if self._subscriptions and data[7:8] == b"\x02":
            self._pending_events.update(events.notification_sources(data) & self._subscriptions)

    def take_events(self) -> frozenset[str]:
        """Drain a bounded burst on the socket owner thread, between requests."""
        if not self._subscriptions:
            return frozenset()
        timeout = self._sock.gettimeout()
        try:
            self._sock.setblocking(False)
            for _ in range(32):
                self._collect_events(self._sock.recv(65535))
        except OSError:
            # No more packets or an unavailable peer. The next regular read
            # owns connection error handling and identity verification.
            pass
        finally:
            self._sock.settimeout(timeout)
        names = frozenset(events.EMITTERS[obj] for obj in self._pending_events)
        self._pending_events.clear()
        if names:
            self.traffic.notified(names)
        return names

    def _request(self, obj: int, level: int, method: int, arg: bytes, params: int) -> bytes:
        self._handle = self._handle % 0xFFFFFFFF + 1
        return (
            _REQUEST.pack(_REQUEST.size + len(arg), self._handle, obj, level, method, params) + arg
        )

    def _call(
        self,
        obj: int,
        level: int,
        method: int,
        arg: bytes = b"",
        *,
        params: int | None = None,
        timeout: float | None = None,
    ) -> tuple[int, bytes]:
        start = perf_counter()
        try:
            response = self._exchange(obj, level, method, arg, params, timeout, monotonic())
        except OSError:
            self.traffic.failures += 1
            raise
        self.traffic.replied(start)
        return response

    def _exchange(self, obj, level, method, arg, params, timeout, now):
        timeout = self._timeout if timeout is None else timeout
        self._sock.settimeout(timeout)
        if now >= self._heartbeat_due:
            # Refresh on active sessions. Re-open idle sessions on demand.
            self._sock.send(_packet(4, _UINT16.pack(30)))
            self._heartbeat_due = now + 15
        body = self._request(obj, level, method, arg, bool(arg) if params is None else params)
        self._sock.send(_packet(1, body))
        deadline = monotonic() + timeout
        # An absolute deadline bounds the wait even when stale packets arrive.
        while (remaining := deadline - monotonic()) > 0:
            self._sock.settimeout(remaining)
            try:
                data = self._sock.recv(65535)
            except TimeoutError:
                break
            self._collect_events(data)
            reply = _response(data, self._handle)
            if reply is not None:
                return reply
        self._heartbeat_due = 0.0
        self.timeouts += 1
        raise TimeoutError(f"No reply from {self.ip} for OCA object {obj:#010x}")

    def _text(self, method: int) -> str:
        count, data = self._call(_MANAGER, 3, method)
        if count != 1 or len(data) < 2:
            raise ProtocolError("Invalid monitor identity")
        size = _UINT16.unpack_from(data)[0]
        try:
            value = data[2:].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProtocolError("Invalid UTF-8 in monitor identity") from exc
        if size not in (len(value), len(data) - 2):
            raise ProtocolError("Invalid monitor identity length")
        return value.rstrip("\x00").strip()

    def identity(self) -> tuple[str, str]:
        """GetModelDescription identifies the hardware. GetDeviceName is user-editable."""
        try:
            try:
                count, data = self._call(_MANAGER, 3, 6)
            except TimeoutError:
                # A fresh session can miss its first read. Never replay writes.
                self.read_retries += 1
                count, data = self._call(_MANAGER, 3, 6)
        except StatusError as exc:
            if exc.status not in (8, 11):
                raise
            raise ProtocolError(
                "Cannot verify the hardware model. Use Explorer for device information."
            ) from exc
        if count != 1:
            raise ProtocolError("Invalid monitor model description")
        try:
            manufacturer, model, _ = decode_model(data)
        except ValueError as exc:
            raise ProtocolError("Malformed monitor model description") from exc
        if manufacturer.strip().casefold() != "adam audio" or not model.strip():
            raise ProtocolError("Expected an ADAM Audio monitor with a model name")
        return model.strip(), self._text(3)

    def _read(self, obj: int, level: int = 4, codec: Struct = _UINT16) -> int:
        count, data = self._call(obj, level, 1)
        # Numeric actuators may append minimum and maximum after the value.
        if count not in (1, 3) or len(data) != count * codec.size:
            raise ProtocolError(f"Unexpected OCA value for object {obj:#010x}")
        return codec.unpack_from(data)[0]

    def _write(self, obj: int, value: int, level: int = 4, codec: Struct = _UINT16) -> None:
        if self._call(obj, level, 2, codec.pack(value)) != (0, b""):
            raise ProtocolError(f"Unexpected acknowledgement for object {obj:#010x}")

    def check_control(self, control: str) -> None:
        """Read the candidate object's contract before any experimental write."""
        obj, roles, fmt, limits = _SERIES_CONTROLS[control]
        cid, level = ("1.1.1.1.2", 5) if fmt == "b" else ("1.1.1.4", 4)
        try:
            count, data = self._call(obj, 1, 1)
            if count != 1 or decode_class(data) != (cid, 1):
                raise ProtocolError(f"Unexpected {control} class or version.")
            count, data = self._call(obj, 1, 5)
            if count != 1 or decode_string(data).strip() not in roles:
                raise ProtocolError(f"Unexpected {control} role.")
        except ValueError as exc:
            raise ProtocolError(f"Malformed {control} metadata.") from exc
        count, data = self._call(obj, level, 1)
        codec = Struct("!3" + fmt)
        if count != 3 or len(data) != codec.size:
            raise ProtocolError(f"Missing {control} value or limits.")
        value, low, high = codec.unpack(data)
        if (low, high) not in limits or not low <= value <= high:
            raise ProtocolError(f"Unexpected {control} value or range.")
        if control == "mute" and value not in (1, 5):
            raise ProtocolError("Unrecognized mute state.")
        if control == "level" and not -40 <= value <= 12:
            raise ProtocolError("Gain outside supported trim range.")

    def level(self) -> int:
        """Read the Ext trim in signed half-decibel steps."""
        return self._read(_LEVEL, 5, _INT8)

    def set_level(self, value: int) -> None:
        if type(value) is not int or not -40 <= value <= 12:
            raise ValueError("Level must be an integer from -40 to 12 in half-dB steps")
        self._write(_LEVEL, value, 5, _INT8)

    def mute(self) -> bool:
        """Return the reported state. Some firmware may return a stale value."""
        value = self._read(_MUTE)
        if value not in (1, 5):
            raise ProtocolError(f"Unknown mute state {value}")
        return value == 5

    def set_mute(self, value: bool) -> None:
        if type(value) is not bool:
            raise ValueError("Mute requires a boolean")
        self._write(_MUTE, 5 if value else 1)

    def sleep(self) -> bool:
        value = self._read(_SLEEP)
        if value not in (0, 1):
            raise ProtocolError(f"Unknown sleep state {value}")
        return bool(value)

    def set_sleep(self, value: bool) -> None:
        if type(value) is not bool:
            raise ValueError("Sleep requires a boolean")
        self._write(_SLEEP, int(value))

    def input(self) -> str:
        value = self._read(_INPUT)
        if value >= len(_INPUTS):
            raise ProtocolError(f"Unknown input {value}")
        return _INPUTS[value]

    def set_input(self, value: str) -> None:
        if value not in _INPUTS:
            raise ValueError("Input must be XLR or RCA")
        self._write(_INPUT, _INPUTS.index(value))

    def voicing(self) -> str:
        value = self._read(_VOICING)
        if value >= len(_VOICINGS):
            raise ProtocolError(f"Unknown voicing {value}")
        return _VOICINGS[value]

    def set_voicing(self, value: str) -> None:
        if value not in _VOICINGS:
            raise ValueError("Voicing must be Pure, UNR or Ext")
        self._write(_VOICING, _VOICINGS.index(value))

    def identify(self) -> None:
        """Pulse Identify. The signed byte resets to zero on the monitor."""
        self._write(_LED, 1, 5, _INT8)

    def brightness(self) -> int:
        """Accept the A7V front LED switch only when its metadata and range agree."""
        n, data = self._call(_BRIGHTNESS, 1, 1)
        if n != 1 or decode_class(data)[0] != "1.1.1.4":
            raise ProtocolError("Unexpected front LED class.")
        n, data = self._call(_BRIGHTNESS, 1, 5)
        if n != 1 or decode_string(data).strip() != "Front LED Brightness":
            raise ProtocolError("Unexpected front LED role.")
        n, data = self._call(_BRIGHTNESS, 4, 1)
        if n != 3 or len(data) != 6 or data[2:] != b"\x00\x00\x00\xff" or data[0]:
            raise ProtocolError("Unexpected front LED range.")
        return data[1]

    def set_brightness(self, value: int) -> None:
        if type(value) is not int or not 1 <= value <= 255:
            raise ValueError("Choose front LED brightness from 1 to 255.")
        if self.brightness() != value:
            self._write(_BRIGHTNESS, value, 4)
