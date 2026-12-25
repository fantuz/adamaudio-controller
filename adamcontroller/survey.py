"""Portable room surveys. Preserve take order, but never audio or network identifiers."""

import csv
import hashlib
import io
import json
import math
from html import escape
from numbers import Real
from pathlib import Path

from .roomsession import POSITIONS as GUIDED
from .survey_signal import BANDS, WARNINGS

ZONES = ("Listening area", "Room", "Front left", "Front right", "Rear left", "Rear right")
LOCATIONS = {"Check": ("Seat",), "Guided": GUIDED, "Roaming": ZONES}
STAGES = ("Before", "After")
REFERENCE = {"Guided": GUIDED[0], "Roaming": ZONES[0]}
MAX_ROWS = 120
MAX_BYTES = 1024 * 1024
FORMAT = "adamaudio-controller/survey"
_UNKNOWN = "Voice processing is unknown."
_ACTIVE = "Voice processing is active."
_PROFILE = ("mode", "side", "origin", "processing", "rate")
_FIELDS = {
    *_PROFILE,
    "zone",
    "stage",
    "levels",
    "spread",
    "snr",
    "peak",
    "drift",
    "step_error",
    "warnings",
}
SCOPE = (
    "Relative band levels in dB against the test signal. Change is After minus Before. "
    "Keep the same microphone, gain, routing, orientation and voicing for each comparison. "
    "Areas are operator labels. No coordinates, SPL, delays or corrections are inferred."
)


def take_count(count: int) -> str:
    return f"{count} {'take' if count == 1 else 'takes'}"


def _number(value, low, high):
    if not isinstance(value, Real) or isinstance(value, bool) or not low <= value <= high:
        raise ValueError("Invalid survey measurement.")
    return float(value)


def _vector(values, low, high):
    if not isinstance(values, list) or len(values) != len(BANDS):
        raise ValueError("Expected a full set of survey bands.")
    return [_number(x, low, high) for x in values]


def _validate(row):
    if not isinstance(row, dict) or row.keys() - {"replaced_by"} != _FIELDS:
        raise ValueError("Unexpected survey fields.")
    mode = row["mode"]
    if (
        not isinstance(mode, str)
        or mode not in LOCATIONS
        or row["zone"] not in LOCATIONS[mode]
        or row["side"] not in ("Left", "Right")
        or row["origin"] not in ("Demo", "File", "Phone")
        or row["processing"] not in ("off", "on", "unknown")
        or row["stage"] not in STAGES
        or type(row["rate"]) is not int
        or row["rate"] not in (44100, 48000)
    ):
        raise ValueError("Invalid survey source, position or channel.")
    flags = row["warnings"]
    if (
        not isinstance(flags, list)
        or len(flags) > len(WARNINGS) + 2
        or any(not isinstance(x, str) or x not in (*WARNINGS, _UNKNOWN, _ACTIVE) for x in flags)
        or len(flags) != len(set(flags))
        or (_UNKNOWN in flags and row["processing"] != "unknown")
        or (_ACTIVE in flags and row["processing"] != "on")
    ):
        raise ValueError("Invalid survey warnings.")
    step = row["step_error"]
    spread = _vector(row["spread"], 0, 240)
    if mode != "Roaming" and any(spread):
        raise ValueError("Only a roaming pass can report a spatial spread.")
    if mode == "Guided" and step is not None:
        raise ValueError("A stationary sweep cannot measure a gain step.")
    return dict(
        row,
        levels=_vector(row["levels"], -180, 120),
        spread=spread,
        snr=_number(row["snr"], 6, 180),
        peak=_number(row["peak"], -180, 0),
        drift=_number(row["drift"], -2000.01, 2000.01),
        step_error=None if mode == "Guided" else _number(step, -180, 180),
        warnings=list(flags),
    )


def validate(rows):
    """Validate and detach the entire replacement before changing a visible survey."""
    if not isinstance(rows, (list, tuple)) or len(rows) > MAX_ROWS:
        raise ValueError("A survey can hold up to 120 takes.")
    clean = [_validate(r) for r in rows]
    if len({r["origin"] == "Demo" for r in clean}) > 1:
        raise ValueError("Keep simulated and recorded surveys separate.")
    for number, row in enumerate(clean, 1):
        if "replaced_by" in row:
            _check_replacement(clean, number, row["replaced_by"])
    return clean


