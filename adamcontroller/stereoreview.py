"""File-only stereo calibration. The CLI and the workbench use the same decisions."""

import json
from dataclasses import dataclass, replace
from html import escape
from pathlib import Path

import numpy as np

from . import __version__
from .response import Curve, corrected_copy, from_takes, load_curves
from .roomsession import read_session

BANDS = ((500, 2000), (200, 2000), (1000, 4000))


@dataclass(frozen=True)
class Pair:
    left: Curve
    right: Curve
    # None means no impulse was available. An empty tuple means none passed the detector.
    arrivals: tuple | None = None
    source: str = "files"

    def __post_init__(self):
        a, b = self.left, self.right
        for curve, side in zip((a, b), ("Left", "Right")):
            if curve.side not in ("", side):
                raise ValueError(f"Select the {side} trace. Check speaker labels and exclude Both.")
            if curve.warnings:
                raise ValueError("Flagged or unstable take. Repeat before recommending a trim.")
        if (a.position, a.tag, a.simulated, a.corrected) != (
            b.position,
            b.tag,
            b.simulated,
            b.corrected,
        ):
            raise ValueError("Use the same position, voicing, simulation and correction status.")
        if self.source not in ("files", "room session", "mic trial", "room example", "reference"):
            raise ValueError("Unknown source.")

    def correct(self, correction):
        return replace(
            self,
            left=corrected_copy(self.left, correction),
            right=corrected_copy(self.right, correction),
        )


def local(path):
    path = Path(path)
    if str(path).startswith(("//", "\\\\")):
        raise ValueError("Use local files.")
    return path


def file_pair(left, right):
    a, b = local(left), local(right)
    try:
        if a.samefile(b):
            raise ValueError("Choose two independent speaker files.")
        curves = []
        for path in (a, b):
            choices = load_curves(path)
            if len(choices) != 1:
                raise ValueError("Use a single trace per file or open a room session.")
            curves.append(choices[0])
    except OSError:
        raise ValueError("Could not open both response files.") from None
    return Pair(*curves)


def early_arrivals(ms, impulse):
    """Pick up to five maxima, relative to the strongest direct arrival."""
    x, y = np.asarray(ms, dtype=float), np.abs(np.asarray(impulse, dtype=float))
    if (
        x.ndim != 1
        or x.size < 4
        or x.shape != y.shape
        or not np.isfinite(x).all()
        or not np.isfinite(y).all()
        or (np.diff(x) <= 0).any()
    ):
        raise ValueError("Invalid impulse samples.")
    direct = int(np.argmax(y))
    if y[direct] <= 0 or abs(x[direct]) > 0.1:
        raise ValueError("Use a direct peak aligned to zero in each channel.")
    lag = x - x[direct]
    strength = y / y[direct]
    usable = (lag >= 1) & (lag <= 50) & (strength >= 0.05)
    peaks = []
    for _ in range(5):
        if not usable.any():
            break
        index = int(np.argmax(np.where(usable, strength, 0)))
        peaks.append((float(lag[index]), float(20 * np.log10(strength[index]))))
        usable &= abs(lag - lag[index]) > 1
    return tuple(sorted(peaks))


def from_room(takes, simulated, source="room session", history=None):
    curves = from_takes(takes, simulated, history=history)
    arrivals = tuple(early_arrivals(t.reading.impulse_ms, t.reading.impulse) for t in takes)
    return Pair(curves[0], curves[1], arrivals, source)


def session_pair(path):
    try:
        session = read_session(local(path))
    except OSError:
        raise ValueError("Could not open the room session.") from None
    ref = session.history[session.selected]
    takes = []
    for side in ("Left", "Right"):
        item = session.latest.get((ref.position, ref.tag, side))
        if item is None:
            raise ValueError("The selected seat and voicing need both Left and Right takes.")
        takes.append(item)
    return from_room(takes, session.simulated, history=session.history)


def room_example():
    from .acoustics import analyze, simulate
    from .roomreport import Take

    takes = [
        Take("Seat", "Ext", -36.0, False, analyze(simulate(side=side), side=side))
        for side in ("Left", "Right")
    ]
    return from_room(takes, True, "room example")


def _sample(curve, hz):
    return np.interp(np.log2(hz), np.log2(curve.hz), curve.db)


def _coverage(curve, low, high):
    if curve.hz[0] > low or curve.hz[-1] < high:
        return False
    start = max(0, curve.hz.searchsorted(low, side="right") - 1)
    end = curve.hz.searchsorted(high, side="left") + 1
    return bool(np.max(np.diff(np.log2(curve.hz[start:end]))) <= 1 / 6 + 1e-8)


def peaks(curve):
    """Screen the LF curve for local maxima with two lower shoulders."""
    if not _coverage(curve, 20, 400):
        return None
    hz = np.geomspace(20, 400, 417)
    levels = _sample(curve, hz)
    options = []
    for i in range(32, len(levels) - 32):
        if levels[i] <= levels[i - 1] or levels[i] < levels[i + 1]:
            continue
        reference = max(np.median(levels[i - 32 : i - 15]), np.median(levels[i + 16 : i + 33]))
        height = levels[i] - reference
        if height >= 3:
            options.append((float(height), float(hz[i])))
    accepted = []
    for height, f in sorted(options, reverse=True):
        if all(abs(np.log2(f / p["hz"])) >= 1 / 6 for p in accepted):
            accepted.append({"hz": round(f, 2), "local_db": round(height, 2)})
            if len(accepted) == 5:
                break
    return accepted


