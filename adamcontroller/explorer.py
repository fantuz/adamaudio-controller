"""A bounded, getter-only snapshot of one OCA endpoint. No generic method input."""

from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from statistics import median
from struct import Struct, unpack
from time import monotonic, perf_counter

from . import __version__
from .actuators import decode_setting, setting_method
from .firmware import (
    APPLICATION_METHOD,
    APPLICATION_OBJECT,
    APPLICATION_SELECTOR,
    FIRMWARE_FIELDS,
    decode_application,
)
from .models import SUB_PRO, profile_for
from .oca import class_name, decode_class, decode_members, decode_model, decode_string
from .protocol import ProtocolError, StatusError
from .sensors import decode_reading, reading_method
from .subwoofer import capabilities, properties
from .updates import firmware_check

ROOT = 100
MAX_REQUESTS = 180
MAX_OBJECTS = 512
MAX_SECONDS = 14.0

# Fixed A-Series controls confirmed by PAControl and the Home Assistant component.
# Values of the EQ switches are step indices, not dB.
CONTROLS = {
    0x01010002: ("Ext trim", 5, "b", None),
    0x02010015: ("Mute", 4, "H", {1: "Off", 5: "On"}),
    0x0303006C: ("Sleep", 4, "H", {0: "Awake", 1: "Asleep"}),
    0x0101000B: ("Input", 4, "H", {0: "RCA", 1: "XLR"}),
    0x03010069: ("Voicing", 4, "H", {0: "Pure", 1: "UNR", 2: "Ext"}),
    0x03010065: ("Bass", 5, "b", None),
    0x03010066: ("Desk", 5, "b", None),
    0x03010067: ("Presence", 5, "b", None),
    0x03010068: ("Treble", 5, "b", None),
}
DEVICE = {
    "Name": (4, decode_string),
    "Model": (6, decode_model),
    "Serial": (3, decode_string),
    "OCA version": (1, lambda data: str(unpack("!H", data)[0])),
    "Device revision": (20, decode_string),
}
STATES = ("Unknown", "Valid", "Below range", "Above range", "Error")
LAWS = ("Unknown", "VU", "Standard VU", "PPM1", "PPM2", "LKFS", "RMS", "Peak")
PRIVATE = {"Name", "Serial", "Role"}
# Only read these additional settings if the monitor advertises the matching
# role and class. Their numeric values have no inferred scaling or units.
EXTRA_CONTROLS = {
    0x03010063: ("Delay", "1.1.1.1.6", "Delay"),
    0x03030079: ("Front LED Brightness", "1.1.1.4", "Front brightness"),
    0x0303007A: ("Enable Rear Panel LEDs", "1.1.1.4", "Rear LEDs"),
    0x0303007B: ("Front LED alternative colours", "1.1.1.4", "Alternate colours"),
    0x0304006B: ("Speaker Group", "1.1.1.1.6", "Speaker group"),
}
STATUS = {
    1: "Protocol version error",
    2: "Device error",
    3: "Locked",
    4: "Bad format",
    5: "Unknown object",
    6: "Parameter error",
    7: "Parameter out of range",
    8: "Not implemented",
    9: "Invalid request",
    10: "Processing failed",
    11: "Unknown method",
    12: "Partial success",
    13: "Timeout",
    14: "Buffer overflow",
    15: "Permission denied",
    16: "Out of memory",
    17: "Busy",
}


@dataclass
class Request:
    ono: int
    method: str
    getter: str
    result: str
    ms: float | None = None
    detail: str = ""
    response_hex: str = ""
    bytes_received: int | None = None
    parameter_count: int | None = None
    status_code: int | None = None


@dataclass
class Node:
    ono: int
    parent: int
    class_id: str
    version: int
    kind: str
    role: str = ""
    reading: str = ""
    status: str = ""
    law: str = ""
    setting: str = ""