def profile(row):
    return tuple(row[k] for k in _PROFILE)


def blockers(row):
    """Recheck numeric limits even when a source omits a warning."""
    flags = [x for x in row["warnings"] if x != _UNKNOWN]
    if row["processing"] == "on":
        flags.append(_ACTIVE)
    if row["snr"] < 20:
        flags.append("Low signal-to-noise ratio.")
    if row["peak"] >= 20 * math.log10(0.999):
        flags.append("Clipping risk.")
    if abs(row["drift"]) > 500:
        flags.append("Unstable timing.")
    if abs(row["step_error"] or 0) > 0.5:
        flags.append("Unreliable gain step.")
    return list(dict.fromkeys(flags))


def _signature(row):
    # A copied take cannot corroborate itself even if its label or flags change.
    return (
        tuple(row["levels"]),
        tuple(row["spread"]),
        row["snr"],
        row["peak"],
        row["drift"],
        row["step_error"],
    )


def _signatures(takes):
    return {_signature(t) for t, _ in takes}


def _check_replacement(rows, old, new):
    """Take numbers are one-based and always refer to the original capture order."""
    if type(old) is not int or type(new) is not int or not 1 <= old < new <= len(rows):
        raise ValueError("Choose a later take from this survey.")
    source, candidate = rows[old - 1], rows[new - 1]
    if any(source[k] != candidate[k] for k in (*_PROFILE, "zone", "stage")):
        raise ValueError("Match the target, source, rate and processing.")
    if "replaced_by" in candidate or any(
        r.get("replaced_by") in (old, new) for i, r in enumerate(rows, 1) if i != old
    ):
        raise ValueError("Undo the existing replacement first.")
    if blockers(candidate):
        raise ValueError("Choose a clean replacement take.")
    if any(_signature(t) == _signature(candidate) for t in rows[: new - 1]):
        raise ValueError("Choose a new measurement, not a copy of an earlier take.")
    if candidate["mode"] != "Check":
        for earlier in reversed(rows[: new - 1]):
            if earlier["mode"] == "Check" and all(
                earlier[k] == candidate[k]
                for k in ("side", "stage", "origin", "rate", "processing")
            ):
                if not blockers(earlier):
                    return
                break
        raise ValueError("Run a clean Check before recording a replacement for this setup.")


def choose_replacement(rows, old, new):
    """Return a detached history. Passing None restores the original to the analysis."""
    clean = validate(rows)
    if type(old) is not int or not 1 <= old <= len(clean):
        raise ValueError("Choose a take in this survey.")
    if new is None:
        clean[old - 1].pop("replaced_by", None)
    else:
        _check_replacement(clean, old, new)
        clean[old - 1]["replaced_by"] = new
    return clean


def replacement_choices(rows, old):
    """Eligible later captures for one original in an already validated survey."""
    for number in range(old + 1, len(rows) + 1):
        try:
            _check_replacement(rows, old, number)
        except ValueError:
            continue
        yield number


def _stage(takes):
    """A Check applies only to subsequent takes of the same setup and stage."""
    if not takes:
        return None
    distinct = {_signature(take): take for take, _ in takes}
    flags = []
    checked = True
    for take, check in takes:
        flags.extend(blockers(take))
        if check is False:
            flags.append("Failed microphone check.")
        checked &= check is True
    return dict(
        count=len(takes),
        distinct=len(distinct),
        checked=checked,
        blocked=list(dict.fromkeys(flags)),
        unknown=any(r["processing"] == "unknown" for r, _ in takes),
        levels=[r["levels"] for r in distinct.values()],
        spreads=[r["spread"] for r in distinct.values()],
    )


def _band(stage, i, roam):
    if stage is None:
        return None
    values = [v[i] for v in stage["levels"]]
    # Each distinct pass receives equal weight in power, irrespective of transport time.
    level = 10 * math.log10(sum(10 ** (v / 10) for v in values) / len(values))
    return {
        "level_db": level,
        "span_db": max(values) - min(values),
        "spread_db": max(s[i] for s in stage["spreads"]) if roam else None,
    }


