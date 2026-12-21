"""Read-only survey guidance. Derive everything from takes and the current Readiness flag."""

import csv
import io
from collections import defaultdict
from dataclasses import dataclass
from html import escape
from pathlib import Path

from . import survey, surveyio

SCOPE = (
    "Guided · Relative dB only. Range is the highest minus lowest level at five positions. "
    "Change is After range minus Before range. A narrower range means more even levels. "
    "Possible peaks and dips mark local shapes shared by at least three positions. "
    "Confirm the same mic, gain, routing, orientation and monitor settings separately. "
    "No SPL, correction or acoustic validation."
)
_CHANGED = "Monitor settings changed. Review Readiness and repeat under matching conditions."
_STAGES = ("before", "after")


@dataclass(frozen=True)
class Advice:
    reason: str
    task: dict | None
    setup: str
    action: str


def setup_name(profile, *, compact=False):
    _, side, origin, processing, rate = profile
    if compact:
        return f"{side} · {origin} · {rate / 1000:g}k · voice {processing}"
    return f"{side} · {origin} · {rate / 1000:g} kHz · processing {processing}"


def _solution(flag):
    if "clipp" in flag.lower():
        return (
            "Clipping",
            "Lower mic gain and repeat Check. Keep the new gain fixed for both stages.",
        )
    if "signal-to-noise" in flag:
        return "Noise", "Reduce background noise and repeat without changing gain."
    if any(word in flag.lower() for word in ("clock", "timing", "marker")):
        return (
            "Timing",
            "Check clock drift and sample rates. Record both markers without interruption.",
        )
    if "processing" in flag:
        return "Processing", "Disable voice processing and start again with the same settings."
    if "microphone check" in flag:
        return "Failed Check", "Get a clean Check before repeating the affected takes."
    return "Gain", "Disable automatic gain and compression, then repeat Check."


def _duplicate_signatures(rows):
    """A relabelled measurement cannot establish a second position, stage or channel."""
    seen = defaultdict(set)
    for take in rows:
        seen[survey._signature(take)].add((survey.profile(take), take["zone"], take["stage"]))
    return {signature for signature, keys in seen.items() if len(keys) > 1}


def _reused_checks(rows):
    """Only the most recent Check for this stage and setup applies to a later take."""
    # Replacing a Check cannot rewrite the provenance of existing measurements.
    repeated = _duplicate_signatures(rows)
    active = {}
    affected = set()
    for row in rows:
        profile = survey.profile(row)
        key = (*profile[1:], row["stage"])
        if row["mode"] == "Check":
            active[key] = survey._signature(row) in repeated
        elif "replaced_by" not in row and active.get(key):
            affected.add((profile, row["zone"], row["stage"]))
    return affected


def _guidance(locations, duplicates, reused, changed):
    if changed:
        yield Advice("Settings changed", None, "Readiness", _CHANGED)
    targets = {
        (p["mode"], p["side"], p["zone"], s)
        for p in locations
        for s in survey.STAGES
        if p[s.lower()]
    }
    profiles = defaultdict(dict)
    for p in locations:
        profiles[survey.profile(p)][p["zone"]] = p
    checks = set()
    for profile, places in profiles.items():
        mode, side, *_ = profile
        setup = setup_name(profile)
        # All five Guided positions constitute the area. Roaming routes are optional.
        zones = survey.GUIDED if mode == "Guided" else places
        for zone in zones:
            place = places.get(zone)
            for s in survey.STAGES:
                stage = s.lower()
                data = place and place[stage]
                task = surveyio.target(mode, side, zone, s)
                if not data:
                    if (mode, side, zone, s) in targets:
                        yield Advice(
                            "Incompatible",
                            task,
                            setup,
                            "A take uses a different source, processing setting or rate. "
                            "Repeat with the setup shown here.",
                        )
                    elif mode != "Check":
                        yield Advice(
                            "Missing", task, setup, "Record this target with the matching setup."
                        )
                    continue
                if data["blocked"]:
                    for reason, action in dict.fromkeys(map(_solution, data["blocked"])):
                        yield Advice(reason, task, setup, action)
                if mode != "Check" and not data["checked"]:
                    key = (setup, s)
                    if key not in checks:
                        checks.add(key)
                        yield Advice(
                            "Check first",
                            surveyio.target("Check", side, stage=s),
                            setup,
                            "Run a clean Check first. It only covers subsequent takes of this setup and stage.",
                        )
                if data["count"] > data["distinct"] or (profile, zone, s) in duplicates:
                    yield Advice(
                        "Duplicate",
                        task,
                        setup,
                        "A take was reused. Record an independent take for each target.",
                    )
                if (profile, zone, s) in reused:
                    yield Advice(
                        "Duplicate",
                        task,
                        setup,
                        "A preceding Check was reused. Run an independent Check and repeat the affected takes.",
                    )
                unstable = [b["hz"] for b in place["bands"] if b[stage]["span_db"] > 1]
                if unstable:
                    yield Advice(
                        "Variable",
                        task,
                        setup,
                        f"Repeats differ by over 1 dB at {unstable[0]:g} Hz "
                        f"({len(unstable)} affected bands). Check position, gain and noise.",
                    )
                if data["unknown"]:
                    yield Advice(
                        "Processing",
                        task,
                        setup,
                        "Processing is unknown. Confirm input settings before comparing.",
                    )
                if data["distinct"] < 2 and mode != "Check":
                    yield Advice(
                        "Insufficient",
                        task,
                        setup,
                        "Capture two independent takes at the same position.",
                    )


