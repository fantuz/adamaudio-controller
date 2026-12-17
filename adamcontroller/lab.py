"""Configurable OCP.1 test peers on IPv4 loopback. No discovery, audio or hardware."""

import argparse
import json
import socket
import sys
from contextlib import ExitStack, suppress
from dataclasses import dataclass, replace
from secrets import token_hex
from struct import Struct, pack, unpack, unpack_from
from threading import Event, Lock, Thread
from time import monotonic

from . import events
from .backplate import SPECS, Spec, demo_defaults
from .firmware import APPLICATION_METHOD, APPLICATION_OBJECT, APPLICATION_SELECTOR
from .models import PROFILES, active_model
from .protocol import StatusError, _packet
from .sample import SubSample, _class, _text

HOST = "127.0.0.1"
MAX_STUDIO_DEVICES = 32
MODELS = tuple(p.model for p in PROFILES)
BUILDS = {"older": 0x09CC9701, "reference": 0x12BEC6C0, "newer": 0x15A49780, "missing": None}
CONTROLS = {
    "level": Spec("Ext trim", 0x01010002, "Gain", "b", -40, 12, 0.5, "dB"),
    "mute": Spec("Mute", 0x02010015, "Mute", "H", 1, 5),
    "sleep": Spec("Sleep", 0x0303006C, "Sleep", "H", 0, 1),
    "input": Spec("Input", 0x0101000B, "Input", "H", 0, 1),
    "voicing": Spec("Voicing", 0x03010069, "Voicing", "H", 0, 2),
    "identify": Spec("Identify", 0x0304000C, "Identify", "b", 0, 1),
    **SPECS,
}
CHOICES = {
    "mute": {1: "Off", 5: "On"},
    "input": {0: "RCA", 1: "XLR"},
    "voicing": {0: "Pure", 1: "UNR", 2: "Ext"},
}
_KEYS = {s.ono: key for key, s in CONTROLS.items()}
_HEADER = Struct("!BHIBH")
_COMMAND = Struct("!IIIHHB")


def display(key, value):
    return CHOICES[key][value] if key in CHOICES else CONTROLS[key].display(value)


@dataclass(frozen=True)
class Faults:
    latency_ms: int = 0
    offline: bool = False
    lose_ack: bool = False
    unsupported: str = ""
    firmware: str = "reference"
    disconnect_on_write: bool = False

    def __post_init__(self):
        if type(self.latency_ms) is not int or not 0 <= self.latency_ms <= 1000:
            raise ValueError("Choose 0 to 1000 ms of reply latency.")
        if any(
            type(x) is not bool for x in (self.offline, self.lose_ack, self.disconnect_on_write)
        ):
            raise ValueError("Invalid fault switch.")
        if self.unsupported != "" and self.unsupported not in CONTROLS:
            raise ValueError("Unknown simulated control.")
        if self.firmware not in BUILDS:
            raise ValueError("Unknown firmware scenario.")


def _check_value(key, value):
    spec = CONTROLS[key]
    if (
        type(value) is not int
        or not spec.minimum <= value <= spec.maximum
        or (key in CHOICES and value not in CHOICES[key])
    ):
        raise ValueError("Invalid lab value.")


def validate_frame(values):
    if (
        not isinstance(values, dict)
        or not {"input", "voicing", "sleep", "mute"} <= values.keys()
        or values.keys() - (CONTROLS.keys() - {"identify"})
        or ("level" in values and values["voicing"] != 2)
    ):
        raise ValueError("Invalid recorded controls.")
    for key, value in values.items():
        _check_value(key, value)


