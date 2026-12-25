"""Offline exchange of frequency responses and target curves.

REW text conventions: https://www.roomeqwizard.com/help/help/html/dataimport.html
Only the explicitly selected file is opened. Headers are data, never file references.
"""

import csv
import hashlib
import io
import json
import math
import re
from dataclasses import dataclass, replace
from itertools import combinations
from numbers import Real
from pathlib import Path

import numpy as np

from .alignment import BAND
from .roominsights import screened
from .roomreport import averages

_MAX_BYTES = 32 * 1024 * 1024
_MAX_POINTS = 524288
_MAX_CURVES = 128
ORIENTATIONS = ("Unknown", "0°", "45°", "90°")
_MARKER = "* ADAM Controller: "
_COLUMNS = (
    "simulated,tag,position,side,rate_hz,sweep_dbfs,corrected,quality,"
    "frequency_hz,response_db,phase_deg"
).split(",")


def _label(value):
    if not isinstance(value, str) or len(value) > 256 or not value.isprintable():
        raise ValueError("Use plain text labels up to 256 characters.")
    return value


def _vector(values):
    if isinstance(values, (list, tuple)) and any(
        isinstance(n, bool) or not isinstance(n, Real) for n in values
    ):
        raise ValueError("Curve samples must be numbers.")
    try:
        samples = np.asarray(values)
        if samples.ndim == 1 and samples.dtype.kind in "iuf" and 2 <= samples.size <= _MAX_POINTS:
            samples = samples.astype(float, copy=True)
            if np.isfinite(samples).all():
                samples.setflags(write=False)
                return samples
    except (TypeError, ValueError, OverflowError):
        pass
    raise ValueError(f"Use between 2 and {_MAX_POINTS:,} finite numbers per curve column.")


