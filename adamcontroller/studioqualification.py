"""Stopped Studio review, redacted evidence and qualification handoff.

This module has no Qt, socket, audio, MIDI or monitor dependency.  It stores only
anonymous review state beside a Studio file; the Studio and source evidence remain
unchanged.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import timezone
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import __version__
from .presets import _checksum
from .qualification import BY_CODE
from .studio import Studio

PROGRESS_FORMAT = "adamaudio-controller/studio-workflow-progress"
BUNDLE_FORMAT = "adamaudio-controller/studio-qualification-bundle"
MAX_BYTES = 512 * 1024
MAX_EVIDENCE = 64
REVIEWS = ("reviewed", "attention")


@dataclass(frozen=True)
class Stage:
    key: str
    title: str
    detail: str


STAGES = (
    Stage("target", "Confirm the target", "Review the anonymous model and slot summary."),
    Stage("topology", "Review topology", "Check rooms, pairs, groups and subwoofer roles."),
    Stage("checkpoint", "Check recovery", "Review Studio backups and verify a stopped round trip."),
    Stage("calibration", "Rehearse calibration", "Review balance and calibration history offline."),
    Stage("project", "Review the Studio project", "Check scenes, cues and restoration on a copy."),
    Stage("routes", "Review automation routes", "Keep every local service stopped until selected."),
    Stage(
        "qualification",
        "Prepare qualification",
        "Cross-reference the field plan and bench log without passing hardware.",
    ),
)
STAGE_KEYS = tuple(stage.key for stage in STAGES)


FIELD_CHECKS = (
    ("A01", "Desktop search", ("H01",)),
    ("A02", "CLI search", ("H01",)),
    ("A03", "Selected Ethernet adapter", ("H01",)),
    ("A04", "Direct read-only fallback", ("H01",)),
    ("A05", "Confirm cabinet identities privately", ("H01",)),
    ("A06", "Reverse order and verify identities", ("H02",)),
    ("A07", "Sustained read-only session", ("H05", "H06")),
    ("A08", "Spaced read-only reconnects", ("H05", "H20")),
    ("A09", "Left front brightness", ("H09",)),
    ("A10", "Rear LEDs", ("H10",)),
    ("A11", "Alternate colour", ("H10",)),
    ("A12", "Approved half-step flashes", ("H12",)),
    ("A13", "Voicing", ("H14",)),
    ("A14", "Bass", ("H15",)),
    ("A15", "Desk", ("H15",)),
    ("A16", "Presence", ("H15", "H16")),
    ("A17", "Treble", ("H15", "H16")),
    ("A18", "Idle Right link loss", ("H19",)),
    ("A19", "Independent Left operation", ("H16", "H22")),
    ("A20", "Paired reconnect with editing locked", ("H20", "H23")),
    ("A21", "Left original vs final", ("H26",)),
    ("A22", "Right original vs final", ("H26",)),
)


def crosswalk():
    """Return shared topics.  The two check systems deliberately retain separate results."""
    return tuple(
        {
            "field": code,
            "field_check": title,
            "bench": list(bench),
            "bench_checks": [BY_CODE[item].title for item in bench],
            "relationship": "Shared topic only; results remain independent.",
        }
        for code, title, bench in FIELD_CHECKS
    )


def _target(studio, target_id):
    pairs = studio.targets(target_id)
    if any(room.id == target_id for room in studio.rooms):
        kind = "room"
    elif any(group.id == target_id for group in studio.groups):
        kind = "group"
    else:
        kind = "pair"
    return {
        "kind": kind,
        "pair_count": len(pairs),
        "channel_count": 2 * len(pairs),
        "models": [pair.model for pair in pairs],
    }


def workflow_digest(studio, target_id):
    """Bind progress to both the complete Studio state and the selected target."""
    studio.targets(target_id)  # Validate before including the opaque identifier in a digest.
    return _checksum({"studio": studio.document(), "target": target_id})


def progress_path(studio_path):
    path = Path(studio_path)
    return path.with_name(path.name + ".workflow.json")


def empty_progress(studio, target_id):
    return {
        "format": PROGRESS_FORMAT,
        "schema": 1,
        "version": __version__,
        "digest": workflow_digest(studio, target_id),
        "reviews": {},
        "recovery_verified": False,
        "evidence": [],
    }


def _evidence_entry(entry):
    if type(entry) is not dict or set(entry) != {
        "slot",
        "model",
        "simulated",
        "captured_utc",
        "partial",
        "transport",
        "reads_ok",
        "reads_total",
        "digest",
    }:
        raise ValueError("Invalid redacted evidence ledger.")
    if (
        type(entry["slot"]) is not int
        or not 1 <= entry["slot"] <= MAX_EVIDENCE
        or type(entry["model"]) is not str
        or not 1 <= len(entry["model"]) <= 32
        or not entry["model"].isprintable()
        or type(entry["simulated"]) is not bool
        or type(entry["partial"]) is not bool
        or entry["transport"] not in ("demo", "udp", "tcp")
        or type(entry["reads_ok"]) is not int
        or type(entry["reads_total"]) is not int
        or not 0 <= entry["reads_ok"] <= entry["reads_total"] <= 100_000
        or not re.fullmatch(r"[a-f0-9]{64}", entry["digest"])
        or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", entry["captured_utc"])
    ):
        raise ValueError("Invalid redacted evidence ledger.")


def validate_progress(progress):
    if type(progress) is not dict or set(progress) != {
        "format",
        "schema",
        "version",
        "digest",
        "reviews",
        "recovery_verified",
        "evidence",
    }:
        raise ValueError("Invalid Studio workflow progress.")
    if (
        progress["format"] != PROGRESS_FORMAT
        or progress["schema"] != 1
        or type(progress["version"]) is not str
        or not re.fullmatch(r"[a-f0-9]{64}", progress["digest"])
        or type(progress["reviews"]) is not dict
        or any(k not in STAGE_KEYS or v not in REVIEWS for k, v in progress["reviews"].items())
        or type(progress["recovery_verified"]) is not bool
        or type(progress["evidence"]) is not list
        or len(progress["evidence"]) > MAX_EVIDENCE
    ):
        raise ValueError("Invalid Studio workflow progress.")
    for entry in progress["evidence"]:
        _evidence_entry(entry)
    if len({entry["slot"] for entry in progress["evidence"]}) != len(progress["evidence"]):
        raise ValueError("Duplicate anonymous evidence slot.")
    return progress


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate fields in Studio workflow progress.")
    return result


def load_progress(path, studio, target_id):
    """Return (current progress, status).  Bad or stale data never changes Studio."""
    current = empty_progress(studio, target_id)
    path = Path(path)
    if not path.exists():
        return current, "new"
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError
        wrapper = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        if type(wrapper) is not dict or set(wrapper) != {"progress", "checksum"}:
            raise ValueError
        progress = validate_progress(wrapper["progress"])
        if wrapper["checksum"] != _checksum(progress):
            raise ValueError
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError, OverflowError):
        return current, "corrupt"
    if progress["digest"] != current["digest"]:
        return current, "stale"
    return progress, "resumed"


def _atomic(path, payload):
    path = Path(path)
    if path.exists() and (path.is_symlink() or not path.is_file()):
        raise ValueError("Choose local workflow storage without links.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile("wb", dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    except OSError as exc:
        raise ValueError("Could not save Studio workflow progress.") from exc
    finally:
        if temp is not None:
            try:
                temp.unlink()
            except FileNotFoundError:
                pass


def save_progress(path, progress):
    progress = validate_progress(progress)
    wrapper = {"progress": progress, "checksum": _checksum(progress)}
    payload = (json.dumps(wrapper, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if len(payload) > MAX_BYTES:
        raise ValueError("Studio workflow progress is too large.")
    _atomic(path, payload)


def summarize_evidence(entries):
    """Copy typed Explorer facts without serials, names, paths, addresses or tokens."""
    result = []
    for slot, evidence in enumerate(entries, 1):
        reads = [value for (section, _), value in evidence.values.items() if section == "Reads"]
        safe_values = [
            [section, name, value]
            for (section, name), value in sorted(evidence.values.items())
            if section in ("Firmware", "Capabilities", "Settings", "Reads")
        ]
        captured = evidence.captured.astimezone(timezone.utc).replace(microsecond=0)
        entry = {
            "slot": slot,
            "model": evidence.model,
            "simulated": evidence.simulated,
            "captured_utc": captured.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "partial": evidence.partial,
            "transport": evidence.transport,
            "reads_ok": reads.count("OK"),
            "reads_total": len(reads),
            "digest": hashlib.sha256(
                json.dumps(safe_values, sort_keys=True, ensure_ascii=True).encode("utf-8")
            ).hexdigest(),
        }
        _evidence_entry(entry)
        result.append(entry)
    if len(result) > MAX_EVIDENCE:
        raise ValueError("Keep at most 64 anonymous evidence entries.")
    return result


def recovery_round_trip(studio):
    """Verify decode and equality on an independent copy, without saving or running services."""
    document = studio.document()
    return Studio._decode(document).document() == document


def build_bundle(studio, target_id, progress):
    progress = validate_progress(progress)
    digest = workflow_digest(studio, target_id)
    if progress["digest"] != digest:
        raise ValueError("The Studio or target changed. Review the workflow again.")
    if progress["reviews"] != {key: "reviewed" for key in STAGE_KEYS}:
        raise ValueError("Mark every Studio stage reviewed before export.")
    if not progress["recovery_verified"] or not recovery_round_trip(studio):
        raise ValueError("Verify stopped recovery before export.")
    report = {
        "format": BUNDLE_FORMAT,
        "schema": 1,
        "version": __version__,
        "source": "Studio Demo software review",
        "target": _target(studio, target_id),
        "stages": [{"id": key, "review": "reviewed"} for key in STAGE_KEYS],
        "evidence": list(progress["evidence"]),
        "crosswalk": list(crosswalk()),
        "scope": {
            "hardware": "NOT RUN",
            "acoustics": "NOT RUN",
            "microphone": "NOT RUN",
            "playback": "NOT RUN",
            "phone": "NOT RUN",
            "qualification": "Preparation only; this bundle cannot qualify a device.",
        },
    }
    report["checksum"] = _checksum(report)
    return report


def _checked_bundle(report):
    if type(report) is not dict or "checksum" not in report:
        raise ValueError("Choose a verified Studio qualification bundle.")
    unsigned = dict(report)
    checksum = unsigned.pop("checksum")
    if checksum != _checksum(unsigned):
        raise ValueError("The Studio qualification bundle changed.")
    return report


def bundle_html(report):
    report = _checked_bundle(report)
    target = report["target"]
    stages = "".join(
        f"<tr><td>{escape(row['id'])}</td><td>{escape(row['review'])}</td></tr>"
        for row in report["stages"]
    )
    evidence = "".join(
        f"<tr><td>{row['slot']}</td><td>{escape(row['model'])}</td>"
        f"<td>{escape(row['captured_utc'])}</td><td>{row['reads_ok']} / {row['reads_total']}</td></tr>"
        for row in report["evidence"]
    ) or "<tr><td colspan=4>No evidence recorded</td></tr>"
    checks = "".join(
        f"<tr><td>{row['field']}</td><td>{escape(row['field_check'])}</td>"
        f"<td>{escape(', '.join(row['bench']))}</td><td>NOT RUN</td></tr>"
        for row in report["crosswalk"]
    )
    return (
        "<!doctype html><html lang=en><meta charset=utf-8><title>Studio qualification bundle</title>"
        "<style>body{font:15px system-ui;max-width:1100px;margin:2em auto;color:#17202a}"
        "table{border-collapse:collapse;width:100%;margin:1em 0}th,td{padding:.5em;"
        "text-align:left;border:1px solid #9aa5b1}th{background:#e8f1ef}</style>"
        f"<h1>ADAM Controller {escape(report['version'])} · Studio software review</h1>"
        f"<p>{escape(target['kind'].title())} · {target['pair_count']} pair(s) · "
        f"{target['channel_count']} channels · {escape(', '.join(target['models']))}</p>"
        "<p><strong>Hardware, acoustics, microphone, playback and phone: NOT RUN.</strong> "
        "This preparation bundle cannot qualify a device.</p>"
        f"<h2>Review</h2><table><tr><th>Stage</th><th>State</th></tr>{stages}</table>"
        f"<h2>Redacted evidence</h2><table><tr><th>Slot</th><th>Model</th><th>Captured UTC</th>"
        f"<th>Reads</th></tr>{evidence}</table>"
        f"<h2>Field / bench crosswalk</h2><table><tr><th>Field</th><th>Check</th>"
        f"<th>Related bench cases</th><th>Field result</th></tr>{checks}</table>"
        f"<p>SHA-256 {escape(report['checksum'])}</p></html>"
    )


def save_bundle(path, report, *, html=False):
    report = _checked_bundle(report)
    text = bundle_html(report) if html else json.dumps(report, indent=2, sort_keys=True)
    payload = (text.rstrip("\n") + "\n").encode("utf-8")
    if len(payload) > MAX_BYTES:
        raise ValueError("Studio qualification bundle is too large.")
    try:
        with Path(path).open("xb") as stream:
            stream.write(payload)
    except FileExistsError:
        raise ValueError("Choose a new filename. Existing files are protected.") from None
    except OSError:
        raise ValueError("Could not save the bundle. Choose another local folder.") from None
