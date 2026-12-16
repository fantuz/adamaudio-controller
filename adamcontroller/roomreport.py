"""Session comparisons and portable reports. No raw recordings or device identifiers."""

import csv
import io
import json
from dataclasses import dataclass
from itertools import groupby

import numpy as np

from . import __version__
from .acoustics import Measurement, average_response
from .audio_analysis import match_levels


@dataclass(frozen=True)
class Take:
    position: str
    tag: str
    sweep_dbfs: float
    corrected: bool
    reading: Measurement
    captured_at: str = ""

    @property
    def setup(self):
        return self.tag, self.reading.rate, self.sweep_dbfs, self.corrected

    @property
    def key(self):
        return self.position, self.tag, self.reading.side


def averages(takes):
    """One curve per matching setup and speaker. Never average phase or flagged sweeps."""

    def key(t):
        return t.setup, t.reading.side

    valid = sorted((t for t in takes if not t.reading.warnings), key=key)
    for ((tag, rate, level, corrected), side), group in groupby(valid, key):
        seats = {t.position: t.reading for t in group}
        if len(seats) >= 2:
            hz, db = average_response(list(seats.values()))
            yield dict(
                tag=tag,
                rate=rate,
                sweep_dbfs=level,
                corrected=corrected,
                side=side,
                positions=list(seats),
                frequency_hz=hz,
                response_db=db,
            )


def stereo_advice(left: Take, right: Take) -> str:
    a, b = left.reading, right.reading
    if left.setup != right.setup or left.position != right.position:
        return "Repeat both sides with the same sweep level, position and microphone settings."
    if a.warnings or b.warnings:
        return "Repeat the flagged sweep before comparing timing or levels."
    if left.position != "Seat":
        return (
            "Use the centre seat for alignment. This position contributes to the spatial average."
        )
    if a.polarity * b.polarity < 0:
        return "Opposite impulse polarities. Check wiring and routing, then repeat both sweeps."
    delta = a.level_dbfs - b.level_dbfs
    if abs(delta) > 6:
        return "Level gap exceeds 6 dB. Check routing and input gain, then measure again."
    trim = min(match_levels(a.level_dbfs, b.level_dbfs))
    louder = "Left" if delta > 0 else "Right"
    gain = f"Try reducing {louder} by {-trim:.1f} dB." if trim else "Levels match within 0.25 dB."
    if a.delay_ms is None or b.delay_ms is None:
        return gain + " Timing unavailable."
    gap = b.delay_ms - a.delay_ms
    early = "Left" if gap > 0 else "Right"
    if abs(gap) > 10:
        return "Arrival gap exceeds 10 ms. Check the timing reference and speaker placement."
    if abs(gap) < 0.1:
        return gain + " Arrivals match within 0.1 ms."
    return f"{gain} {early} arrives {abs(gap):.2f} ms earlier. Check distance and existing delay."


def placement_advice(m: Measurement) -> str:
    """Screen for broad low-end anomalies relative to the midrange, never prescribe EQ."""
    mid = np.median(m.response_db[(m.frequency_hz >= 400) & (m.frequency_hz <= 2000)])
    bands = np.array([50, 63, 80, 100, 125, 160, 200, 250])
    db = [
        np.median(m.response_db[np.abs(np.log2(m.frequency_hz / f)) <= 1 / 6]) - mid for f in bands
    ]
    i = int(np.argmax(np.abs(db)))
    if db[i] <= -6:
        return f"Dip near {bands[i]} Hz. Recheck 20 cm away. Avoid boosting deep nulls."
    if db[i] >= 6:
        return f"Peak near {bands[i]} Hz. Compare nearby positions and try more wall clearance."
    if m.reflections and max(db for _, db in m.reflections) > -10:
        return "Possible early reflection. Recheck with the mic clear of the desk and nearby walls."
    return "Measure nearby positions to check whether the response holds across the seat."


def _numeric(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError("Expected numeric measurement data.")


def measurement_record(t):
    """Keep the exchange format independent of any raw capture or device metadata."""
    fields = (
        "side rate frequency_hz response_db phase_deg impulse_ms impulse decay_ms decay_db "
        "waterfall_ms waterfall_db delay_ms polarity level_dbfs noise_dbfs peak_dbfs snr_db "
        "clock_ppm reflections warnings"
    ).split()
    return dict(
        position=t.position,
        tag=t.tag,
        sweep_dbfs=t.sweep_dbfs,
        corrected=t.corrected,
        **{name: getattr(t.reading, name) for name in fields},
    )


def json_report(takes, simulated):
    """Export the derived measurements only, with an explicit set of fields."""
    takes = list(takes)
    data = [measurement_record(t) for t in takes]
    return (
        json.dumps(
            {
                "format": "adamaudio-controller/room",
                "schema": 1,
                "version": __version__,
                "simulated": simulated,
                "timing_reference": "Left acoustic cue",
                "response_reference": "dB relative to digital sweep output",
                "averaging": "Spatial power mean of unflagged positions",
                "measurements": data,
                "averages": list(averages(takes)),
            },
            default=_numeric,
            allow_nan=False,
        )
        + "\n"
    )


def csv_report(takes, simulated):
    """Long-form frequency data, including power averages without a phase value."""
    takes = list(takes)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        (
            "simulated",
            "tag",
            "position",
            "side",
            "rate_hz",
            "sweep_dbfs",
            "corrected",
            "quality",
            "frequency_hz",
            "response_db",
            "phase_deg",
        )
    )
    for t in takes:
        m = t.reading
        status = "check" if m.warnings else "ok"
        prefix = (simulated, t.tag, t.position, m.side, m.rate, t.sweep_dbfs, t.corrected, status)
        writer.writerows(
            (*prefix, *point) for point in zip(m.frequency_hz, m.response_db, m.phase_deg)
        )
    for avg in averages(takes):
        prefix = (
            simulated,
            avg["tag"],
            "Average",
            avg["side"],
            avg["rate"],
            avg["sweep_dbfs"],
            avg["corrected"],
            "ok",
        )
        writer.writerows(
            (*prefix, hz, db, "") for hz, db in zip(avg["frequency_hz"], avg["response_db"])
        )
    return stream.getvalue()
