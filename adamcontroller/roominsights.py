"""Descriptive room statistics and a printable standalone report. No device controls."""

from dataclasses import dataclass, replace
from html import escape
from itertools import combinations, groupby

import numpy as np

from .roomreport import stereo_advice

BANDS = (
    (40, 100),
    (100, 250),
    (250, 500),
    (500, 2000),
    (2000, 5000),
    (5000, 12000),
    (12000, 20000),
)


def _band_indices(hz, low, high):
    return (hz >= low) & (hz < high if high < 20000 else hz <= high)


def _rms(values):
    return float(np.sqrt(np.mean(values**2)))


def _clear(t):
    m = t.reading
    return (
        not m.warnings
        and m.snr_db >= 20
        and m.peak_dbfs < 20 * np.log10(0.999)
        and abs(m.clock_ppm) <= 500
    )


@dataclass(frozen=True)
class Repeatability:
    count: int
    clean: int
    level_span: float
    arrival_span: float | None
    response_span: float
    status: str


def repeatability(takes):
    """Within one position and setup, screen the spread of all unflagged repeats."""
    group = list(takes)
    if not group or any((t.key, t.setup) != (group[0].key, group[0].setup) for t in group):
        raise ValueError("Choose matching repeats for one side, position and voicing.")
    valid = [t.reading for t in group if _clear(t)]
    level = float(np.ptp([m.level_dbfs for m in valid])) if valid else 0.0
    times = [m.delay_ms for m in valid if m.delay_ms is not None]
    arrival = float(np.ptp(times)) if times else None
    span = 0.0
    if valid:
        use = _band_indices(valid[0].frequency_hz, 50, 10000)
        span = _rms(np.ptp([m.response_db[use] for m in valid], axis=0))
    if not _clear(group[-1]):
        status = "Check latest"
    elif len(valid) < 2:
        status = "Repeat needed"
    elif (
        level > 0.2 + 1e-9
        or (arrival or 0) > 0.2 + 1e-9
        or span > 1.0 + 1e-9
        or len({m.polarity for m in valid}) > 1
    ):
        status = "Unstable"
    else:
        status = "Consistent"
    return Repeatability(len(group), len(valid), level, arrival, span, status)


def screened(take, history):
    """Attach repeat failures to exported copies without editing original session data."""
    check = repeatability(t for t in history if t.key == take.key and t.setup == take.setup)
    if check.status in ("Unstable", "Check latest") and not take.reading.warnings:
        reason = (
            "Unstable repeats. Check mic position, gain and routing before trying EQ."
            if check.status == "Unstable"
            else "Check signal quality and repeat the sweep before trying EQ."
        )
        take = replace(take, reading=replace(take.reading, warnings=(reason,)))
    return take, check


def confidence(simulated, flagged, corrected, clear_takes):
    """Descriptive evidence for a response, never a probability of accuracy."""
    if flagged:
        return "Check", "Inspect the warnings and repeat before planning EQ."
    if simulated:
        return "Demo", "Simulation cannot establish measurement confidence."
    if not clear_takes:
        return "Unknown", "Repeatability is unavailable. Check the source and mic file."
    if clear_takes < 2:
        return "Single", "Repeat at the same mic position and gain to verify the response."
    if not corrected:
        return "Limited", f"{clear_takes} consistent takes. Check microphone coloration."
    return (
        "Repeatable",
        f"{clear_takes} consistent takes with microphone correction. Verify the file and orientation.",
    )


def difference(left, right):
    """Raw right minus left in each band, without level normalization."""
    if (left.reading.side, right.reading.side) != ("Left", "Right") or (
        left.position != right.position
        or left.setup != right.setup
        or not _clear(left)
        or not _clear(right)
    ):
        raise ValueError("Two clear sides with the same setup and position are required.")
    delta = right.reading.response_db - left.reading.response_db
    for low, high in BANDS:
        values = delta[_band_indices(left.reading.frequency_hz, low, high)]
        yield low, high, float(np.mean(values)), _rms(values), float(max(abs(values)))


