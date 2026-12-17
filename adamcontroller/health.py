"""Offline comparison of paired settings with a positional reference and optional evidence."""

import json
from collections import Counter
from dataclasses import asdict, dataclass
from html import escape

from .presets import LABELS, SIDES, display

ALLOW = frozenset(LABELS) - {"model", "input", "mute", "voicing"}
PRIORITY = {"Drift": 0, "Check": 1, "Unknown": 2, "Expected": 3, "Match": 4}


@dataclass(frozen=True)
class Finding:
    status: str
    setting: str
    left: str
    right: str
    reference: str
    advice: str


@dataclass(frozen=True)
class Review:
    source: str
    findings: tuple[Finding, ...]
    note: str

    @property
    def summary(self):
        counts = Counter(r.status for r in self.findings)
        return "    ·    ".join(f"{k}  {counts[k]}" for k in PRIORITY if counts[k])

    def export(self, kind):
        if kind == "json":
            return (
                json.dumps(
                    dict(
                        format="adam-stereo-health-1",
                        source=self.source,
                        note=self.note,
                        findings=[asdict(f) for f in self.findings],
                    ),
                    indent=2,
                )
                + "\n"
            )
        if kind != "html":
            raise ValueError("Choose HTML or JSON.")
        rows = "".join(
            "<tr>" + "".join(f"<td>{escape(text)}</td>" for text in asdict(f).values()) + "</tr>"
            for f in self.findings
        )
        return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Stereo health</title><style>body{{font:15px system-ui;margin:3%;color:#222d39}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #aaa;padding:.5em;text-align:left}}
th{{background:#223044;color:white}}</style><h1>Stereo health · {escape(self.source)}</h1>
<p>{escape(self.summary)}</p><p>{escape(self.note)}</p>
<table><thead><tr><th>Result</th><th>Setting</th><th>Left</th><th>Right</th><th>Reference L / R</th><th>Review</th></tr></thead>
<tbody>{rows}</tbody></table></html>"""


def _setting(key, pair, reference, expected):
    values = [side[key] for side in pair.sides]
    left, right = [display(key, v) for v in values]
    ref = "—"
    if reference:
        ref = " / ".join(display(key, s[key]) for s in reference.sides)

    def row(status, note):
        return Finding(status, LABELS[key], left, right, ref, note)

    if None in values:
        return row("Unknown", "A missing trim is not zero. Capture both trims before comparing.")
    if reference:
        targets = [side[key] for side in reference.sides]
        changes = [
            f"{side} {display(key, a)} → {display(key, b)}"
            for side, a, b in zip(SIDES, values, targets)
            if b is not None and a != b
        ]
        if changes:
            return row("Drift", "Review against the reference. " + "   ·   ".join(changes))
        if None in targets:
            return row("Unknown", "The reference is missing a trim.")
    if values[0] == values[1]:
        return row("Match", "Both sides agree on this setting.")
    if reference or key in expected:
        return row(
            "Expected",
            "Matches the asymmetric reference."
            if reference
            else "Marked intentional for this review.",
        )
    note = {
        "model": "Check that this mixed pair was intended.",
        "input": "Confirm left and right input routing before playback.",
        "voicing": "Check the active voicing on each side before interpreting gain or EQ.",
        "mute": "Check whether a channel was muted intentionally.",
        "level": "Review the stored Ext trims. They do not measure acoustic level.",
        "delay": "Check the intended time alignment before matching delays.",
    }.get(key, "Review this difference or mark it intentional for this pair.")
    return row("Check", note)


def _inventory(pair, snapshots):
    left, right = snapshots
    for side, snapshot in zip(pair.sides, snapshots):
        if snapshot and snapshot.model != side["model"]:
            raise ValueError("Explorer model does not match the preset side.")
    if left and right:
        if left.simulated != right.simulated:
            raise ValueError("Use two simulated or two device snapshots.")
        if left.serial and left.serial == right.serial:
            raise ValueError("Both snapshots identify the same monitor.")

    def lookup(s, key):
        return s.values.get(key) if s else None

    def row(title, key, advice, capability=False):
        a, b = [lookup(s, key) for s in snapshots]
        if a is None or b is None:
            status = "Unknown"
            advice = "Missing evidence. An absent reading does not establish missing support."
        elif capability and (left.partial or right.partial or left.model != right.model):
            status = "Unknown"
            advice = "Incomplete or different model inventories. Do not infer compatibility."
        elif a == b:
            status = "Match"
            advice = "The two saved readings agree."
        else:
            status = "Check"
        return Finding(status, title, a or "—", b or "—", "—", advice)

    yield row(
        "Application build",
        ("Firmware", "Application build"),
        "Check the versions in the official ADAM utility. No firmware changes are made.",
    )
    keys = sorted({k for s in snapshots if s for k in s.values if k[0] == "Capabilities"})
    if not keys:
        yield Finding(
            "Unknown", "Capabilities", "—", "—", "—", "Attach an Explorer export for each side."
        )
    for key in keys:
        yield row(
            key[1],
            key,
            "Review object classes, revisions or limits in Explorer. Different readings do not establish write support.",
            True,
        )


def inspect_pair(pair, reference=None, snapshots=(None, None), expected=(), *, source="Preset"):
    pair = pair.copy()
    if not set(expected) <= ALLOW:
        raise ValueError("Only trim, delay, EQ and LEDs may be marked intentional.")
    if reference:
        reference = reference.copy()
        if any(a["model"] != b["model"] for a, b in zip(pair.sides, reference.sides)):
            raise ValueError("Reference models must match the pair by side.")
    rows = [_setting(k, pair, reference, expected) for k in LABELS]
    rows.extend(_inventory(pair, snapshots))
    note = "Read-only review. Trim is stored in Ext. No settings changed."
    if any(snapshots):
        kind = "Simulated" if any(s and s.simulated for s in snapshots) else "Device"
        note += f" {kind} Explorer files are assigned by side. Identity and capture time are not matched to the preset."
    return Review(source, tuple(sorted(rows, key=lambda r: PRIORITY[r.status])), note)
