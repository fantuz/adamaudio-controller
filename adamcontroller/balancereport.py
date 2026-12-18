"""Portable stereo balance results. No source traces, Studio identities or file paths."""

import csv
import io
import json
from html import escape
from pathlib import Path

from .balance import BANDS, BLOCKERS, FORMAT, MAX_SEATS, SEATS, WARNINGS

VALUES = ("gap_db", "predicted_db", "actual_db")
QUALITY = {
    "min_snr_db": ("Minimum SNR", "dB"),
    "peak_dbfs": ("Peak", "dBFS"),
    "max_clock_ppm": ("Clock drift", "ppm"),
    "repeat_span_db": ("Repeat span", "dB"),
}


def extent(seats):
    """Use a symmetric scale shared by all positions, including when filtering."""
    return max(
        [2]
        + [
            int(abs(value)) + 1
            for seat in seats
            for row in (seat, *seat["bands"])
            for key in VALUES
            if (value := row[key]) is not None
        ]
    )


def _csv_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def csv_report(report):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        [
            "seat",
            "repeats",
            "band",
            "low_hz",
            "high_hz",
            "left_minus_right_db",
            "predicted_db",
            "actual_db",
            "left_cut_db",
            "right_cut_db",
            "simulated",
            "corrected",
            "confidence",
            "blocked",
            "warnings",
            *QUALITY,
        ]
    )
    trim = report["suggested_db"] or {}
    for seat in report["seats"]:
        for row in (seat, *seat["bands"]):
            cells = [
                seat["seat"],
                seat["repeats"],
                row.get("name", "Overall"),
                *row.get("hz", ("", "")),
                *(row[k] for k in VALUES),
                trim.get("left"),
                trim.get("right"),
                report["simulated"],
                report["corrected"],
                report["confidence"],
                report["blocked"],
                " | ".join(report["warnings"]),
                *(report.get("quality", {}).get(key) for key in QUALITY),
            ]
            writer.writerow(map(_csv_cell, cells))
    return stream.getvalue()


_STYLE = """
:root { color-scheme:light; font:16px/1.55 system-ui,sans-serif; color:#1a3240; background:#f1f5f8 }
body { max-width:60rem; margin:0 auto; padding:2rem 4% }
h1,h2,p { margin:0 0 .55rem }
h1 { font-size:clamp(1.65rem,6vw,2.4rem); letter-spacing:-.035em }
h2 { font-size:1.1rem }
aside,section { background:white; border-radius:1rem; margin:1rem 0; padding:1rem 1.25rem }
aside { background:#152e3b; color:white }
aside strong { color:#90f3cf }
small { font-size:.88rem; font-weight:400 }
input { accent-color:#126450 }
label { display:inline-block; padding:.35rem .65rem .35rem .15rem; cursor:pointer }
input:checked + label { color:#126450; font-weight:600 }
table { width:100%; min-width:36rem; border-collapse:collapse; text-align:right;
        font-size:.93rem; font-variant-numeric:tabular-nums }
th,td { padding:.5rem; border-top:1px solid #dde5ea }
th:first-child { text-align:left }
tbody th { font-weight:500 }
tbody tr:first-child { background:#f0f5fa; font-weight:600 }
tbody tr:hover { background:#e6f6f0 }
.scroll { overflow-x:auto }
.axis { width:36%; text-align:center }
.scale { display:flex; justify-content:space-between; color:#63717b; font-weight:400 }
.track { position:relative; margin:0 .4rem; height:1.6rem;
         background:linear-gradient(#c8d1d9,#c8d1d9) center / 100% 1px no-repeat }
.track:before { content:''; position:absolute; height:100%; left:50%; border-left:1px solid #718498 }
i { position:absolute; transform:translate(-50%,-50%); width:.66rem; height:.66rem }
.before { color:#904607 }
i.before { top:26%; border-radius:50%; background:currentColor }
.plan { color:#086e5e }
i.plan { top:52%; background:currentColor; transform:translate(-50%,-50%) rotate(45deg) }
.actual { color:#6948aa }
i.actual { top:81%; border:2px solid; box-sizing:border-box; background:white }
@media screen {
#plan:not(:checked) ~ section i.plan, #actual:not(:checked) ~ section i.actual { display:none }
}
@media print { body { padding:0 } section { break-inside:avoid } input,label { display:none }
aside,aside strong { color:black } * { print-color-adjust:exact } }
"""