def variation(takes):
    """RMS across frequency of the per-bin range across distinct positions."""
    latest = {t.position: t for t in takes}
    group = [t for t in latest.values() if _clear(t)]
    if len(group) < 2:
        return
    if len({(t.reading.side, t.setup) for t in group}) > 1:
        raise ValueError("Match speaker and setup before comparing positions.")
    hz = group[0].reading.frequency_hz
    ranges = np.ptp([t.reading.response_db for t in group], axis=0)
    for low, high in BANDS:
        yield low, high, _rms(ranges[_band_indices(hz, low, high)])


def alignment_summary(history, left, right):
    """Display raw differences until repeatability and voicing support advice."""
    a, b = left.reading, right.reading
    if (
        left.position != "Seat"
        or left.setup != right.setup
        or left.position != right.position
        or a.warnings
        or b.warnings
        or a.polarity != b.polarity
        or abs(a.level_dbfs - b.level_dbfs) > 6
        or abs(a.delay_ms - b.delay_ms) > 10
    ):
        return stereo_advice(left, right)
    checks = [repeatability(t for t in history if t.key == x.key).status for x in (left, right)]
    if "Unstable" in checks:
        return "Repeats disagree. Check mic position, routing and input gain before estimating changes."
    if left.tag == "Ext" and all(status == "Consistent" for status in checks):
        return stereo_advice(left, right)
    note = (
        "Repeat both sides before estimating changes."
        if left.tag == "Ext"
        else "Trim and delay estimates require repeated Ext takes."
    )
    return f"Right minus Left   ·   {b.level_dbfs - a.level_dbfs:+.2f} dB   ·   {b.delay_ms - a.delay_ms:+.2f} ms. {note}"


def _rear_advice(group):
    """Rank independent one-step cuts for bands that pass the placement screen."""
    if len(group) < 2 or group[0].tag not in ("Pure", "UNR") or group[0].reading.side == "Both":
        return ""
    if not all(t.corrected for t in group):
        return "<p>Use a calibrated microphone curve before considering rear EQ.</p>"
    eligible = []
    for name, lo, hi, step in (
        ("Bass", 45, 100, 2),
        ("Desk", 100, 250, 2),
        ("Presence", 2000, 5000, 1),
        ("Treble", 5000, 12000, 1.5),
    ):
        excess = []
        for t in group:
            m = t.reading
            mid = np.median(m.response_db[_band_indices(m.frequency_hz, 500, 2000)])
            excess.append(np.median(m.response_db[_band_indices(m.frequency_hz, lo, hi)]) - mid)
        if min(excess) >= 3 and np.ptp(excess) <= 3:
            eligible.append((name, step, excess))
    if not eligible:
        return "<p>No consistent broad excess met the rear EQ screening threshold.</p>"
    # Equal weight per qualifying band and per position. At most 15 combinations.
    excess_db = np.array([levels for _, _, levels in eligible])
    before = _rms(excess_db)
    ranked = []
    for size in range(1, len(eligible) + 1):
        for indices in combinations(range(len(eligible)), size):
            estimate = excess_db.copy()
            cuts = []
            for i in indices:
                name, step, _ = eligible[i]
                estimate[i] -= step
                cuts.append(f"{name} step −{step:g} dB")
            ranked.append((_rms(estimate), size, " + ".join(cuts)))
    ranked.sort()
    shortlist = ranked[:3]
    if not any(size == 1 for _, size, _ in shortlist):
        shortlist.append(next(item for item in ranked if item[1] == 1))
    rows = [
        (cuts, f"{before:.2f}", f"{after:.2f}", f"{before - after:.2f}")
        for after, _, cuts in shortlist
    ]
    return (
        "<h3>A7V rear EQ · estimated RMS excess</h3>"
        "<p>Lowest estimated excess first, including the best single change. Each qualifying "
        "band stays at least 3 dB above the midrange across positions. The estimate subtracts "
        "one nominal step per band and ignores filter overlap and room interactions.</p>"
        + _table(("Possible cuts", "Before dB", "Estimated dB", "Reduction dB"), rows)
        + "<p>Check the current rear settings and available steps. Try one change at a time "
        "and remeasure. The actual response may differ.</p>"
    )


def _table(header, rows):
    cells = "".join(f"<th>{escape(name)}</th>" for name in header)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows
    )
    return f'<table width="100%" cellspacing="0" cellpadding="5"><thead><tr>{cells}</tr></thead><tbody>{body}</tbody></table>'


