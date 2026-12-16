"""Streaming mono level and spectrum analysis. No audio device access or playback."""

import csv
import math
from collections import deque
from pathlib import Path

import numpy as np


def _mic_row(line):
    """Read one row without collapsing missing fields or dropping quoted data."""
    if ";" in line:
        split = ";"
    elif "\t" in line:
        split = "\t"
    elif "," in line:
        split = ","
    else:
        return line.split()
    fields = next(csv.reader([line], delimiter=split, skipinitialspace=True, strict=True))
    # Decimal commas are unambiguous with semicolons or tabs.
    return [x if split == "," else x.replace(",", ".") for x in fields]


def microphone_curve(path, *, response=True):
    """Read Hz, dB[, phase] and convert to additive corrections.

    Sensitivity headers cannot establish SPL for an arbitrary input gain.
    Accept common text headers but never silently drop malformed data rows.
    """
    path = Path(path)
    if not path.is_file():
        raise ValueError("Choose a regular microphone calibration file.")
    with path.open("rb") as stream:
        data = stream.read(1_048_577)
    if len(data) > 1_048_576:
        raise ValueError("Microphone file exceeds 1 MiB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Use UTF-8 or ASCII microphone calibration text.") from None
    if "\0" in text or "* ADAM Controller:" in text:
        raise ValueError("Choose a microphone calibration text file.")
    points = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.partition("#")[0].strip(" ")
        if not line.strip() or line.lstrip().startswith(("*", "//", "!")):
            continue
        if line.startswith(";") and len(line.split(";")) == 2:
            continue  # Single leading semicolon comments.
        header = line.lstrip('"').lower()
        if not points and header.startswith(("freq", "hz", "sens", "mic", "serial")):
            if header.startswith(("freq", "hz")) and any(
                item in header for item in ("ohm", "spl", "khz", "thd")
            ):
                raise ValueError("Expected microphone calibration in Hz and relative dB.")
            continue
        try:
            fields = _mic_row(line)
            if len(fields) not in (2, 3) or any("_" in f for f in fields):
                raise ValueError
            hz, db, *phase = map(float, fields)
            if not (0 < hz <= 500_000 and abs(db) <= 60 and all(map(math.isfinite, phase))):
                raise ValueError
            if points and hz <= points[-1][0]:
                raise ValueError
        except (ValueError, csv.Error):
            raise ValueError(f"Check line {number}. Use ascending Hz and dB within ±60.") from None
        points.append((hz, -db if response else db))
    if len(points) < 2:
        raise ValueError("Provide at least two rows of Hz and dB.")
    if points[-1][0] <= 20 or points[0][0] >= 20000:
        raise ValueError("The microphone curve must overlap 20 Hz to 20 kHz.")
    curve = np.asarray(points, dtype=float).T
    curve.setflags(write=False)
    return tuple(curve)


def curve_summary(curve):
    """Show the actual additive compensation after interpreting the file sign."""
    hz, gain = curve
    return (
        f"{len(hz):,} points · {hz[0]:g}–{hz[-1]:g} Hz · "
        f"correction {gain.min():+.2f} to {gain.max():+.2f} dB"
    )


def weighting(frequencies, kind):
    """A/C power gains, normalized at 1 kHz. Z is unity.

    Analog magnitude functions evaluated on FFT bins, not a certified meter.
    See https://pmc.ncbi.nlm.nih.gov/articles/PMC4331191/
    """
    if kind == "Z":
        return np.ones_like(frequencies, dtype=float)
    if kind not in ("A", "C"):
        raise ValueError("Select Z, A or C weighting.")

    def gain(square):
        c = 12194**2 * square / ((square + 20.6**2) * (square + 12194**2))
        if kind == "A":
            c = c * square / np.sqrt((square + 107.7**2) * (square + 737.9**2))
        return c**2

    return gain(np.square(frequencies, dtype=float)) / gain(1000**2)


def _power_gain(hz, kind, curve):
    gain = weighting(hz, kind)
    if curve is not None:
        freq, db = curve
        gain *= 10 ** (np.interp(np.log(hz.clip(min=freq[0])), np.log(freq), db) / 10)
    # One-sided FFTs of even length omit the negative half except DC and Nyquist.
    gain[1:-1] *= 2
    return gain


def _db(power):
    return 10 * math.log10(power) if power > 0 else -math.inf