def _compare(stages, duplicate, i, mode):
    a, b = (_band(s, i, mode == "Roaming") for s in stages)
    available = [s for s in stages if s]
    unstable = any(v and v["span_db"] > 1 for v in (a, b))
    # Keep diagnostic readings visible, but never infer a change from a failed check.
    delta = None
    if any(s["blocked"] for s in available):
        quality, note = "Withheld", "Review the flagged take and repeat the microphone check."
    elif duplicate:
        quality, note = (
            "Withheld",
            "Before and After share a take. Record an independent follow-up.",
        )
    elif unstable:
        quality, note = "Withheld", "The band varies by over 1 dB. Repeat this position."
    else:
        if a and b:
            delta = b["level_db"] - a["level_db"]
        if any(s["unknown"] for s in available):
            quality, note = "Indicative", "Voice processing is unknown. Verify the input settings."
        elif not all(s["checked"] for s in available):
            quality, note = "Indicative", "Run Check before measuring this side in each stage."
        elif any(s["distinct"] < 2 for s in available):
            quality, note = "Indicative", "Capture two independent repeats per position and stage."
        elif mode == "Check":
            quality, note = "Repeatable", "Step checks passed. Keep the microphone settings fixed."
        elif not (a and b):
            quality, note = (
                "Repeatable",
                "Record the missing stage at the same position and settings.",
            )
        elif mode == "Roaming":
            quality, note = (
                "Repeatable",
                "Compare the spread on the same route, then verify at the seat.",
            )
        else:
            quality, note = "Repeatable", "Check nearby seats before choosing a placement."
    return dict(
        hz=float(BANDS[i]), before=a, after=b, change_db=delta, confidence=quality, note=note
    )


def _offsets(locations, groups):
    """Compare matching stages only. Never silently substitute the first available point."""
    anchors = {profile(p): p for p in locations if p["zone"] == REFERENCE.get(p["mode"])}
    for place in locations:
        key = profile(place)
        ref = anchors.get(key)
        if not ref or place is ref:
            continue
        place["reference"] = ref["zone"]
        for stage in STAGES:
            name = stage.lower()
            if not place[name] or not ref[name]:
                continue
            shared = _signatures(groups[(*key, place["zone"])][stage]) & _signatures(
                groups[(*key, ref["zone"])][stage]
            )
            for band, base in zip(place["bands"], ref["bands"]):
                confidence = {band["confidence"], base["confidence"]}
                reading = band[name]
                if shared or "Withheld" in confidence:
                    reading.update(offset_db=None, offset_confidence="Withheld")
                else:
                    reading.update(
                        offset_db=reading["level_db"] - base[name]["level_db"],
                        offset_confidence="Indicative"
                        if "Indicative" in confidence
                        else "Repeatable",
                    )


def summary(rows):
    """Group comparable observations. Never pair a phone reading with a file or another route."""
    rows = validate(rows)
    groups, checks = {}, {}
    for row in rows:
        key = profile(row)
        stage = row["stage"]
        check_key = (*key[1:], stage)
        if row["mode"] == "Check":
            checks[check_key] = not blockers(row)
        # A replacement changes which observations are scored, never the Check
        # that actually preceded a measurement at capture time.
        if "replaced_by" in row:
            continue
        at = groups.setdefault((*key, row["zone"]), {"Before": [], "After": []})
        at[stage].append((row, checks.get(check_key)))
    locations = []
    for (*key, zone), pair in groups.items():
        before, after = (pair[stage] for stage in STAGES)
        duplicate = bool(_signatures(before) & _signatures(after))
        stages = (_stage(before), _stage(after))
        bands = [_compare(stages, duplicate, i, key[0]) for i in range(len(BANDS))]
        for s in stages:
            if s:
                del s["levels"], s["spreads"]
        locations.append(
            dict(zip(_PROFILE, key), zone=zone, before=stages[0], after=stages[1], bands=bands)
        )
    _offsets(locations, groups)
    return dict(
        count=len(rows),
        simulated=bool(rows and rows[0]["origin"] == "Demo"),
        scope=SCOPE,
        locations=locations,
    )