@dataclass
class Snapshot:
    endpoint: str
    simulated: bool = False
    version: str = __version__
    started: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    fields: dict = field(default_factory=dict)
    objects: list[Node] = field(default_factory=list)
    requests: list[Request] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    last_trim: dict | None = None
    enumeration: str = "Unavailable"
    raw_limits: dict = field(default_factory=dict)
    firmware_check: dict = field(default_factory=dict)
    transport: str = "udp"

    @property
    def profile(self):
        return profile_for(self.fields, simulated=self.simulated)

    @property
    def subwoofer(self):
        return capabilities(self)

    @property
    def a7v_controls(self):
        profile = self.profile
        return self.transport in ("udp", "demo") and bool(profile and profile.a7v)

    @property
    def support(self):
        if not self.profile:
            return "Identity only"
        if self.transport == "tcp":
            return "Read-only AES70 preview"
        return self.profile.support

    @property
    def latency(self):
        times = [q.ms for q in self.requests if q.ms is not None and q.result == "OK"]
        return round(median(times), 2) if times else None

    def export(self, private=False):
        """JSON-ready data. Full local reports may contain personal device names and roles."""
        out = asdict(self)
        out["support"] = self.support
        out["median_ms"] = self.latency
        out["redacted"] = not private
        if subwoofer := self.subwoofer:
            out["subwoofer"] = subwoofer
        if not private:
            out["endpoint"] = "[hidden]"
            for key in ("Name", "Serial"):
                if key in out["fields"]:
                    out["fields"][key] = "[hidden]"
            for obj in out["objects"]:
                obj["role"] = ""
            for req in out["requests"]:
                if req["getter"] in PRIVATE or req["result"] in ("Network error", "Invalid"):
                    req["detail"] = ""
                req.pop("response_hex")
        return out


def _raw_control(fmt, count, data):
    codec = Struct("!" + fmt)
    if count not in (1, 3) or len(data) != count * codec.size:
        raise ValueError("Unrecognized value width or count")
    value, *limits = unpack(f"!{count}{fmt}", data)
    if limits and not limits[0] <= value <= limits[1]:
        raise ValueError("Value outside reported limits")
    return value, limits


def control_value(ono, count, data, raw_limits=None):
    label, _, fmt, names = CONTROLS[ono]
    value, limits = _raw_control(fmt, count, data)
    if limits and raw_limits is not None:
        raw_limits[label] = limits
    if names:
        if value not in names:
            raise ValueError(f"Unknown {label} value {value}")
        return names[value]
    if label == "Ext trim":
        if not -40 <= value <= 12:
            raise ValueError(f"Unrecognized trim step {value}")
        return f"{value / 2:.1f} dB"
    return f"Step {value}"


def firmware(data):
    item = Struct("!IIIH")
    if len(data) < 2 or len(data) != 2 + int.from_bytes(data[:2], "big") * item.size:
        raise ValueError("Invalid firmware component list")
    return (
        ", ".join(
            f"#{component}  {major}.{minor}.{build}"
            for major, minor, build, component in item.iter_unpack(data[2:])
        )
        or "Empty list"
    )


def enum_value(data, options):
    if len(data) != 1 or data[0] >= len(options):
        raise ValueError("Unknown enumeration")
    return options[data[0]]


class _Limit(Exception):
    pass