class Meter:
    """Block meter with 100 ms readings, 1 s captures and a 400 ms Hann spectrum.

    Raw peak and clip detection are independent of weighting and calibration.
    Power is relative to a full-scale constant signal. A full-scale sine is −3.01 dBFS.
    """

    def __init__(self, rate, kind="Z", curve=None):
        if not isinstance(rate, int) or not 8_000 <= rate <= 384_000:
            raise ValueError("Expected an input rate between 8 and 384 kHz.")
        self.rate = rate
        self.kind = kind
        self.size = round(rate / 10)
        self._buffer = np.empty(self.size, dtype=float)
        self._filled = 0
        self._history = deque(maxlen=10)
        self._gain = _power_gain(np.fft.rfftfreq(2 * self.size, 1 / rate), kind, curve)
        self._signal = np.zeros(self.size * 4)
        self._window = np.hanning(len(self._signal))
        self.frequencies = np.fft.rfftfreq(len(self._signal), 1 / rate)
        self._spec_gain = _power_gain(self.frequencies, kind, curve)
        self._spec_gain /= len(self._signal) * np.sum(self._window**2)
        self.spectrum = np.zeros_like(self.frequencies)
        # Base-ten third-octave centres and common band edges from 20 Hz to 20 kHz.
        centres = 1000 * 10.0 ** (np.arange(-17, 14) / 10)
        self.bands = centres[centres <= rate / 2]
        edges = np.r_[self.bands / 10**0.05, self.bands[-1] * 10**0.05]
        self._band_edges = np.searchsorted(self.frequencies, edges)
        self.count = 0
        self._energy = 0.0
        self.peak = self.rms = self.leq = -math.inf
        self.clipped = self._pending_clip = False

    @property
    def elapsed(self):
        return self.count * self.size / self.rate

    @property
    def capture(self):
        """Return the last second in dBFS. Reject dropouts, silence and clips."""
        if len(self._history) < 10 or self._pending_clip:
            return None
        if any(clip or power <= 0 for power, clip in self._history):
            return None
        return _db(sum(power for power, _ in self._history) / 10)

    def reference_offset(self, reference):
        if self.kind != "Z" or not math.isfinite(reference) or not 20 <= reference <= 130:
            raise ValueError("Select Z and enter a known level from 20 to 130 dB SPL.")
        measured = self.capture
        if measured is None:
            raise ValueError("Wait for one second of signal without overloads.")
        levels = [_db(power) for power, _ in self._history]
        if max(levels) - min(levels) > 1:
            raise ValueError("Hold the reference steady within 1 dB for one second.")
        return reference - measured

    @property
    def third_octaves(self):
        # Use direct sums to preserve the noise floor next to large peaks.
        return np.array(
            [
                self.spectrum[start:end].sum()
                for start, end in zip(self._band_edges, self._band_edges[1:])
            ]
        )

    def feed(self, samples):
        """Consume an arbitrary mono chunk and indicate whether the view should redraw."""
        values = np.asarray(samples, dtype=float)
        if values.ndim != 1 or not np.isfinite(values).all():
            raise ValueError("Expected finite mono samples.")
        changed = False
        while values.size:
            n = min(self.size - self._filled, values.size)
            chunk, values = values[:n], values[n:]
            if np.max(np.abs(chunk)) >= 0.999:
                changed |= not self.clipped
                self.clipped = self._pending_clip = True
            self._buffer[self._filled : self._filled + n] = chunk
            self._filled += n
            if self._filled == self.size:
                self._process()
                changed = True
                self._filled = 0
                self._pending_clip = False
        return changed

    def _process(self):
        block = self._buffer
        self.peak = _db(float(np.max(np.abs(block))) ** 2)
        # Even extension avoids a large periodic endpoint jump for low tones.
        # Parseval's identity gives exact unweighted mean square for Z.
        extended = np.concatenate((block, block[::-1]))
        fft = np.fft.rfft(extended)
        power = float(np.sum(np.abs(fft) ** 2 * self._gain)) / (2 * self.size) ** 2
        self.rms = _db(power)
        self._history.append((power, self._pending_clip))
        self._energy += power
        self.count += 1
        self.leq = _db(self._energy / self.count)
        self._signal[: -self.size] = self._signal[self.size :]
        self._signal[-self.size :] = block
        self.spectrum = np.abs(np.fft.rfft(self._signal * self._window)) ** 2 * self._spec_gain