def _area_band(profile, places, index, duplicates, changed, reused):
    positions = {}
    hold = None
    indicative = None
    for zone in survey.GUIDED:
        place = places.get(zone)
        band = place and place["bands"][index]
        readings = {key: band[key]["level_db"] if band and band[key] else None for key in _STAGES}
        positions[zone] = readings
        if any((profile, zone, s) in duplicates for s in survey.STAGES):
            hold = "A measurement was reused across targets. See Retakes."
        elif band and band["confidence"] == "Withheld":
            hold = hold or band["note"]
        elif band and band["confidence"] == "Indicative":
            indicative = indicative or band["note"]
    count = sum(None not in r.values() for r in positions.values())
    if count < len(survey.GUIDED):
        hold = hold or "Complete both stages at all five positions with matching settings."
    if reused:
        hold = "A preceding Check was reused across targets. See Retakes."
    if changed:
        hold = _CHANGED
    result = dict(
        hz=float(survey.BANDS[index]),
        positions=positions,
        count=count,
        confidence="Withheld" if hold else "Indicative" if indicative else "Repeatable",
        note=hold or indicative or "All five positions have consistent independent repeats.",
        before=None,
        after=None,
        change=None,
        flags=[],
    )
    if not hold:
        for stage in _STAGES:
            levels = [r[stage] for r in positions.values()]
            result[stage] = max(levels) - min(levels)
        result["change"] = result["after"] - result["before"]
    return result


def _shapes(bands):
    for low, mid, high in zip(bands, bands[1:], bands[2:]):
        if any(b["change"] is None for b in (low, mid, high)):
            continue
        for stage in _STAGES:
            peaks = dips = 0
            for zone in survey.GUIDED:
                a, b, c = [band["positions"][zone][stage] for band in (low, mid, high)]
                peaks += b - max(a, c) >= 3
                dips += min(a, c) - b >= 3
            if peaks >= 3 or dips >= 3:
                shape = "peak" if peaks >= 3 else "dip"
                mid["flags"].append(f"{stage.title()} {shape} ({max(peaks, dips)}/5)")


def analyze(rows, *, changed=False):
    """Keep separate profiles per side, input, processing and sample rate."""
    clean = survey.validate(rows)
    locations = survey.summary(clean)["locations"]
    active = [row for row in clean if "replaced_by" not in row]
    repeated = _duplicate_signatures(active)
    duplicates = {
        (survey.profile(row), row["zone"], row["stage"])
        for row in active
        if survey._signature(row) in repeated
    }
    reused = _reused_checks(clean)
    affected = {profile for profile, _, _ in reused}
    advice = list(_guidance(locations, duplicates, reused, changed))
    priority = {"Settings changed": 0, "Check first": 2, "Insufficient": 3, "Missing": 4}
    advice.sort(key=lambda item: priority.get(item.reason, 1))
    groups = defaultdict(dict)
    for place in locations:
        if place["mode"] == "Guided":
            groups[survey.profile(place)][place["zone"]] = place
    reports = []
    for profile, places in groups.items():
        bands = [
            _area_band(profile, places, i, duplicates, changed, profile in affected)
            for i in range(len(survey.BANDS))
        ]
        _shapes(bands)
        comparable = [b for b in bands if b["change"] is not None]
        narrower = [b for b in comparable if round(b["change"], 1) < 0]
        wider = [b for b in comparable if round(b["change"], 1) > 0]
        reports.append(
            dict(
                profile=profile,
                bands=bands,
                count=len(comparable),
                best=min(narrower, key=lambda b: b["change"], default=None),
                worst=max(wider, key=lambda b: b["change"], default=None),
            )
        )
    return advice, reports