def _db(value):
    return "—" if value is None else f"{value:+.2f}"


def _row(row, limit):
    name = "Overall"
    if "hz" in row:
        low, high = row["hz"]
        name = f"{row['name']} · {low}–{high} Hz"
    markers = []
    cells = []
    for key, style, title in zip(
        VALUES, ("before", "plan", "actual"), ("Before", "Predicted", "Follow-up")
    ):
        value = row[key]
        if value is not None:
            x = 50 + 50 * value / limit
            markers.append(
                f'<i class="{style}" style="left:{x:.4f}%" title="{title} {_db(value)} dB"></i>'
            )
        cells.append(f'<td class="{style}">{_db(value)}</td>')
    return (
        f'<tr><th scope="row">{escape(name)}</th><td class="axis"><div class="track" '
        f'aria-hidden="true">{"".join(markers)}</div></td>{"".join(cells)}</tr>'
    )


def html_report(report):
    """Use native controls and CSS. No scripts, connections or external files."""
    seats = report["seats"]
    limit = extent(seats)
    trim = report["suggested_db"]
    if report["blocked"]:
        advice = "Trim withheld. " + report["blocked"]
    elif trim and (trim["left"] or trim["right"]):
        side = "left" if trim["left"] else "right"
        advice = f"Suggested {side.title()} trim {_db(trim[side])} dB"
    else:
        advice = "No trim suggested"
    summaries = []
    for title, key in (
        ("Before", "worst_db"),
        ("Predicted", "predicted_worst_db"),
        ("Follow-up", "after_worst_db"),
    ):
        if report[key] is not None:
            summaries.append(f"{title} {report[key]:.2f} dB")
    quality = " · ".join(
        f"{name} {value:.2f} {unit}"
        for key, (name, unit) in QUALITY.items()
        if (value := report.get("quality", {}).get(key)) is not None
    )
    warnings = "".join(f"<p>{escape(item)}</p>" for item in report["warnings"])
    filters = [
        '<input type="radio" name="seat" id="all" checked><label for="all">All seats</label>'
    ]
    rules, sections = [], []
    for i, seat in enumerate(seats):
        title = escape(seat["seat"])
        filters.append(
            f'<input type="radio" name="seat" id="s{i}"><label for="s{i}">{title}</label>'
        )
        rules.append(f"#s{i}:checked ~ section:not(#panel{i}) {{ display:none }}")
        rows = "".join(_row(row, limit) for row in (seat, *seat["bands"]))
        sections.append(f"""
<section id="panel{i}"><h2>{title} <small>· {seat["repeats"]} paired {"take" if seat["repeats"] == 1 else "takes"}</small></h2>
<div class="scroll"><table aria-label="{title} balance in dB">
<thead><tr><th>Band</th><th class="axis"><span class="scale"><span>−{limit}</span>
<span>0</span><span>+{limit}</span></span></th><th class="before">● Before</th>
<th class="plan">◆ Predicted</th><th class="actual">□ Follow-up</th></tr></thead>
<tbody>{rows}</tbody></table></div></section>""")
    toggles = []
    if trim:
        toggles.append(
            '<input type="checkbox" id="plan" checked><label for="plan">◆ Prediction</label>'
        )
    if report["after_worst_db"] is not None:
        toggles.append(
            '<input type="checkbox" id="actual" checked><label for="actual">□ Follow-up</label>'
        )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Stereo balance · ADAM Controller</title>