@dataclass(frozen=True)
class MicCorrection:
    """Identity of the applied compensation, independent of path and file formatting."""

    digest: str
    sign: str
    orientation: str

    def __post_init__(self):
        if (
            not isinstance(self.digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", self.digest)
            or self.sign not in ("add", "subtract")
            or self.orientation not in ORIENTATIONS
        ):
            raise ValueError("Invalid mic correction identity, sign or orientation.")

    @property
    def description(self):
        return f"{self.sign} · {self.orientation} · {self.digest[:8]}"

    @classmethod
    def from_values(cls, hz, gain, sign, orientation):
        # Normalize signed zero and byte order before hashing parsed numeric pairs.
        points = np.column_stack((hz, gain)).astype(">f8")
        points[points == 0] = 0.0
        return cls(hashlib.sha256(points.tobytes()).hexdigest(), sign, orientation)


@dataclass(frozen=True, eq=False)
class Curve:
    name: str
    hz: np.ndarray
    db: np.ndarray
    phase: np.ndarray | None = None
    side: str = ""
    position: str = ""
    tag: str = ""
    simulated: bool = False
    warnings: tuple[str, ...] = ()
    corrected: bool = False
    clear_takes: int = 0
    mic: MicCorrection | None = None
    total_takes: int = 0

    def __post_init__(self):
        for value in (self.name, self.side, self.position, self.tag):
            _label(value)
        if not self.name.strip():
            raise ValueError("A response needs a name.")
        if self.side not in ("", "Left", "Right", "Both"):
            raise ValueError("Choose Left, Right, Both or no speaker label.")
        if type(self.simulated) is not bool or type(self.corrected) is not bool:
            raise ValueError("Invalid simulation or correction flag.")
        if self.mic is not None and (not isinstance(self.mic, MicCorrection) or not self.corrected):
            raise ValueError("Only corrected curves can carry a mic correction identity.")
        if type(self.clear_takes) is not int or not 0 <= self.clear_takes <= 120:
            raise ValueError("Invalid number of clear room takes.")
        if type(self.total_takes) is not int or (
            self.total_takes != 0 and not self.clear_takes <= self.total_takes <= 120
        ):
            raise ValueError("Invalid number of room takes.")
        if not isinstance(self.warnings, (list, tuple)) or len(self.warnings) > 16:
            raise ValueError("Invalid measurement warnings.")
        object.__setattr__(self, "warnings", tuple(_label(w) for w in self.warnings))
        for field in ("hz", "db", "phase"):
            if field != "phase" or self.phase is not None:
                object.__setattr__(self, field, _vector(getattr(self, field)))
        if len(self.hz) != len(self.db) or (
            self.phase is not None and len(self.phase) != len(self.hz)
        ):
            raise ValueError("Frequency, level and optional phase columns must have equal length.")
        if self.hz[0] <= 0 or np.any(self.hz[1:] <= self.hz[:-1]):
            raise ValueError("Frequencies must be positive and strictly increasing.")
        if self.hz[-1] > 1_000_000 or np.max(np.abs(self.db)) > 500:
            raise ValueError("Check units. Use Hz up to 1 MHz and levels within ±500 dB.")

    @property
    def mic_known(self):
        return self.mic is not None and self.mic.orientation != "Unknown"

    @property
    def mic_description(self):
        if self.mic:
            return self.mic.description
        return "corrected · unknown file" if self.corrected else "uncorrected"

    def require_eq_input(self):
        """Apply the same quality rule to measured baselines and custom targets."""
        if self.warnings:
            raise ValueError("A flagged curve cannot be used for EQ. Repeat the measurement.")
        if self.side == "Both":
            raise ValueError(
                "Select one speaker for EQ. Combined Both curves are for comparison only."
            )


def alignment_pressure(curve):
    """Complex pressure on the alignment grid for one unfiltered REW trace."""
    if not isinstance(curve, Curve) or curve.phase is None:
        raise ValueError("Include frequency, level and phase in degrees on every REW row.")
    if curve.warnings:
        raise ValueError("Repeat the flagged measurement before alignment.")
    if curve.side or curve.position or curve.tag or curve.clear_takes:
        # The app's room sweep phase is relative to each trace's own peak.
        raise ValueError(
            "Use separate REW traces. Room reports remove the shared timing reference."
        )
    if curve.hz[0] > BAND[0] or curve.hz[-1] < BAND[-1]:
        raise ValueError("Each trace must span 30–160 Hz.")
    lo = np.searchsorted(curve.hz, BAND[0], side="right") - 1
    hi = np.searchsorted(curve.hz, BAND[-1]) + 1
    hz, phase = curve.hz[lo:hi], curve.phase[lo:hi]
    if np.max(np.diff(hz)) > 8 or np.max(np.abs(phase)) > 1e6:
        raise ValueError("Check phase units and export with gaps no wider than 8 Hz in the band.")
    radians = np.unwrap(np.deg2rad(phase))
    if np.max(np.abs(np.diff(radians))) >= np.deg2rad(170):
        raise ValueError("Ambiguous phase steps. Export with finer frequency spacing.")
    # Phase of a pure delay is linear in Hz. Interpolating wrapped angles would erase it.
    db = np.interp(BAND, hz, curve.db[lo:hi])
    return 10 ** (db / 20) * np.exp(1j * np.interp(BAND, hz, radians))


def alignment_pressures(curves, *, shared_reference=False):
    """Require a level and timing reference for every independent source."""
    if shared_reference is not True:
        raise ValueError("Confirm common timing, level and microphone position for all traces.")
    if not isinstance(curves, (tuple, list)) or len(curves) not in (2, 3):
        raise ValueError("Choose one main and one or two subwoofer responses.")
    pressures = tuple(alignment_pressure(c) for c in curves)
    if len({(c.simulated, c.corrected, c.mic) for c in curves}) != 1:
        raise ValueError("Use matching sources and the same microphone correction for all traces.")
    for a, b in combinations(pressures, 2):
        if np.array_equal(a, b):
            raise ValueError("Two responses are identical. Choose separate source traces.")
        if np.median(abs(20 * np.log10(abs(a / b)))) > 24:
            raise ValueError(
                "Large level mismatch. Check the common gain reference and usable overlap."
            )
    return pressures


def comparison_warnings(a: Curve, b: Curve) -> list[str]:
    """Describe source differences even when the curves can be compared numerically."""
    notes = []
    if a.corrected != b.corrected:
        notes.append(
            "Mixed mic correction. Only one curve records a correction. Check both files before interpreting changes."
        )
    elif a.mic != b.mic:
        notes.append("Mixed mic correction. Check the file, sign and orientation on both curves.")
    elif a.corrected and not a.mic_known:
        notes.append("Both corrected. File or orientation unknown. Verify both independently.")
    elif a.corrected:
        notes.append("Matching correction and orientation. Verify microphone placement and gain.")
    if a.warnings or b.warnings:
        notes.append("Flagged recording. Check the original take before drawing conclusions.")
    if a.side != b.side or a.position != b.position:
        notes.append("Different speakers or positions. Check the setup.")
    return notes


def corrected_copy(curve: Curve, correction, *, sign="add", orientation="Unknown") -> Curve:
    """Create a magnitude-only copy on shared coverage, preserving source provenance."""
    if curve.corrected:
        raise ValueError("This response already has microphone correction. Select the original.")
    hz, db = map(_vector, correction)
    if len(hz) != len(db) or hz[0] <= 0 or np.any(np.diff(hz) <= 0) or abs(db).max() > 60:
        raise ValueError("Use an ascending microphone file with additive dB corrections.")
    use = (curve.hz >= hz[0]) & (curve.hz <= hz[-1])
    if np.count_nonzero(use) < 2:
        raise ValueError("The mic file must cover at least two measured frequencies.")
    gain = np.interp(np.log(curve.hz[use]), np.log(hz), db)
    return replace(
        curve,
        name=curve.name[:235] + " · Mic corrected",
        hz=curve.hz[use],
        db=curve.db[use] + gain,
        phase=curve.phase[use] if curve.phase is not None else None,
        corrected=True,
        mic=MicCorrection.from_values(hz, db, sign, orientation),
    )


def _room_curve(
    side,
    position,
    tag,
    simulated,
    corrected,
    hz,
    db,
    phase=None,
    warnings=(),
    clear_takes=0,
    total_takes=0,
):
    if side not in ("Left", "Right", "Both") or not _label(position) or not _label(tag):
        raise ValueError("Check the speaker, position and voicing in the room report.")
    return Curve(
        f"{side} · {position} · {tag}",
        hz,
        db,
        phase,
        side,
        position,
        tag,
        simulated,
        warnings,
        corrected,
        clear_takes,
        total_takes=total_takes,
    )


def _average(item, simulated):
    return _room_curve(
        item["side"],
        "Average",
        item["tag"],
        simulated,
        item["corrected"],
        item["frequency_hz"],
        item["response_db"],
    )


def from_takes(takes, simulated: bool, *, history=None) -> list[Curve]:
    """Copy current room responses, followed by each unflagged spatial power mean."""
    if history is not None:
        history = list(history)
    screened_takes = []
    curves = []
    for take in takes:
        count = total = 0
        if history is not None:
            take, check = screened(take, history)
            count, total = check.clean, check.count
        screened_takes.append(take)
        m = take.reading
        curves.append(
            _room_curve(
                m.side,
                take.position,
                take.tag,
                simulated,
                take.corrected,
                m.frequency_hz,
                m.response_db,
                m.phase_deg,
                m.warnings,
                count,
                total,
            )
        )
    curves.extend(_average(item, simulated) for item in averages(screened_takes))
    return curves


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate fields in the response file.")
    return result


def _json_report(text):
    doc = json.loads(text, object_pairs_hook=_unique)
    if (
        not isinstance(doc, dict)
        or doc.get("format") != "adamaudio-controller/room"
        or type(doc.get("schema")) is not int
        or doc["schema"] != 1
    ):
        raise ValueError("Choose an ADAM Controller room report in JSON schema 1.")
    measured, means = doc["measurements"], doc.get("averages", [])
    if not isinstance(measured, list) or not isinstance(means, list):
        raise ValueError("Expected a list of room measurements and averages.")
    if len(measured) + len(means) > _MAX_CURVES:
        raise ValueError("Too many measurements in this room report.")
    simulated = doc["simulated"]
    curves = []
    for m in measured:
        if not isinstance(m, dict):
            raise ValueError("Invalid room measurement.")
        curves.append(
            _room_curve(
                m["side"],
                m["position"],
                m["tag"],
                simulated,
                m["corrected"],
                m["frequency_hz"],
                m["response_db"],
                m.get("phase_deg"),
                m["warnings"],
            )
        )
    curves.extend(_average(item, simulated) for item in means)
    return curves


def _csv_report(text):
    rows = csv.reader(io.StringIO(text), strict=True)
    if next(rows) != _COLUMNS:
        raise ValueError("Unexpected columns in room CSV.")
    flags = {"True": True, "False": False}
    groups = {}
    for i, row in enumerate(rows, 2):
        if not row:
            continue
        if i > _MAX_POINTS + 1 or len(row) != len(_COLUMNS):
            raise ValueError(f"Invalid or excessive room CSV data at line {i}.")
        sim, tag, pos, side, rate, level, corrected, quality, hz, db, phase = row
        try:
            key = side, pos, tag, flags[sim], flags[corrected], int(rate), float(level)
            hz, db = float(hz), float(db)
            phase = float(phase) if phase else None
        except (KeyError, ValueError):
            raise ValueError(f"Invalid room CSV data on line {i}.") from None
        if key[-2] <= 0 or not math.isfinite(key[-1]) or quality not in ("ok", "check"):
            raise ValueError(f"Invalid measurement metadata on line {i}.")
        freqs, values, phases, warnings = groups.setdefault(key, ([], [], [], []))
        if len(groups) > _MAX_CURVES:
            raise ValueError("Too many measurements in this room CSV.")
        freqs.append(hz)
        values.append(db)
        if phase is not None:
            phases.append(phase)
        if quality == "check" and not warnings:
            warnings.append("Flagged in the room CSV. Check the original measurement.")
    return [
        _room_curve(*key[:5], hz, db, phase or None, warnings)
        for key, (hz, db, phase, warnings) in groups.items()
    ]


def _numbers(line):
    """Disambiguate compact CSV and decimal commas in space, tab or semicolon data."""
    line = re.split(r"(?<=\s)(?:[#*!%]|//)", line, maxsplit=1)[0].rstrip()
    parts = line.split()
    if ";" in line and re.match(r'^"?[0-9.,eE+-]+"?\s*;', line):
        parts = next(csv.reader([line], delimiter=";", skipinitialspace=True, strict=True))
    elif "," in line and (
        len(parts) < 2
        or parts[0].endswith(",")
        or not re.fullmatch(r"[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?", parts[0])
    ):
        parts = next(csv.reader([line], skipinitialspace=True, strict=True))
    values = []
    for i, part in enumerate(parts):
        part = part.strip().strip('"')
        if len(values) >= 2 and (
            (not part and i == len(parts) - 1) or part.startswith(("*", "#", "//", "!", "%"))
        ):
            break
        try:
            value = float(part.replace(",", "."))
        except ValueError:
            if len(values) >= 2 and part[:1].isalpha():  # REW allows a trailing text comment.
                break
            raise
        if not math.isfinite(value):
            raise ValueError
        values.append(value)
    if len(values) not in (2, 3):
        raise ValueError
    return values


def _text_curve(text, name):
    meta = None
    points = []
    for i, raw in enumerate(io.StringIO(text), 1):
        line = raw.strip()
        if not line:
            continue
        if len(line) > 32768:
            raise ValueError(f"Response line {i} is too long.")
        if line.startswith(_MARKER):
            if meta is not None:
                raise ValueError("Only one ADAM Controller measurement per text file is supported.")
            meta = json.loads(line[len(_MARKER) :], object_pairs_hook=_unique)
            if not isinstance(meta, dict) or set(meta) != {
                "name",
                "side",
                "position",
                "tag",
                "simulated",
                "warnings",
                "corrected",
            }:
                raise ValueError("Invalid ADAM Controller response metadata.")
            continue
        header = line.lstrip('*# "').lower()
        if header.startswith("measurement:"):
            title = line.split(":", 1)[1].strip()
            if title and not re.search(r"[/\\<>]", title):
                name = title
            continue
        if header.startswith(("distortion data saved", "impulse response data saved")) or (
            header.startswith("freq") and ("ohms" in header or "thd" in header)
        ):
            raise ValueError("Choose a frequency response in dB.")
        if re.match(r'^"?(nan|inf|infinity)\b', line, re.IGNORECASE):
            raise ValueError(f"Expected a finite frequency on line {i}.")
        if not re.match(r'^"?[0-9+.,-]', line):
            if not points or line.startswith(("*", "#", "//", "!", "%", ";")):
                continue
            raise ValueError(f"Expected a frequency on line {i}.")
        try:
            point = _numbers(line)
        except (ValueError, csv.Error):
            raise ValueError(
                f"Expected Hz, dB and optional phase in degrees on line {i}."
            ) from None
        if points and len(point) != len(points[0]):
            raise ValueError(f"Include phase on every row or omit it throughout. Check line {i}.")
        if len(points) == _MAX_POINTS:
            raise ValueError(f"Choose a response with at most {_MAX_POINTS:,} points.")
        points.append(point)
    if len(points) < 2:
        raise ValueError("Enter at least two rows of frequency (Hz) and level (dB).")
    columns = np.asarray(points).T
    return Curve(
        hz=columns[0],
        db=columns[1],
        phase=columns[2] if len(columns) == 3 else None,
        **(meta or {"name": name}),
    )


def load_curves(path) -> list[Curve]:
    """Read a native room report or one REW-style measurement or target curve."""
    path = Path(path)
    try:
        if not path.is_file():
            raise ValueError("Choose a regular response file.")
        if path.suffix.lower() == ".adamroom":
            from .roomsession import read_session

            session = read_session(path, require_native=True)
            return from_takes(session.latest.values(), session.simulated, history=session.history)
        with path.open("rb") as stream:
            raw = stream.read(_MAX_BYTES + 1)
    except OSError:
        raise ValueError("Could not read the selected response file.") from None
    if len(raw) > _MAX_BYTES:
        raise ValueError("Choose a response file no larger than 32 MiB.")
    if b"\x00" in raw or path.suffix.lower() in (".mdat", ".zma"):
        raise ValueError("Export a frequency response as text in REW first.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Save the response as UTF-8 text.") from None
    try:
        if path.suffix.lower() == ".json" or text.lstrip().startswith(("{", "[")):
            curves = _json_report(text)
        elif text.startswith("simulated,"):
            curves = _csv_report(text)
        else:
            curves = [_text_curve(text, path.stem)]
    except (json.JSONDecodeError, KeyError, TypeError, OverflowError, csv.Error, RecursionError):
        raise ValueError("Check the response file format and required fields.") from None
    if not curves:
        raise ValueError("No room measurements found.")
    if sum(len(curve.hz) for curve in curves) > _MAX_POINTS:
        raise ValueError("Too many points in the room report.")
    return curves


def rew_text(curve: Curve) -> str:
    """Write one REW-compatible frequency response, retaining relative levels."""
    if len(curve.hz) < 5:
        raise ValueError("REW import needs at least five frequency points.")
    meta = {
        "name": curve.name,
        "side": curve.side,
        "position": curve.position,
        "tag": curve.tag,
        "simulated": curve.simulated,
        "warnings": curve.warnings,
        "corrected": curve.corrected,
    }
    out = io.StringIO()
    out.write("* Relative level in dB. No SPL calibration supplied.\n")
    if curve.simulated:
        out.write("* Simulated measurement\n")
    out.write(_MARKER + json.dumps(meta, ensure_ascii=False) + "\n")
    out.write(
        "* Frequency (Hz)\tLevel (dB)"
        + ("\tPhase (degrees)" if curve.phase is not None else "")
        + "\n"
    )
    for i, (hz, db) in enumerate(zip(curve.hz, curve.db)):
        phase = f"\t{curve.phase[i]:.17g}" if curve.phase is not None else ""
        out.write(f"{hz:.17g}\t{db:.17g}{phase}\n")
    return out.getvalue()