class LabServer:
    """One local peer. Instantiate on Start and close on Stop or context exit."""

    def __init__(self, model="A7V", faults=None, *, replay_values=None):
        if model not in MODELS:
            raise ValueError("Choose a lab model from " + ", ".join(MODELS))
        self.model = model
        self.tcp = not active_model(model)
        self._sub = SubSample(model) if self.tcp else None
        self._lock = Lock()
        self._stop = Event()
        self._faults = faults or Faults()
        self._serial = "LAB-" + token_hex(4).upper()
        self._requests = self._writes = self._dropped = 0
        self._last = "Ready"
        self._values = dict(
            level=-18, mute=1, sleep=0, input=1, voicing=2, identify=0, **demo_defaults()
        )
        self._replay = replay_values is not None
        if self._replay:
            self.load_frame(replay_values)
        self._subscriptions = {}
        self._sock = socket.socket(
            socket.AF_INET, socket.SOCK_STREAM if self.tcp else socket.SOCK_DGRAM
        )
        try:
            self._sock.bind((HOST, 0))
            self._sock.settimeout(0.05)
            if self.tcp:
                self._sock.listen(2)
            self.port = self._sock.getsockname()[1]
            self.address = ("tcp://" if self.tcp else "") + f"{HOST}:{self.port}"
            self._worker = Thread(target=self._serve, name=f"Lab {model}", daemon=True)
            self._worker.start()
        except Exception:
            self._sock.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def request_stop(self):
        """Signal every peer before joining a large group of server threads."""
        self._stop.set()

    def close(self):
        self.request_stop()
        self._worker.join()
        self._sock.close()

    def snapshot(self):
        with self._lock:
            return dict(
                serial=self._serial,
                requests=self._requests,
                writes=self._writes,
                dropped=self._dropped,
                last=self._last,
                faults=self._faults,
                values={} if self.tcp else self._values.copy(),
            )

    def configure(self, **changes):
        with self._lock:
            self._faults = replace(self._faults, **changes)

    def load_frame(self, values):
        """Replace an isolated replay peer's visible controls without issuing commands."""
        if not self._replay or self.tcp:
            raise ValueError("Replay requires a dedicated A Series peer.")
        validate_frame(values)
        with self._lock:
            self._values = values.copy()

    def replace_identity(self):
        with self._lock:
            self._serial = "LAB-" + token_hex(4).upper()
            self._subscriptions.clear()
            self._last = "Serial changed. Reconnect to verify."

    def reboot(self):
        """End a simulated outage without changing identity or stored settings."""
        with self._lock:
            self._subscriptions.clear()
            self._faults = replace(
                self._faults, offline=False, lose_ack=False, disconnect_on_write=False
            )
            self._last = "Restarted. Verify current settings."

    def relocate(self):
        """Keep the old port reserved and silent. Caller owns the new peer."""
        if self.tcp or self._replay:
            raise ValueError("Only an active A Series simulator can move.")
        replacement = LabServer(self.model)
        with self._lock, replacement._lock:
            replacement._serial = self._serial
            replacement._values = self._values.copy()
            replacement._faults = self._faults
            self._subscriptions.clear()
            self._faults = replace(self._faults, offline=True)
        return replacement

    def external(self, key, value):
        """Simulate a local change and invalidate the subscribed A7V reading."""
        if self.tcp or self._replay or key not in CONTROLS or key == "identify":
            raise ValueError("Choose an adjustable A Series setting.")
        with self._lock:
            self._set(key, value)
            self._last = f"External · {CONTROLS[key].label} {display(key, value)}"
            spec = CONTROLS[key]
            destination = self._subscriptions.get(spec.ono)
            if destination and not self._faults.offline:
                body = pack("!QBHIHHHH", 0, 2, 0, spec.ono, 1, 1, spec.level, 1)
                body += pack("!" + spec.fmt, value) + b"\x01"
                event = _packet(2, pack("!I", 4 + len(body)) + body)
                with suppress(OSError):
                    self._sock.sendto(event, destination)

    def _set(self, key, value):
        _check_value(key, value)
        self._values[key] = 0 if key == "identify" else value

    def _serve(self):
        while not self._stop.is_set():
            try:
                if self.tcp:
                    client, address = self._sock.accept()
                    with client:
                        if address[0] == HOST:
                            self._stream(client, address)
                else:
                    data, address = self._sock.recvfrom(4097)
                    if address[0] == HOST:
                        reply = self._respond(data, address)
                        if reply:
                            self._sock.sendto(reply, address)
            except OSError:
                # Includes the bounded accept/receive timeout and clients closing mid-request.
                continue

    def _stream(self, client, address):
        # One inspection at a time. Bound both frame length and idle time.
        client.settimeout(0.05)
        data = bytearray()
        deadline = monotonic() + 3
        while not self._stop.is_set() and monotonic() < deadline:
            try:
                chunk = client.recv(4096 - len(data))
            except TimeoutError:
                continue
            if not chunk:
                return
            data.extend(chunk)
            while len(data) >= _HEADER.size:
                size = unpack_from("!I", data, 3)[0] + 1
                if not _HEADER.size <= size <= 4096:
                    return
                if len(data) < size:
                    break
                reply = self._respond(bytes(data[:size]), address)
                del data[:size]
                if reply:
                    client.sendall(reply)
                deadline = monotonic() + 3

    def _respond(self, data, address):
        if self._stop.is_set() or not _HEADER.size + _COMMAND.size <= len(data) <= 4096:
            return None  # Ignore keepalives and incomplete requests.
        sync, version, length, kind, count = _HEADER.unpack_from(data)
        if (sync, version, length, count) != (59, 1, len(data) - 1, 1) or kind not in (0, 1):
            return None
        size, handle, obj, level, method, argc = _COMMAND.unpack_from(data, _HEADER.size)
        if size != len(data) - _HEADER.size or (kind == 0 and (obj, level, method) != (4, 3, 2)):
            return None
        arg = data[_HEADER.size + _COMMAND.size :]
        with self._lock:
            self._requests += 1
            faults = self._faults
            if faults.disconnect_on_write and method == 2 and obj in _KEYS:
                self._faults = faults = replace(faults, offline=True, disconnect_on_write=False)
            if faults.offline:
                self._dropped += 1
                return None
            writes = self._writes
            status = 0
            try:
                params, payload = self._call(obj, level, method, argc, arg, address)
            except StatusError as exc:
                status, params, payload = exc.status, 0, b""
            except (ValueError, KeyError):
                status, params, payload = 6, 0, b""
            if self._writes != writes and faults.lose_ack:
                self._faults = replace(faults, lose_ack=False)
                self._dropped += 1
                self._last += " · reply lost"
                return None
        if kind == 0 or self._stop.wait(faults.latency_ms / 1000):
            return None
        return _packet(3, pack("!IIBB", 10 + len(payload), handle, status, params) + payload)

    def _call(self, obj, level, method, argc, arg, address):
        if self.model == "A7V" and (obj, level) == (events.MANAGER, 3) and len(arg) >= 4:
            emitter = unpack_from("!I", arg)[0]
            if (method, argc) == (1, 5) and arg == events.subscription(emitter):
                self._subscriptions[emitter] = address
            elif (method, argc) == (2, 2) and arg == events.subscription(emitter, remove=True):
                if self._subscriptions.get(emitter) == address:
                    del self._subscriptions[emitter]
            else:
                raise StatusError(6)
            return 0, b""
        if argc != int(bool(arg)):
            raise StatusError(6)
        firmware = "missing" if self._replay else self._faults.firmware
        if obj == 1 and level == 3 and not arg:
            return 1, {
                1: pack("!H", 1),
                3: _text(self._serial),
                4: _text("LAB · " + self.model),
                6: _text("ADAM Audio") + _text(self.model) + _text("Synthetic lab"),
                20: _text("Simulated device"),
            }[method]
        if (obj, level, method) == (3, 3, 1) and not arg and firmware != "missing":
            patch = {"older": 2, "reference": 3, "newer": 4}[firmware]
            return 1, pack("!HIIIH", 1, 1, 0, patch, 1)
        if self.tcp:
            if arg or method == 2:
                raise StatusError(15)
            return self._sub._call(obj, level, method)
        if (
            self.model == "A7V"
            and obj == APPLICATION_OBJECT
            and (level, method) == APPLICATION_METHOD
            and arg == APPLICATION_SELECTOR
            and BUILDS[firmware] is not None
        ):
            return 4, pack("!IIII", 0x80000000, 1, BUILDS[firmware], 4)
        if obj == 100 and not arg:
            if (level, method) == (1, 1):
                return 1, _class("1.1.3")
            if (level, method) == (3, 6):
                records = [
                    pack("!I", spec.ono) + _class(spec.class_id) + pack("!I", 100)
                    for key, spec in CONTROLS.items()
                    if key != self._faults.unsupported and key in self._values
                ]
                return 1, pack("!H", len(records)) + b"".join(records)
        key = _KEYS.get(obj)
        if key not in self._values or key == self._faults.unsupported:
            raise StatusError(5)
        if self._replay and method == 2:
            raise StatusError(15)
        spec = CONTROLS[key]
        if (level, method) == (1, 1) and not arg:
            return 1, _class(spec.class_id)
        if (level, method) == (1, 5) and not arg:
            return 1, _text(spec.role)
        if level == spec.level and method == 1 and not arg:
            return 3, pack("!3" + spec.fmt, self._values[key], spec.minimum, spec.maximum)
        if level == spec.level and method == 2 and len(arg) == Struct("!" + spec.fmt).size:
            value = unpack("!" + spec.fmt, arg)[0]
            self._set(key, value)
            self._writes += 1
            self._last = f"Write · {spec.label} {display(key, value)}"
            return 0, b""
        raise StatusError(11)