<style>{_STYLE}@media screen {{ {" ".join(rules)} }}</style></head><body>
<small>ADAM CONTROLLER · {"SIMULATED" if report["simulated"] else "IMPORTED"} · RELATIVE LEVELS</small>
<h1>Stereo balance</h1>
<p>Left minus Right in dB. Positive means Left is louder. Zero means equal levels.</p>
<aside><h2><strong>{escape(advice)}</strong></h2>
<p>Largest absolute gap across all seats · {" · ".join(summaries)}</p>
<p>{escape(report["confidence"])} confidence · Microphone correction {"on" if report["corrected"] else "off"}</p>
<small>{quality}</small>{warnings}</aside>
<p>Choose a seat to inspect the shared trim. Predictions are estimates. Follow-up values come from separate traces.
A dash means unavailable.</p>
{" ".join(filters)}<br>{" ".join(toggles)}
{"".join(sections)}
<small>Offline report · No monitor changes or calibrated SPL readings.</small></body></html>
"""


def _export_text(report, fmt):
    # Reject unrecognised fields even when nested in a row. Future additions
    # to the analysis must be reviewed before they appear in shared exports.
    def numbers(values):
        if not all(v is None or type(v) in (int, float) for v in values):
            raise ValueError

    try:
        if (
            report["format"] != FORMAT
            or report["schema"] != 1
            or report["confidence"] not in ("High", "Moderate", "Low")
            or report["blocked"] not in ("", *BLOCKERS)
            or type(report["warnings"]) is not list
            or any(w not in WARNINGS for w in report["warnings"])
            or not 1 <= len(report["seats"]) <= MAX_SEATS
            or set(report["quality"]) != set(QUALITY)
            or any(type(report[k]) is not bool for k in ("simulated", "corrected"))
        ):
            raise ValueError
        worst = ("worst_db", "predicted_worst_db", "after_worst_db")
        if set(report) != {
            "format",
            "schema",
            "confidence",
            "blocked",
            "warnings",
            "quality",
            "suggested_db",
            "simulated",
            "corrected",
            "seats",
            *worst,
        }:
            raise ValueError
        numbers(report[k] for k in worst)
        numbers(report["quality"].values())
        trim = report["suggested_db"]
        if trim is not None:
            if set(trim) != {"left", "right"}:
                raise ValueError
            numbers(trim.values())
        for seat in report["seats"]:
            if (
                seat["seat"] not in SEATS
                or type(seat["repeats"]) is not int
                or set(seat) != {"seat", "repeats", "bands", *VALUES}
            ):
                raise ValueError
            numbers(seat[k] for k in VALUES)
            for band, (label, low, high) in zip(seat["bands"], BANDS, strict=True):
                if (
                    band["name"] != label
                    or band["hz"] != [low, high]
                    or set(band) != {"name", "hz", *VALUES}
                ):
                    raise ValueError
                numbers(band[k] for k in VALUES)
        text = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
        if fmt == ".html":
            return html_report(report)
        if fmt == ".csv":
            return csv_report(report)
        return text
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
        raise ValueError("Review the stereo measurements before exporting.") from None


def save_report(report, path):
    """Write a fresh file only. Export the analysis, never the enclosing workspace."""
    try:
        path = Path(path)
        fmt = path.suffix.lower()
        if (
            fmt not in (".json", ".csv", ".html")
            or str(path).replace("\\", "/").startswith("//")
            or ":" in path.name
        ):
            raise ValueError("Choose a new local .html, .csv or .json file.")
        text = _export_text(report, fmt)
        with path.open("x", encoding="utf-8", newline="") as stream:
            stream.write(text)
    except FileExistsError:
        raise ValueError("Choose a new filename. Existing files are preserved.") from None
    except OSError:
        raise ValueError("Could not save. Choose a writable local folder.") from None
