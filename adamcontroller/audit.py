"""Offline comparisons. Project files to typed public values before displaying or exporting."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from . import backup, presets, reports, vendor
from .backplate import demo_defaults
from .explorer import CONTROLS, EXTRA_CONTROLS
from .firmware import build_time
from .models import profile_for
from .oca import class_name
from .subwoofer import properties


@dataclass(frozen=True)
class Row:
    group: str
    item: str
    before: str | None
    after: str | None
    result: str


@dataclass(frozen=True)
class Audit:
    kind: str
    summary: str
    context: str
    rows: tuple[Row, ...]
    simulated: bool

    def save(self, path):
        """A standalone redacted report, never a recall or restore file."""
        doc = {"format": "adamaudio-controller/audit", "schema": 1, **asdict(self)}
        data = json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False)
        doc["sha256"] = hashlib.sha256(data.encode()).hexdigest()
        # Exclusive create also protects the vendor system and input snapshots.
        with Path(path).open("x", encoding="utf-8") as output:
            output.write(json.dumps(doc, sort_keys=True, indent=2) + "\n")


def _read(path, limit):
    def unique(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError
        return obj

    def invalid(_):
        raise ValueError

    with Path(path).open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError("The selected JSON file is too large.")
    try:
        doc = json.loads(data, object_pairs_hook=unique, parse_constant=invalid)
        if not isinstance(doc, dict):
            raise ValueError
        return doc
    except (ValueError, RecursionError):
        raise ValueError("Choose an intact JSON file without duplicate fields.") from None


def load_controller(path):
    """Use the existing complete checksum and settings validation for both formats."""
    doc = _read(path, 16384)
    if doc.get("format") == "adamaudio-controller/backplate":
        return backup.load_backup(path, model=doc.get("model"))
    return presets.load_preset(path)


def compare_profiles(layout, controller, profile, side="Left", *, simulated=False):
    """Controller files contain no serials. Compare by explicit position and model only."""
    if profile not in ("Flat", "Manual") or side not in presets.SIDES:
        raise ValueError("Select a calibration profile and position.")
    if isinstance(controller, backup.Profile):
        positions = {side: dict(controller, model=controller.model, voicing=controller.mode)}
        kind = "panel backup"
    else:
        positions = dict(zip(presets.SIDES, controller.copy().sides))
        kind = "stereo preset"
    rows = []
    for position, saved in positions.items():
        device = layout.devices.get(position)
        model = device.model if device else None
        match = model == saved["model"]
        status = "Same" if match else "Model mismatch" if device else "Position missing"
        rows.append(Row(position, "Model", model, saved["model"], status))
        if not match:
            continue
        ref = device.profiles.get(profile)
        delay = ref.delay if ref else None
        gain = ref.gain if ref else None
        delta = saved["delay"] - delay if delay is not None else None
        status = (
            "Unavailable" if delta is None else "Same" if delta == 0 else f"{delta / 10:+.1f} ms"
        )
        rows.append(
            Row(
                position,
                "Delay",
                None if delay is None else f"{delay / 10:.1f} ms",
                presets.display("delay", saved["delay"]),
                status,
            )
        )
        rows.append(
            Row(
                position,
                "Gain / Ext trim",
                None if gain is None else f"{gain:g} dB",
                presets.display("level", saved["level"]) if "level" in saved else None,
                "Reference only",
            )
        )
        if device.firmware:
            rows.append(Row(position, "Cached build", device.firmware, None, "ADAM Control"))
        for key, title in presets.LABELS.items():
            if key not in ("model", "delay", "level") and saved.get(key) is not None:
                rows.append(
                    Row(position, title, None, presets.display(key, saved[key]), "Controller")
                )
    # Keep both positions and comparable settings visible before the reference-only rows.
    priority = ("Model", "Delay", "Gain / Ext trim", "Voicing", "Cached build")
    rows.sort(key=lambda r: priority.index(r.item) if r.item in priority else len(priority))
    paired = sum(r.item == "Delay" and r.before is not None for r in rows)
    differences = sum(r.item == "Delay" and r.result.endswith(" ms") for r in rows)
    noun = "delay" if len(positions) == 1 else "delays"
    return Audit(
        "profiles",
        f"{profile} vs {kind}  ·  {paired}/{len(positions)} {noun} compared"
        f"  ·  {differences} different",
        "Matched by position and model. Delay difference = controller minus ADAM Control. "
        "Delay requires Ext. Gain and Ext trim are separate. Filters and SoundID are excluded.",
        tuple(rows),
        simulated,
    )


def profile_example():
    devices = {}
    sides = []
    for i, name in enumerate(presets.SIDES):
        devices[name] = vendor.Device(
            name,
            f"DEMO-{i}",
            "",
            {
                "Flat": vendor.Profile(12 if i == 0 else 0, -0.5 if i == 0 else 0.0),
                "Manual": vendor.Profile(8 if i == 0 else 3, -1.0),
            },
        )
        sides.append(
            dict(
                demo_defaults(),
                model="A7V",
                voicing="Ext",
                input="XLR",
                level=-18 + i,
                mute=False,
                delay=8 if i == 0 else 0,
            )
        )
    return (
        vendor.Layout("Example", "stereo", "Flat", devices),
        presets.Preset("Example", tuple(sides)),
    )


@dataclass(frozen=True)
class Evidence:
    model: str
    simulated: bool
    serial: str = field(repr=False)
    captured: datetime
    values: dict
    partial: bool
    transport: str


_ENUMS = {
    "Voicing": ("Ext", "Pure", "UNR"),
    "Mute": ("On", "Off"),
    "Input": ("RCA", "XLR"),
    "Sleep": ("Awake", "Asleep"),
}
_SCALAR = r"-?[0-9]{1,20}(?:\.[0-9]{1,10})?(?:e[+-]?[0-9]{1,3})?"
_ACTUATOR = re.compile(
    rf"Muted|Unmuted|True|False|Inverted|Non-inverted|{_SCALAR} (?:raw|dB|s)"
    rf"(?: \(range {_SCALAR} to {_SCALAR}\))?"
)
_FREQUENCY = re.compile(rf"{_SCALAR} Hz \(range {_SCALAR} to {_SCALAR}\)")
_ORDER = re.compile(r"Order [0-9]{1,5} \(range [0-9]{1,5} to [0-9]{1,5}\)")
_EXTRA = tuple(item[2] for item in EXTRA_CONTROLS.values())
_LIMITS = (*_EXTRA, *(item[0] for item in CONTROLS.values()))
_REPLIES = ("OK", "Unsupported", "Timeout", "Invalid", "Rejected", "Network error", "Undecoded")


def _firmware(fields, model, values):
    build = fields.get("Application firmware")
    identifier = fields.get("Firmware ID")
    if build or identifier:
        if (
            model != "A7V"
            or not re.fullmatch(r"0x[0-9a-fA-F]{8}", identifier or "")
            or build_time(int(identifier, 16)).isoformat(" ") != build
        ):
            raise ValueError("Inconsistent application build date and ID.")
        values["Firmware", "Application build"] = build
        values["Firmware", "Build ID"] = f"0x{int(identifier, 16):08X}"
    components = fields.get("Firmware components")
    if components and components != "Empty list":
        if len(components) > 4096:
            raise ValueError("Oversized firmware component list.")
        for part in components.split(","):
            match = re.fullmatch(r"\s*#([0-9]{1,5})\s+([0-9]{1,10}(?:\.[0-9]{1,10}){2})\s*", part)
            if not match:
                raise ValueError("Invalid firmware component version.")
            number = int(match[1])
            key = ("Firmware", "Bootloader #0" if not number else f"Component #{number}")
            if key in values:
                raise ValueError("Duplicate firmware component.")
            values[key] = match[2]


def _settings(fields, values):
    for name, choices in _ENUMS.items():
        if name in fields:
            if fields[name] not in choices:
                raise ValueError("Invalid monitor setting.")
            values["Settings", name] = fields[name]
    if "Ext trim" in fields:
        if fields["Ext trim"] not in {f"{n / 2:.1f} dB" for n in range(-40, 13)}:
            raise ValueError("Invalid trim.")
        values["Settings", "Ext trim"] = fields["Ext trim"]
    for name in ("Bass", "Desk", "Presence", "Treble"):
        if name in fields:
            if not re.fullmatch(r"Step -?[0-9]{1,3}", fields[name]):
                raise ValueError("Invalid EQ step.")
            values["Settings", name] = fields[name]
    for name in _EXTRA:
        if name in fields:
            match = re.fullmatch(
                r"([0-9]{1,5}) \(raw(?:, [0-9]{1,5} to [0-9]{1,5})?\)", fields[name]
            )
            if not match:
                raise ValueError("Invalid raw control.")
            values["Settings", name] = match[1] + " raw"


def _actuator(obj, number, values):
    """Separate ranges and handle partial Sub PRO filter properties independently."""
    cid = obj["class_id"]
    props = properties(cid, obj["version"])
    for part in obj["setting"].split(" · "):
        name = None
        if props:
            for prop in props:
                if (
                    (prop.choices and part and part in prop.choices)
                    or (prop.name == "Frequency" and _FREQUENCY.fullmatch(part))
                    or (prop.name == "Order" and _ORDER.fullmatch(part))
                ):
                    name = prop.name
                    break
        elif _ACTUATOR.fullmatch(part):
            name = class_name(cid)
        key = ("Settings", f"{number} {name}")
        if not name or key in values:
            raise ValueError("Invalid actuator setting.")
        value, _, limits = part.partition(" (range ")
        if limits:
            values["Capabilities", f"{number} {name} limits"] = limits[:-1]
        values[key] = value


def evidence(doc):
    """Reuse structural Explorer checks, then keep only safe, typed firmware audit facts."""
    reports._values(doc)
    fields = doc["fields"]
    simulated = doc["simulated"]
    profile = profile_for(fields, simulated=simulated)
    if not profile or type(doc.get("redacted")) is not bool:
        raise ValueError("Choose an exported Explorer snapshot of a supported model.")
    serial = fields.get("Serial", "")
    if doc["redacted"] or serial == "[hidden]":
        serial = ""
    if serial and (not serial.isprintable() or serial != serial.strip()):
        raise ValueError("Invalid monitor identity.")
    try:
        captured = datetime.fromisoformat(doc["started"])
        if not captured.tzinfo:
            raise ValueError
    except ValueError:
        raise ValueError("Missing or invalid snapshot date.") from None
    values = {}
    _firmware(fields, profile.model, values)
    _settings(fields, values)
    if "OCA version" in fields:
        if not re.fullmatch(r"[0-9]{1,5}", fields["OCA version"]):
            raise ValueError("Invalid OCA version.")
        values["Capabilities", "OCA version"] = fields["OCA version"]
    for name in _LIMITS:
        values_range = doc.get("raw_limits", {}).get(name)
        if values_range:
            values["Capabilities", f"{name} limits"] = f"{values_range[0]} to {values_range[1]}"
    for obj in doc["objects"]:
        cid = obj["class_id"]
        if not re.fullmatch(r"1(?:\.[0-9]{1,5}){0,63}", cid):
            raise ValueError("Invalid AES70 class.")
        number = f"0x{obj['ono']:08X}"
        values["Capabilities", number] = (
            f"{class_name(cid)} · {cid} v{obj['version']} · parent {obj['parent']}"
        )
        if cid.startswith("1.1.1.") and obj.get("setting"):
            _actuator(obj, number, values)
    for query in doc["requests"]:
        if query["result"] not in _REPLIES or not re.fullmatch(
            r"[0-9]{1,5}\.[0-9]{1,5}", query["method"]
        ):
            raise ValueError("Invalid read outcome.")
        key = ("Reads", f"0x{query['ono']:08X} · {query['method']}")
        # Keep the final result if a read was retried.
        values[key] = query["result"]
    partial = bool(doc.get("notices")) or doc.get("enumeration") not in ("Recursive", "By block")
    transport = doc.get("transport", "demo" if simulated else "udp")
    if transport not in ("demo", "udp", "tcp"):
        raise ValueError("Invalid snapshot transport.")
    return Evidence(profile.model, simulated, serial, captured, values, partial, transport)


def load_evidence(path):
    return evidence(_read(path, 8 * 1024 * 1024))


def compare_firmware(before, after):
    if before.simulated != after.simulated or before.model != after.model:
        raise ValueError("Choose two snapshots of the same model and source type.")
    verified = bool(before.serial and after.serial)
    if verified and before.serial != after.serial:
        raise ValueError("The two monitor serials differ. Check the selected files.")
    if before.captured > after.captured:
        raise ValueError("Before was captured later than After. Swap the files.")
    rows = []
    for key in sorted(before.values.keys() | after.values.keys()):
        a, b = before.values.get(key), after.values.get(key)
        result = (
            "After only"
            if a is None
            else "Before only"
            if b is None
            else "Same"
            if a == b
            else "Changed"
        )
        rows.append(Row(*key, a, b, result))
    rows.sort(
        key=lambda r: (
            r.result == "Same",
            ("Firmware", "Settings", "Capabilities", "Reads").index(r.group),
        )
    )
    build = next((r for r in rows if r.item == "Application build"), None)
    app = "application unconfirmed"
    if build and build.before and build.after:
        app = (
            "same build"
            if build.before == build.after
            else ("later build" if build.before < build.after else "earlier build")
        )
    changed = sum(r.group == "Settings" and r.result == "Changed" for r in rows)
    caps = sum(r.group == "Capabilities" and r.result != "Same" for r in rows)
    identity = (
        "Serials match."
        if verified
        else "Identity unverified. Confirm both files are from the same monitor."
    )
    if before.partial or after.partial:
        identity += " Partial snapshot."
    if before.transport != after.transport:
        identity += " Transports differ. Available readings may vary."
    setting = "setting" if changed == 1 else "settings"
    difference = "difference" if caps == 1 else "differences"
    return Audit(
        "firmware",
        f"{before.model}  ·  {app}  ·  {changed} {setting} changed  ·  {caps} capability {difference}",
        identity
        + " One-sided readings can reflect incomplete scans. Capability differences do not prove write support. Check voicing and trim before playback.",
        tuple(rows),
        before.simulated,
    )


def firmware_example():
    def example(later):
        fields = {
            "Manufacturer": "Simulation",
            "Model": "A7V",
            "Mute": "Off",
            "Input": "XLR",
            "Firmware components": "#0  0.1.9999",
            "OCA version": "1",
            "Firmware ID": "0x12BEC6C0" if later else "0x09CC9701",
            "Application firmware": "2024-10-31 12:27:00" if later else "2022-07-06 09:28:01",
            "Voicing": "Ext" if later else "UNR",
            "Ext trim": "-9.0 dB",
            "Front brightness": "64 (raw)" if later else "128 (raw)",
        }
        objects = [{"ono": 401, "parent": 100, "class_id": "1.1.3", "version": 1}]
        if later:
            objects.append({"ono": 402, "parent": 401, "class_id": "1.1.2.2.1", "version": 1})
        return evidence(
            dict(
                fields=fields,
                objects=objects,
                requests=[],
                simulated=True,
                redacted=True,
                enumeration="Recursive",
                started=f"2026-01-0{1 + later}T12:00:00+00:00",
            )
        )

    return example(False), example(True)
