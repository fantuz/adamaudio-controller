"""Offline, relative stereo measurements. No playback or speaker communication."""

import math
import sys
import wave
from dataclasses import dataclass
from pathlib import Path
from struct import Struct

MAX_FRAMES = 2_000_000
MAX_SECONDS = 20


def match_levels(left: float, right: float) -> tuple[float, float]:
    """Relative gain in half-dB steps, attenuating only the louder channel."""
    if not all(map(math.isfinite, (left, right))):
        raise ValueError("Two finite levels are required.")
    difference = round((left - right) * 2) / 2
    return min(0.0, -difference), min(0.0, difference)


def delay_targets(left: float, right: float) -> tuple[float, float]:
    """Approximate absolute delays in ms, assuming equal electronic latency."""
    if not all(math.isfinite(x) and x > 0 for x in (left, right)):
        raise ValueError("Both distances must be positive.")
    difference = (left - right) * 1000 / 343
    if abs(difference) > 10:
        raise ValueError("Distance difference exceeds the 10 ms range. Check placement.")
    return max(0.0, round(-difference, 1)), max(0.0, round(difference, 1))


@dataclass(frozen=True)
class Channel:
    rms: float | None
    peak: float | None
    full_scale_samples: int


@dataclass(frozen=True)
class Recording:
    channels: tuple[Channel, Channel]
    frames: int
    sample_rate: int
    bit_depth: int
    partial: bool


def _dbfs(value, scale):
    return 20 * math.log10(value / scale) if value else None


def _samples(data, width):
    # wave returns native-endian PCM except for unsigned 8-bit data.
    pairs = Struct({1: "=BB", 2: "=hh", 3: "=3s3s", 4: "=ii"}[width]).iter_unpack(data)
    if width == 1:
        return ((left - 128, right - 128) for left, right in pairs)
    if width == 3:
        return (
            (
                int.from_bytes(left, sys.byteorder, signed=True),
                int.from_bytes(right, sys.byteorder, signed=True),
            )
            for left, right in pairs
        )
    return pairs


def analyze_wav(path: Path, cancel=None) -> Recording | None:
    """Analyze a bounded prefix of a local stereo integer PCM WAV file in chunks."""
    if not path.is_file():
        raise ValueError("Select a regular WAV file.")
    with wave.open(str(path), "rb") as source:
        width = source.getsampwidth()
        rate = source.getframerate()
        if source.getnchannels() != 2 or width not in (1, 2, 3, 4):
            raise ValueError("Select a stereo 8-, 16-, 24- or 32-bit PCM WAV file.")
        frames = min(source.getnframes(), MAX_SECONDS * rate, MAX_FRAMES)
        if frames <= 0:
            raise ValueError("No audio frames in this recording.")
        scale = 1 << (width * 8 - 1)
        squares = [0, 0]
        peaks = [0, 0]
        rails = [0, 0]
        for offset in range(0, frames, 8192):
            if cancel and cancel.is_set():
                return None
            size = min(frames - offset, 8192)
            data = source.readframes(size)
            if len(data) != size * 2 * width:
                raise ValueError("Truncated WAV data.")
            for pair in _samples(data, width):
                for i, sample in enumerate(pair):
                    squares[i] += sample * sample
                    peaks[i] = max(peaks[i], abs(sample))
                    if sample == -scale or sample == scale - 1:
                        rails[i] += 1

        def channel(i):
            return Channel(
                _dbfs(math.sqrt(squares[i] / frames), scale),
                _dbfs(peaks[i], scale),
                rails[i],
            )

        return Recording(
            (channel(0), channel(1)), frames, rate, width * 8, frames < source.getnframes()
        )