def _ms(value):
    return "—" if value is None else f"{value:.2f}"


def _chart(pair):
    """Print-friendly log plot of the latest matching responses, in measured dB."""
    colors = {"Left": "#006a63", "Right": "#a74a12", "Both": "#674ab2"}
    low = min(float(t.reading.response_db.min()) for t in pair.values())
    high = max(float(t.reading.response_db.max()) for t in pair.values())
    step = max(2, int(np.ceil((high - low + 1) / 4)))
    mid = round((high + low) / 2)

    def x(hz):
        return 54 + 696 * np.log10(hz / 20) / 3

    def y(db):
        return 100 - 36 * (db - mid) / step

    svg = [
        '<svg viewBox="0 0 780 216" width="100%" role="img" aria-label="Frequency response in relative dB" font-size="12">'
    ]
    for db in range(mid - 2 * step, mid + 2 * step + 1, step):
        svg.append(
            f'<path d="M54 {y(db)} H750" stroke="#d4dfe0"/><text x="45" y="{y(db) + 4}" text-anchor="end">{db}</text>'
        )
    for f in (20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000):
        svg.append(
            f'<path d="M{x(f)} 28 V172" stroke="#d4dfe0"/><text x="{x(f)}" y="195" text-anchor="middle">{f}</text>'
        )
    for i, (side, t) in enumerate(pair.items()):
        m = t.reading
        points = " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(x(m.frequency_hz), y(m.response_db)))
        name = side + (" (check)" if m.warnings else "")
        svg.append(f'<text x="{54 + i * 125}" y="16" fill="{colors[side]}">{name}</text>')
        svg.append(
            f'<polyline fill="none" stroke="{colors[side]}" stroke-width="1.6" points="{points}"/>'
        )
    return "".join(svg) + "</svg>"


def _analysis(group, charts, simulated):
    latest = {t.key: t for t in group}
    checks = {key: repeatability(t for t in group if t.key == key) for key in latest}
    rows = []
    for (position, _, side), s in checks.items():
        rows.append(
            (
                position,
                side,
                f"{s.clean}/{s.count}",
                s.status,
                confidence(
                    simulated, s.status in ("Unstable", "Check latest"), group[0].corrected, s.clean
                )[0],
                f"{s.level_span:.2f}" if s.clean >= 2 else "—",
                _ms(s.arrival_span) if s.clean >= 2 else "—",
                f"{s.response_span:.2f}" if s.clean >= 2 else "—",
            )
        )
    out = [
        "<h3>Repeatability</h3>",
        _table(
            (
                "Position",
                "Side",
                "Clear",
                "Check",
                "Confidence",
                "Level Δ dB",
                "Time Δ ms",
                "Curve Δ dB",
            ),
            rows,
        ),
    ]
    for side in ("Left", "Right", "Both"):
        positions = [t for t in latest.values() if t.reading.side == side and _clear(t)]
        spread = list(variation(positions))
        if not spread:
            continue
        out.append(f"<h3>{side} · variation across {len(positions)} positions</h3>")
        out.append(
            _table([f"{lo}–{hi}" for lo, hi, _ in spread], [[f"{v:.2f}" for _, _, v in spread]])
        )
        out.append("<p>Band in Hz above, RMS position range in dB below.</p>")
        if all(checks[t.key].status == "Consistent" for t in positions):
            out.append(_rear_advice(positions))
    for position in dict.fromkeys(t.position for t in group):
        pair = {t.reading.side: t for t in latest.values() if t.position == position}
        if charts:
            out.append(f"<h3>{escape(position)} · relative dB / Hz</h3>" + _chart(pair))
        if not pair.keys() >= {"Left", "Right"}:
            continue
        a, b = pair["Left"], pair["Right"]
        out.append(f"<h3>{escape(position)} · Right minus Left</h3>")
        if not _clear(a) or not _clear(b):
            out.append("<p>Repeat the flagged side before comparing.</p>")
            continue
        rows = [
            (f"{lo}–{hi}", f"{mean:+.2f}", f"{rms:.2f}", f"{peak:.2f}")
            for lo, hi, mean, rms, peak in difference(a, b)
        ]
        out.append(_table(("Band Hz", "Mean dB", "RMS dB", "Peak |Δ| dB"), rows))
        if position != "Seat":
            continue
        if not all(checks[t.key].status == "Consistent" for t in (a, b)):
            out.append("<p>Repeat both sides at the seat before estimating trim or delay.</p>")
            continue
        if a.tag != "Ext":
            out.append(
                "<p>Check level and arrival at the seat. Trim and delay estimates require the Ext tag.</p>"
            )
            continue
        out.append(f"<p>{escape(stereo_advice(a, b))}</p>")
        x, y = a.reading, b.reading
        dt = y.delay_ms - x.delay_ms
        if (
            x.polarity == y.polarity
            and abs(x.level_dbfs - y.level_dbfs) <= 6
            and 0.1 <= abs(dt) <= 10
        ):
            early = "Left" if dt > 0 else "Right"
            out.append(
                f"<p>Estimated extra delay on {early} is {abs(dt):.1f} ms. Include existing delay when checking available headroom. Repeat both sides afterward.</p>"
            )
    return "".join(out)