def _arguments(parser):
    parser.add_argument(
        "models", nargs="*", help="Default is two A7Vs. Choose from " + ", ".join(MODELS)
    )
    parser.add_argument(
        "--studio",
        action="store_true",
        help=f"Allow up to {MAX_STUDIO_DEVICES} independent loopback devices instead of two.",
    )
    parser.add_argument(
        "--seconds", type=int, help="Run for 1–86400 seconds. Default until Ctrl+C."
    )
    parser.add_argument("--latency-ms", type=int, default=0, help="Delay each reply by 0–1000 ms.")
    parser.add_argument("--firmware", choices=BUILDS, default="reference")
    parser.add_argument(
        "--unsupported", choices=CONTROLS, default="", help="Disable one A Series control."
    )
    parser.add_argument("--offline", action="store_true", help="Ignore all requests.")
    parser.add_argument(
        "--lose-ack", action="store_true", help="Apply the first write but drop its reply."
    )
    parser.add_argument("--json", action="store_true", help="Print the endpoint list as JSON.")
    parser.set_defaults(run=_run)


def add_lab_command(commands):
    from .scenarios import add_scenario_command

    _arguments(commands.add_parser("lab", help="Run synthetic speakers on loopback only."))
    add_scenario_command(commands)


def _run(args):
    if args.seconds is not None and not 1 <= args.seconds <= 86400:
        raise ValueError("Choose 1–86400 seconds.")
    models = args.models or ("A7V", "A7V")
    if len(models) > MAX_STUDIO_DEVICES:
        raise ValueError(f"Choose up to {MAX_STUDIO_DEVICES} lab devices.")
    if len(models) > 2 and not args.studio:
        raise ValueError("Choose one or two devices, or use --studio to start more.")
    faults = Faults(args.latency_ms, args.offline, args.lose_ack, args.unsupported, args.firmware)
    with ExitStack() as stack:
        peers = [stack.enter_context(LabServer(model, faults)) for model in models]
        rows = [{"model": peer.model, "address": peer.address} for peer in peers]
        if args.json:
            print(json.dumps(rows), flush=True)
        else:
            for peer in peers:
                print(f"LAB   {peer.model:<11}  {peer.address}", flush=True)
            print(
                "Loopback only. Copy addresses into Connection (UDP) or Explorer (TCP). Ctrl+C stops the lab.",
                flush=True,
            )
        try:
            # A bounded wait also lets Windows deliver console Ctrl+C promptly.
            deadline = monotonic() + args.seconds if args.seconds else None
            idle = Event()
            while deadline is None or (remaining := deadline - monotonic()) > 0:
                idle.wait(0.25 if deadline is None else min(remaining, 0.25))
        except KeyboardInterrupt:
            pass
        finally:
            for peer in peers:
                peer.request_stop()
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    _arguments(parser)
    try:
        return _run(parser.parse_args(argv))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
