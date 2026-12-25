"""Offline EQ workspace. Saved files contain responses, never executable filters or audio."""

import csv
import io
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from . import __version__
from .correction import TARGETS, compare, plan
from .response import Curve, MicCorrection

FORMAT = "adamaudio-controller/project"
MAX_BYTES = 48 * 1024 * 1024
MAX_CURVES = 128
MAX_POINTS = 650_000
CUSTOM = "Custom"
PLAN, COMPARE = "Plan EQ", "Before / after"


@dataclass(frozen=True)
class Settings:
    mode: str = PLAN
    source: int = 0
    after: int = 0
    target: str = "Flat"
    low: int = 40
    high: int = 500
    max_cut: float = 6
    max_filters: int = 4
    match: bool = False


def _check(settings, curves, custom):
    s = settings
    indices = s.source, s.after
    if (
        s.mode not in (PLAN, COMPARE)
        or s.target not in (*TARGETS, CUSTOM)
        or (s.target == CUSTOM and custom is None)
        or not all(type(i) is int and 0 <= i < len(curves) for i in indices)
        or type(s.match) is not bool
        or type(s.max_filters) is not int
        or not 1 <= s.max_filters <= 6
        or type(s.max_cut) not in (int, float)
        or not 1 <= s.max_cut <= 6
        or round(s.max_cut, 1) != s.max_cut
        or type(s.low) is not int
        or type(s.high) is not int
        or not 20 <= s.low < s.high <= 20000
    ):
        raise ValueError("Check the project inputs, target and frequency range.")
    if custom is not None:
        custom.require_eq_input()
    check_size(curves, custom)


def check_size(curves, custom=None):
    if (
        len(curves) > MAX_CURVES
        or sum(len(c.hz) for c in [*curves, *([custom] if custom else [])]) > MAX_POINTS
    ):
        raise ValueError("Project limit is 128 curves and 650,000 points. Start a new project.")


def example():
    """Two distinct synthetic takes, independent of the suggested filter model."""
    f = np.geomspace(20, 20000, 361)
    x = np.log2(f / 1000)

    def bump(hz, width):
        return np.exp(-0.5 * (np.log2(f / hz) / width) ** 2)

    bed = (
        0.38 * np.cos(6 * x)
        + 0.45 * np.sin(13 * x)
        - 0.45 * x
        - 6 * bump(123, 0.11)
        - 8 * bump(21, 0.49)
    )
    a = bed + 6.2 * bump(62, 0.21) + 3.9 * bump(186, 0.22) + 1.8 * bump(375, 0.18)
    b = (
        bed
        + 1.7 * bump(64, 0.25)
        + 0.6 * bump(184, 0.26)
        - 0.5 * bump(368, 0.24)
        + 0.2 * np.cos(11 * x)
    )
    return [
        Curve(f"Example {name}", f, data, side="Left", position="Seat", simulated=True)
        for name, data in (("before", a), ("after", b))
    ]


def _record(c):
    return dict(
        name=c.name,
        hz=c.hz.tolist(),
        db=c.db.tolist(),
        phase=None if c.phase is None else c.phase.tolist(),
        side=c.side,
        position=c.position,
        tag=c.tag,
        simulated=c.simulated,
        corrected=c.corrected,
        warnings=list(c.warnings),
    )


def _unpack(record, clear_takes=0, mic=None, total=0):
    if not isinstance(record, dict):
        raise ValueError("Expected a response in the project.")
    data = dict(record)
    if not isinstance(data.get("warnings"), list) or len(data["warnings"]) > 32:
        raise ValueError("Invalid quality information.")
    if any(type(data.get(k)) is not bool for k in ("simulated", "corrected")):
        raise ValueError("Invalid source information.")
    if data.get("side") not in ("", "Left", "Right", "Both"):
        raise ValueError("Invalid measurement side.")
    for label in [*(data.get(k) for k in ("name", "side", "tag", "position")), *data["warnings"]]:
        if (
            not isinstance(label, str)
            or len(label) > 512
            or not all(c.isprintable() for c in label)
        ):
            raise ValueError("Invalid measurement label.")
    data["warnings"] = tuple(data["warnings"])
    for k in ("hz", "db", "phase"):
        if k == "phase" and data[k] is None:
            continue
        if not isinstance(data[k], list) or any(type(v) not in (float, int) for v in data[k]):
            raise ValueError("Expected numeric measurement points.")
        data[k] = np.asarray(data[k], dtype=float)
    return Curve(
        **data,
        clear_takes=clear_takes,
        total_takes=total,
        mic=MicCorrection(**mic) if mic is not None else None,
    )