def html_report(history, simulated, *, charts=True):
    """A portable, script-free report covering every repeat and matching setup."""
    history = list(history)
    title = "Room analysis · " + ("SIMULATION" if simulated else "Microphone")
    sections = [
        '<!doctype html><html><head><meta charset="utf-8"><title>' + title + "</title>",
        """<style>
        body{font-family:Arial,sans-serif;color:#1b3142;margin:24px auto;max-width:960px}
        h1,h2,h3{color:#136658} h2{border-top:2px solid #afd9d1;padding-top:14px}
        table{border-collapse:collapse;font-size:13px} th,td{text-align:left;border-bottom:1px solid #ccd9db}
        th{background:#e6f1f0} p{line-height:1.4} tr{break-inside:avoid} h2,h3{break-after:avoid}
        svg{break-inside:avoid} @media print{body{margin:0}table{font-size:10px}}
        </style></head><body>""",
        f"<h1>{title}</h1><p>{len(history)} sweeps · Estimates only. No monitor settings changed.</p>",
        "<p>Repeated simulations are deterministic and cannot validate physical measurements.</p>"
        if simulated
        else "",
        "<p>Consistent requires two clear sweeps or more, matching polarity, level and arrival ranges up to 0.20 dB and 0.20 ms, and RMS response range up to 1 dB across 50 Hz–10 kHz. These are screening limits. Combined sweeps omit arrival. Flagged takes are excluded from calculations.</p>",
        "<p>Position and stereo tables use the latest take in each slot, without level matching. Larger position differences suggest checking placement. Keep the mic still for repeat tests.</p>",
    ]
    for (tag, rate, level, corrected), group in groupby(
        sorted(history, key=lambda t: t.setup), key=lambda t: t.setup
    ):
        mic = "corrected" if corrected else "uncorrected"
        sections.append(f"<h2>{escape(tag)} · {rate} Hz · {level:g} dBFS · {mic} mic</h2>")
        sections.append(_analysis(list(group), charts, simulated))
    sections.append(
        "<h2>All takes · oldest first</h2><p>Levels are raw mic RMS in dBFS. Arrival is relative to the left cue. Echo is the strongest secondary peak. Drift is measured between reference chirps.</p>"
    )
    rows = []
    for i, t in enumerate(history, 1):
        m = t.reading
        echo = max(m.reflections, key=lambda p: p[1], default=None)
        rows.append(
            (
                i,
                t.captured_at[:19].replace("T", " ") or "—",
                t.tag,
                t.position,
                m.side,
                f"{m.level_dbfs:.2f}",
                f"{m.snr_db:.1f}",
                _ms(m.delay_ms),
                _ms(echo[0]) if echo else "—",
                f"{m.clock_ppm:+.0f}",
                " ".join(m.warnings) or "Clear",
            )
        )
    sections.append(
        _table(
            (
                "#",
                "UTC",
                "Tag",
                "Position",
                "Side",
                "RMS",
                "SNR",
                "ms",
                "Echo ms",
                "ppm",
                "Quality",
            ),
            rows,
        )
    )
    return "".join(sections) + "</body></html>"