class _Reader:
    """Fixed read-only requests, including one A7V application selector."""

    def __init__(self, speaker, report, cancel):
        self.device = speaker
        self.report = report
        self.cancel = cancel
        self.until = monotonic() + MAX_SECONDS

    def _get(self, ono, method, name, decoder, multi=False):
        from struct import error as StructError

        if self.cancel and self.cancel.is_set():
            raise _Limit("Read cancelled. Results are partial.")
        if len(self.report.requests) >= MAX_REQUESTS or monotonic() >= self.until:
            raise _Limit("Read budget reached. Results are partial.")
        query = Request(ono, f"{method[0]}.{method[1]}", name, "OK")
        self.report.requests.append(query)
        start = perf_counter()
        try:
            if ono == APPLICATION_OBJECT and method == APPLICATION_METHOD:
                count, data = self.device._call(ono, *method, APPLICATION_SELECTOR)
            else:
                count, data = self.device._call(ono, *method)
            query.status_code = 0
            query.bytes_received = len(data)
            query.parameter_count = count
            if not self.report.simulated:
                query.ms = round((perf_counter() - start) * 1000, 2)
            query.response_hex = data[:64].hex(" ") + (" …" if len(data) > 64 else "")
            if not multi and count != 1:
                raise ValueError(f"Expected one return value, received {count}")
            value = decoder(count, data) if multi else decoder(data)
            if isinstance(value, list):
                query.detail = f"{len(value)} objects"
            elif isinstance(value, tuple):
                query.detail = " · ".join(str(part) for part in value)
            else:
                query.detail = str(value)
            return value
        except TimeoutError:
            query.result, query.detail = "Timeout", "No reply before deadline"
        except StatusError as exc:
            if not self.report.simulated:
                query.ms = round((perf_counter() - start) * 1000, 2)
            query.status_code = exc.status
            query.result = "Unsupported" if exc.status in (5, 8, 11) else "Rejected"
            query.detail = f"{STATUS.get(exc.status, 'Device error')} (OCA {exc.status})"
        except ProtocolError as exc:
            query.result, query.detail = "Invalid", str(exc)
        except OSError as exc:
            query.result, query.detail = "Network error", str(exc)
        except (StructError, ValueError) as exc:
            query.result, query.detail = "Undecoded", str(exc)
        if self.report.transport == "tcp" and query.result in (
            "Timeout",
            "Invalid",
            "Network error",
        ):
            raise _Limit("TCP read interrupted. Results are partial.")
        return None

    def identity(self):
        fields = self.report.fields
        for name, (index, decoder) in DEVICE.items():
            result = self._get(1, (3, index), name, decoder)
            if name == "Name" and self.report.requests[-1].result == "Timeout":
                result = self._get(1, (3, index), name, decoder)
            if result is not None:
                if name == "Model":
                    fields.update(dict(zip(("Manufacturer", "Model", "Model version"), result)))
                else:
                    fields[name] = result
            if name == "Model" and not fields:
                self.report.notices.append(
                    "No readable device identity. Check the address and UDP port."
                )
                return False
        profile = self.report.profile
        if not profile:
            self.report.notices.append(
                "Unrecognized manufacturer or model. Stopped after device information."
            )
        return profile

    def controls(self):
        fields = self.report.fields
        build = self._get(
            APPLICATION_OBJECT,
            APPLICATION_METHOD,
            FIRMWARE_FIELDS[0],
            decode_application,
            multi=True,
        )
        if build is not None:
            fields.update(zip(FIRMWARE_FIELDS, build))
        for ono, (label, level, _, _) in CONTROLS.items():
            value = self._get(
                ono,
                (level, 1),
                label,
                lambda count, data: control_value(ono, count, data, self.report.raw_limits),
                True,
            )
            if value is not None:
                self.report.fields[label] = value

    def components(self):
        value = self._get(3, (3, 1), "Firmware components", firmware)
        if value is not None:
            self.report.fields["Firmware components"] = value

    def extra_control(self, node):
        spec = EXTRA_CONTROLS.get(node.ono)
        if not spec or (node.role.strip(), node.class_id) != spec[:2]:
            return
        label = spec[2]
        level, fmt = (4, "H") if node.class_id == "1.1.1.4" else (5, "B")

        def decode(count, data):
            value, limits = _raw_control(fmt, count, data)
            if limits:
                self.report.raw_limits[label] = limits
                return f"{value} (raw, {limits[0]} to {limits[1]})"
            return f"{value} (raw)"

        result = self._get(node.ono, (level, 1), label, decode, True)
        if result is not None:
            self.report.fields[label] = result

    def members(self):
        report = self.report
        sub = bool(report.profile and report.profile.family == SUB_PRO)
        root_class = self._get(ROOT, (1, 1), "Root class", decode_class)
        if root_class and not (root_class[0] == "1.1.3" or root_class[0].startswith("1.1.3.")):
            report.notices.append("Object 100 did not identify as an OCA block.")
            return
        rows = self._get(
            ROOT, (3, 6), "Recursive members", lambda data: decode_members(data, True, ROOT)
        )
        queue = deque([ROOT])
        seen = {ROOT}
        cut = False
        while queue:
            parent = queue.popleft()
            if rows is not None:
                children = rows
                report.enumeration = "Recursive"
            else:
                children = self._get(
                    parent,
                    (3, 5),
                    "Block members",
                    lambda data: decode_members(data, False, parent),
                )
                if children is None:
                    if parent == ROOT:
                        report.notices.append(
                            "No readable root list. Direct replies are still shown."
                        )
                    else:
                        report.enumeration = "Partial"
                    continue
                if parent == ROOT:
                    report.enumeration = "By block"
            for m in children:
                if m.ono in seen:
                    continue
                if len(report.objects) >= MAX_OBJECTS:
                    cut = True
                    break
                seen.add(m.ono)
                report.objects.append(
                    Node(m.ono, m.parent, m.class_id, m.version, class_name(m.class_id))
                )
                if (
                    rows is None
                    and m.ono > ROOT
                    and (m.class_id == "1.1.3" or m.class_id.startswith("1.1.3."))
                ):
                    queue.append(m.ono)
            if cut or rows is not None:
                break
        if cut:
            report.enumeration = "Partial"
            report.notices.append(f"Object limit reached. Showing the first {MAX_OBJECTS} entries.")
        # Read exact known sensors first so an extensive block cannot crowd them out.
        for node in sorted(report.objects, key=lambda n: reading_method(n.class_id) is None):
            # Preserve reserved members in the list without treating managers as sensors.
            if node.ono <= ROOT:
                continue
            method = reading_method(node.class_id)
            if method is not None:
                node.status = (
                    self._get(
                        node.ono, (3, 1), "Reading state", lambda data: enum_value(data, STATES)
                    )
                    or "Unconfirmed"
                )
                value = self._get(
                    node.ono,
                    method,
                    "Sensor reading",
                    lambda count, data: decode_reading(node.class_id, count, data),
                    True,
                )
                if node.status in ("Error", "Above range", "Below range"):
                    node.reading = "Invalid reading"
                else:
                    node.reading = value or "Unavailable"
                if node.class_id == "1.1.2.2.1":
                    node.law = (
                        self._get(
                            node.ono, (5, 1), "Meter law", lambda data: enum_value(data, LAWS)
                        )
                        or ""
                    )
            node.role = self._get(node.ono, (1, 5), "Role", decode_string) or ""
            if report.a7v_controls:
                self.extra_control(node)
            elif sub and (props := properties(node.class_id, node.version)):
                for prop in props:
                    value = self._get(node.ono, prop.method, prop.name, prop.decode, True)
                    if value is not None:
                        # Preserve earlier replies if the next getter is cancelled.
                        if prop.name == "Order":
                            value = "Order " + value
                        node.setting = " · ".join(filter(None, (node.setting, value)))
            elif method := setting_method(node.class_id):
                node.setting = (
                    self._get(
                        node.ono,
                        method,
                        "Actuator setting",
                        lambda count, data: decode_setting(node.class_id, count, data),
                        True,
                    )
                    or ""
                )


def inspect_monitor(speaker, cancel=None, *, simulated=False):
    report = Snapshot("Simulation" if simulated else f"{speaker.ip}:{speaker.port}", simulated)
    report.transport = "demo" if simulated else getattr(speaker, "transport", "udp")
    reader = _Reader(speaker, report, cancel)
    try:
        if reader.identity():
            if report.a7v_controls:
                reader.controls()
            reader.components()
            reader.members()
    except _Limit as e:
        report.notices.append(str(e))
        if report.objects:
            report.enumeration = "Partial"
    if report.profile and not simulated:
        report.firmware_check = firmware_check(report.profile, report.fields)
    return report