def _checksum(rows):
    data = json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def _unique(items):
    data = dict(items)
    if len(data) != len(items):
        raise ValueError("Duplicate fields in survey.")
    return data


def _path(path):
    path = Path(path)
    if str(path).replace("\\", "/").startswith("//") or ":" in path.name:
        raise ValueError("Use a local survey file.")
    return path


def load(path):
    try:
        with _path(path).open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError
        obj = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique)
        if (
            not isinstance(obj, dict)
            or set(obj) != {"format", "schema", "rows", "checksum"}
            or obj["format"] != FORMAT
            or type(obj["schema"]) is not int
            or obj["schema"] not in (1, 2)
        ):
            raise ValueError
        rows = validate(obj["rows"])
        if not rows or _schema(rows) != obj["schema"] or _checksum(rows) != obj["checksum"]:
            raise ValueError
        return rows
    except (ValueError, TypeError, RecursionError, OSError, OverflowError):
        raise ValueError("Cannot open this survey. Check the file format and checksum.") from None


def _schema(rows):
    return 2 if any("replaced_by" in row for row in rows) else 1


def _columns(location, band):
    """Tabular exports share the same comparisons and withheld cells as the map."""
    a, b = band["before"] or {}, band["after"] or {}
    stages = [location[k] or {} for k in ("before", "after")]
    return dict(
        mode=location["mode"],
        side=location["side"],
        zone=location["zone"],
        origin=location["origin"],
        processing=location["processing"],
        sample_rate=location["rate"],
        before_takes=stages[0].get("count", 0),
        after_takes=stages[1].get("count", 0),
        band_hz=band["hz"],
        before_relative_db=a.get("level_db"),
        after_relative_db=b.get("level_db"),
        change_db=band["change_db"],
        before_span_db=a.get("span_db"),
        after_span_db=b.get("span_db"),
        before_spread_db=a.get("spread_db"),
        after_spread_db=b.get("spread_db"),
        reference_zone=location.get("reference"),
        before_offset_db=a.get("offset_db"),
        after_offset_db=b.get("offset_db"),
        before_offset_confidence=a.get("offset_confidence"),
        after_offset_confidence=b.get("offset_confidence"),
        confidence=band["confidence"],
        note=band["note"],
        flags=" | ".join(
            f"{stage} · {issue}"
            for stage, data in zip(STAGES, stages)
            for issue in data.get("blocked", [])
        ),
    )


def _csv(report):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    for place in report["locations"]:
        for band in place["bands"]:
            data = _columns(place, band)
            if not stream.tell():
                writer.writerow(data)
            writer.writerow(data.values())
    return stream.getvalue()


def _fmt(v):
    return "—" if v is None else f"{v:+.1f}"


def _reading(band):
    if not band:
        return "—"
    text = _fmt(band["level_db"])
    if "offset_confidence" in band:
        text += f"<br><small>{_fmt(band['offset_db'])} offset · {band['offset_confidence']}</small>"
    return text


_STYLE = """
body{font:16px/1.45 system-ui,sans-serif;color:#24364b;background:#eff4f9;
 margin:0 auto;padding:2em 4%;max-width:68rem}
section,header{background:white;border-radius:14px;padding:1.2rem;margin-bottom:1rem}
header{background:#172c40;color:#fafcff}header strong{color:#8df2ce}
h1,h2,p{margin:0 0 .5rem}h2{font-size:1.25rem} .scroll{overflow-x:auto}
table{width:100%;text-align:right;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:.4em .55em;border-bottom:1px solid #e2eaf2} th{font-size:.9rem}
th:first-child,td:first-child,td:last-child{text-align:left}
td:last-child{min-width:11rem;font-size:.88rem} td strong{display:block}
td.up{color:#853b04;background:#ffeaca}td.down{color:#155e7f;background:#d6f3fc}
@media print{body{background:white}tr{break-inside:avoid}}
"""