def project_text(curves, settings, custom=None):
    _check(settings, curves, custom)
    data = dict(
        format=FORMAT,
        schema=1,
        version=__version__,
        settings=asdict(settings),
        curves=[_record(c) for c in curves],
        custom=_record(custom) if custom else None,
    )
    # Older project readers can ignore this optional parallel list.
    if any(c.clear_takes for c in curves):
        data["clear_takes"] = [c.clear_takes for c in curves]
    if any(c.total_takes for c in curves):
        data["total_takes"] = [c.total_takes for c in curves]
    if any(c.mic for c in curves):
        data["mic_corrections"] = [asdict(c.mic) if c.mic else None for c in curves]
    if custom and custom.mic:
        data["target_correction"] = asdict(custom.mic)
    raw = json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n"
    if len(raw) > MAX_BYTES:
        raise ValueError("Project exceeds 48 MiB. Remove unused curves.")
    return raw


def read_project(path):
    with Path(path).open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Project exceeds 48 MiB.")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        if (
            not isinstance(data, dict)
            or data.get("format") != FORMAT
            or type(data.get("schema")) is not int
            or data["schema"] != 1
        ):
            raise ValueError("Open a controller project here. Use Import for measurements.")
        if not isinstance(data["curves"], list) or not 1 <= len(data["curves"]) <= MAX_CURVES:
            raise ValueError("Expected 1–128 response curves.")
        counts = data.get("clear_takes", [0] * len(data["curves"]))
        if not isinstance(counts, list) or len(counts) != len(data["curves"]):
            raise ValueError("Invalid room evidence in project.")
        mics = data.get("mic_corrections", [None] * len(counts))
        if not isinstance(mics, list) or len(mics) != len(counts):
            raise ValueError("Invalid mic correction records in project.")
        totals = data.get("total_takes", [0] * len(counts))
        if not isinstance(totals, list) or len(totals) != len(counts):
            raise ValueError("Invalid room take totals in project.")
        curves = [_unpack(c, n, m, t) for c, n, m, t in zip(data["curves"], counts, mics, totals)]
        custom = None
        if data["custom"] is not None:
            custom = _unpack(data["custom"], mic=data.get("target_correction"))
        elif "target_correction" in data:
            raise ValueError("Missing target for mic correction.")
        settings = Settings(**data["settings"])
        _check(settings, curves, custom)
        return curves, settings, custom
    except (KeyError, TypeError, OverflowError, RecursionError, UnicodeError, json.JSONDecodeError):
        raise ValueError("Invalid or incomplete controller project.") from None


def analyze(curves, settings, custom=None):
    """No speaker-side effects. Keep simulated and measured sources distinct."""
    _check(settings, curves, custom)
    s = settings
    a = curves[s.source]
    if s.mode == COMPARE:
        b = curves[s.after]
        if s.source == s.after:
            raise ValueError("Choose two different responses to compare.")
        if a.simulated != b.simulated:
            raise ValueError("Choose two real responses or two simulations.")
        return compare(a.hz, a.db, b.hz, b.db, low=s.low, high=s.high, match=s.match)
    a.require_eq_input()
    target = s.target
    if target == CUSTOM:
        target = (custom.hz, custom.db)
    return plan(
        a.hz,
        a.db,
        target=target,
        low=s.low,
        high=s.high,
        max_filters=s.max_filters,
        max_cut=s.max_cut,
    )


def csv_text(result, settings, simulated, curves=None):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    if settings.mode == PLAN:
        columns = ("target_db", "predicted_db", "filter_delta_db")
        series = result.target, result.predicted, result.predicted - result.before
    else:
        columns = ("after_display_db", "after_minus_before_db", "offset_added_db")
        series = result.after, result.delta, np.full_like(result.hz, result.offset, dtype=float)
    flags = {}
    if curves is not None:
        flags["before_mic_corrected"] = curves[settings.source].corrected
        if settings.mode == COMPARE:
            flags["after_mic_corrected"] = curves[settings.after].corrected
    writer.writerow(("simulated", "frequency_hz", "before_db", *columns, *flags))
    for values in zip(result.hz, result.before, *series, strict=True):
        writer.writerow((simulated, *(f"{v:.8g}" for v in values), *flags.values()))
    return buf.getvalue()


def band_changes(result):
    """Log-spaced mean change and peak magnitude per band, within the overlap."""
    edges = (20, 63, 125, 250, 500, 2000, 20000)
    for lo, hi in zip(edges, edges[1:]):
        use = (result.hz >= lo) & (result.hz < hi if hi < 20000 else result.hz <= hi)
        if np.count_nonzero(use) >= 2:
            delta = result.delta[use]
            yield (
                max(lo, result.hz[0]),
                min(hi, result.hz[-1]),
                float(delta.mean()),
                float(abs(delta).max()),
            )