def listening_area(rows, *, changed=False):
    return analyze(rows, changed=changed)[1]


def db(value):
    return "—" if value is None else f"{value:.1f}"


def overview(report):
    def value(b):
        return f"{b['hz']:g} Hz ({b['change']:+.1f} dB)" if b else "—"

    return (
        f"{report['count']}/{len(survey.BANDS)} bands compared  ·  "
        f"Narrowed most {value(report['best'])}  ·  Widened most {value(report['worst'])}"
    )


def _csv(reports):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        (
            "side",
            "source",
            "processing",
            "rate_hz",
            "band_hz",
            "confidence",
            "matched_positions",
            "before_range_db",
            "after_range_db",
            "range_change_db",
            "possible_shapes",
            "zone",
            "before_relative_db",
            "after_relative_db",
            "note",
        )
    )
    for report in reports:
        for band in report["bands"]:
            for zone, readings in band["positions"].items():
                writer.writerow(
                    (
                        *report["profile"][1:],
                        band["hz"],
                        band["confidence"],
                        band["count"],
                        band["before"],
                        band["after"],
                        band["change"],
                        " | ".join(band["flags"]),
                        zone,
                        readings["before"],
                        readings["after"],
                        band["note"],
                    )
                )
    return stream.getvalue()


def _html(reports):
    parts = [
        """<!doctype html><html lang="en"><meta charset="utf-8"><title>Listening area</title>
        <style>body{font:14px sans-serif;color:#172639}table{border-collapse:collapse;width:100%}
        th,td{padding:.35em;text-align:left;border-bottom:1px solid #ccc}
        tr{break-inside:avoid}h2{break-after:avoid}section+section{break-before:page}
        @media print{body{font-size:9pt}@page{size:landscape}}</style>
        <body><h1>Listening area · ADAM Controller</h1>""",
        f"<p>{escape(SCOPE)}</p><p>Positions show Before / After levels. "
        "Raw readings remain visible for troubleshooting when comparisons are withheld.</p>",
    ]
    for report in reports:
        headers = (
            "Hz",
            "Confidence",
            "Paired",
            "Before range",
            "After range",
            "Change",
            "Possible shapes",
            *survey.GUIDED,
            "Evidence",
        )
        parts.append(
            f"<section><h2>{escape(setup_name(report['profile']))}</h2>"
            f"<p>{escape(overview(report))}</p><table><thead><tr>"
            + "".join(f"<th>{escape(h)}</th>" for h in headers)
            + "</tr></thead><tbody>"
        )
        for b in report["bands"]:
            cells = (
                f"{b['hz']:g}",
                b["confidence"],
                f"{b['count']}/5",
                db(b["before"]),
                db(b["after"]),
                db(b["change"]),
                " · ".join(b["flags"]) or "—",
                *(f"{db(r['before'])} / {db(r['after'])}" for r in b["positions"].values()),
                b["note"],
            )
            parts.append("<tr>" + "".join(f"<td>{escape(v)}</td>" for v in cells) + "</tr>")
        parts.append("</tbody></table></section>")
    return "".join(parts) + "</body></html>"


def save_area(path, rows, *, changed=False):
    reports = listening_area(rows, changed=changed)
    if not reports:
        raise ValueError("Add Guided takes to export a listening area.")
    ext = Path(path).suffix.lower()
    if ext not in (".html", ".csv"):
        raise ValueError("Choose a new .html or .csv file.")
    text = _csv(reports) if ext == ".csv" else _html(reports)
    surveyio.write_new(path, ext, text.encode("utf-8"))