def _html(report, rows):
    origin = "SIMULATED" if report["simulated"] else "RECORDED"
    html = [
        '<!doctype html><html lang="en"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">""",
        f"<title>ADAM Controller · Room survey</title><style>{_STYLE}</style><body>",
        f"<header><strong>{origin} · {take_count(len(rows))}</strong><h1>Room survey</h1>",
        f"<p>{SCOPE}</p></header>",
        "<p>Each band uses the power mean of distinct takes. Span is the repeat range. "
        "Spread is the widest 90th to 10th percentile gap across roaming passes. "
        "Columns are in dB. A dash means unavailable or withheld.</p>",
    ]
    for place in report["locations"]:
        html.append(
            f"<section><h2>{place['mode']} · {place['side']} · {place['zone']}</h2>"
            f"<p>{place['origin']} · {place['rate']} Hz · Voice processing {place['processing']}</p>"
        )
        if "reference" in place:
            html.append(
                f"<p>Offset is this location minus {place['reference']} in the same stage.</p>"
            )
        for stage in STAGES:
            s = place[stage.lower()]
            if s:
                detail = " · ".join(escape(x) for x in s["blocked"])
                html.append(
                    f"<p>{stage} · {take_count(s['count'])} · {s['distinct']} distinct. {detail}</p>"
                )
        html.append(
            '<div class="scroll"><table><thead><tr><th>Hz</th><th>Before</th><th>After</th>'
            "<th>Change</th><th>Span Before / After</th><th>Spread Before / After</th><th>Evidence</th>"
            "</tr></thead><tbody>"
        )
        for band in place["bands"]:
            row = _columns(place, band)
            change = band["change_db"]
            color = "up" if change and change > 0 else "down" if change else ""
            html.append(
                f"<tr><th>{band['hz']:g}</th><td>{_reading(band['before'])}</td>"
                f"<td>{_reading(band['after'])}</td><td class='{color}'>{_fmt(change)}</td>"
                f"<td>{_fmt(row['before_span_db'])} / {_fmt(row['after_span_db'])}</td>"
                f"<td>{_fmt(row['before_spread_db'])} / {_fmt(row['after_spread_db'])}</td>"
                f"<td><strong>{band['confidence']}</strong>{escape(band['note'])}</td></tr>"
            )
        html.append("</tbody></table></div></section>")
    html.append("<section><h2>Capture history</h2><ol>")
    for row in rows:
        step = "—" if row["step_error"] is None else f"{row['step_error']:+z.2f} dB"
        flags = " ".join(escape(s) for s in dict.fromkeys(row["warnings"] + blockers(row)))
        status = f"Replaced by take {row['replaced_by']}. " if "replaced_by" in row else ""
        html.append(
            f"<li>{status}{row['mode']} · {row['stage']} · {row['zone']} · {row['side']} · "
            f"{row['origin']} · {row['rate']} Hz · Voice processing {row['processing']} · "
            f"SNR {row['snr']:.1f} dB · Peak {row['peak']:.1f} dBFS · "
            f"Drift {row['drift']:z.0f} ppm · Step error {step}. {flags}</li>"
        )
    return "\n".join([*html, "</ol></section></body></html>\n"])


def save(path, rows):
    """Write a new local survey, flattened comparison or standalone report."""
    path = _path(path)
    rows = validate(rows)
    if not rows:
        raise ValueError("Record a take before saving.")
    ext = path.suffix.lower()
    if ext == ".json":
        data = dict(format=FORMAT, schema=_schema(rows), rows=rows, checksum=_checksum(rows))
        text = json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n"
        if len(text.encode()) > MAX_BYTES:
            raise ValueError("Survey exceeds 1 MiB.")
    elif ext == ".csv":
        text = _csv(summary(rows))
    elif ext == ".html":
        text = _html(summary(rows), rows)
    else:
        raise ValueError("Choose .json, .csv or .html for a survey.")
    try:
        with path.open("x", encoding="utf-8", newline="") as stream:
            stream.write(text)
    except FileExistsError:
        raise ValueError("Choose a new filename. Existing files are preserved.") from None
    except OSError:
        raise ValueError("Could not save the survey. Check your local folder.") from None