def analyze_pair(pair, band=BANDS[0]):
    if band not in BANDS:
        raise ValueError("Use a supported matching band.")
    a, b = pair.left, pair.right
    if not all(_coverage(c, *band) for c in (a, b)):
        raise ValueError("Both curves must span the band with gaps no wider than 1/6 octave.")
    hz = np.geomspace(*band, 193)
    delta = _sample(a, hz) - _sample(b, hz)
    difference = float(np.median(delta))
    spread = float(np.ptp(np.percentile(delta, [10, 90])))
    # Half-up on the absolute offset. Reject an unsafe correction instead of clipping it.
    cut = float(np.floor(abs(difference) * 2 + 0.5 + 1e-9) / 2)
    reason = ""
    if spread > 6 + 1e-8:
        reason = "Large frequency-dependent mismatch. Review placement and repeat."
    elif abs(difference) > 6 + 1e-8:
        reason = "Mismatch exceeds 6 dB. Check input gain and routing."
    left = -cut if difference > 0 and cut else 0.0
    right = -cut if difference < 0 and cut else 0.0
    return dict(
        source=pair.source,
        simulated=a.simulated,
        corrected=a.corrected,
        common_band_hz=list(band),
        left_minus_right_db=round(difference, 4) or 0.0,
        spread_db=round(spread, 4),
        blocked=reason,
        suggested_db=None if reason else {"left": left, "right": right},
        predicted_residual_db=None if reason else (round(difference + left - right, 4) or 0.0),
        peaks={"left": peaks(a), "right": peaks(b)},
        arrivals=None
        if pair.arrivals is None
        else {
            side: [{"ms": round(t, 3), "relative_db": round(level, 2)} for t, level in values]
            for side, values in zip(("left", "right"), pair.arrivals)
        },
    )


def assessment(pair, band=BANDS[0], before=None):
    result = dict(
        format="adamaudio-controller/stereo-review",
        schema=1,
        version=__version__,
        current=analyze_pair(pair, band),
        before=None,
        comparison=None,
        caution="Offline relative levels only. Verify gain, timing and microphone setup. No live changes.",
    )
    if before:
        a, b = before.left, pair.left
        if (a.simulated, a.corrected, a.position) != (b.simulated, b.corrected, b.position):
            raise ValueError(
                "Before and current must share position, simulation and correction status."
            )
        previous = result["before"] = analyze_pair(before, band)
        current = result["current"]
        result["comparison"] = dict(
            absolute_gap_reduction_db=round(
                abs(previous["left_minus_right_db"]) - abs(current["left_minus_right_db"]), 4
            ),
            voicing_changed=a.tag != b.tag,
        )
    return result


def recommendation(row):
    if row["blocked"]:
        return row["blocked"]
    cuts = row["suggested_db"]
    for side in ("left", "right"):
        if cuts[side] < 0:
            return f"Reduce {side.title()} by {-cuts[side]:.1f} dB"
    return "No half-step needed"


def findings(row):
    for side in ("left", "right"):
        peaks = row["peaks"][side]
        if peaks is None:
            yield side.title(), "Peaks", "Unavailable", "Need 20–400 Hz"
        elif not peaks:
            yield side.title(), "Peaks", "None", "Above threshold"
        else:
            for p in peaks:
                yield side.title(), "Peak", f"{p['hz']:.1f} Hz", f"+{p['local_db']:.1f} dB local"
        if row["arrivals"] is None:
            yield side.title(), "Arrivals", "Unavailable", "No impulse"
        elif not row["arrivals"][side]:
            yield side.title(), "Arrivals", "None", "Above threshold"
        else:
            for echo in row["arrivals"][side]:
                yield (
                    side.title(),
                    "Arrival",
                    f"{echo['ms']:.2f} ms",
                    f"{echo['relative_db']:.1f} dB relative",
                )


def report_text(report):
    return json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def html_report(report):
    sections = []
    for key in ("before", "current"):
        d = report[key]
        if not d:
            continue
        low, high = d["common_band_hz"]
        status = "Simulated" if d["simulated"] else "Imported"
        corrected = "correction marked" if d["corrected"] else "no correction marked"
        rows = "".join(
            "<tr>" + "".join(f"<td>{escape(v)}</td>" for v in values) + "</tr>"
            for values in findings(d)
        )
        sections.append(f"""<h2>{key.title()} · {status} · {escape(d["source"])}</h2>
<p>{low}–{high} Hz · {corrected} · Left minus Right {d["left_minus_right_db"]:+.2f} dB · Spread {d["spread_db"]:.2f} dB</p>
<h3>{escape(recommendation(d))}</h3>
<table><thead><tr><th>Side</th><th>Candidate</th><th>Location</th><th>Level</th></tr></thead>
<tbody>{rows}</tbody></table>""")
    comparison = ""
    if report["comparison"]:
        diff = report["comparison"]["absolute_gap_reduction_db"]
        comparison = f"<p>Reduction in absolute channel gap {diff:+.2f} dB</p>"
        if report["comparison"]["voicing_changed"]:
            comparison += "<p>Voicing tags differ between runs.</p>"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Stereo review</title><style>body{{font:16px/1.5 system-ui;margin:3em auto;max-width:54em;color:#172735}}
h3{{color:#006552}} table{{border-collapse:collapse;width:100%}}
td,th{{padding:.35em;text-align:left;border-bottom:1px solid #ccd7dd}}</style>
<h1>Stereo review · ADAM Controller {escape(report["version"])}</h1>
<p>{escape(report["caution"])}</p>{comparison}{"".join(sections)}
<p>Peaks and secondary arrivals are candidates. A positive gap means Left is louder.
Spread is the 90th minus 10th percentile of the channel difference.</p></html>"""
