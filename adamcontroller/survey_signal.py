"""Offline signals and relative band measurements for mobile room surveys.

Timing comes from the captured audio, never from packet arrival. Each roaming
window represents time spent on the route. No path coordinates, phase, delay,
absolute SPL or control commands are inferred from moving measurements.
"""

import numpy as np

from . import acoustics

MODES = ("Check", "Guided", "Roaming")
SIDES = ("Left", "Right")
# Nominal centres. Use contiguous base-ten third-octave edges in the analysis.
BANDS = (
    50,
    63,
    80,
    100,
    125,
    160,
    200,
    250,
    315,
    400,
    500,
    630,
    800,
    1000,
    1250,
    1600,
    2000,
    2500,
    3150,
    4000,
    5000,
    6300,
    8000,
    10000,
)
_EDGES = 1000 * 10 ** (np.arange(-13.5, 11.5) / 10)
_RATES = (44100, 48000)
_PEAK = 10 ** (-36 / 20)
_STEP = -6
_STEPS = (0, _STEP, 0)
_FIRST = 0.4
_SECOND = 4.4
_LAST = 23.4
_SCAN = range(5, 23)

_CLIP = "Possible mic clipping. Reduce gain and repeat."
_NOISY = "Low signal-to-noise ratio. Reduce background noise and repeat."
_DRIFT = "Large clock drift. Check input and output sample rates."
_GAIN = "Reference level changed. Disable automatic gain and repeat."
_COMPRESSION = "Incorrect level step. Check gain control or compression."
_MOTION = "Final marker shifted. Check movement or missing audio."
WARNINGS = (_CLIP, _NOISY, _DRIFT, _GAIN, _COMPRESSION, _MOTION)


def _check(mode, side, rate):
    if mode not in MODES or side not in SIDES or type(rate) is not int or rate not in _RATES:
        raise ValueError("Choose Check, Guided or Roaming, Left or Right, at 44.1 or 48 kHz.")


def _fade(signal, rate):
    length = round(rate * 0.005)
    ramp = np.sin(np.linspace(0, np.pi / 2, length)) ** 2
    signal[:length] *= ramp
    signal[-length:] *= ramp[::-1]


def _pink(rate):
    # A periodic one-second sequence, equal energy per octave. Identical
    # phases, Hz bins and gain let a 44.1 kHz recorder follow a 48 kHz source.
    bins = np.arange(30, 14001)
    spectrum = np.zeros(14001, complex)
    phases = np.random.default_rng(411).random(len(bins)) * 2 * np.pi
    spectrum[bins] = np.exp(1j * phases) / np.sqrt(bins)
    cycles = {r: np.fft.irfft(spectrum, n=r, norm="forward") for r in _RATES}
    peak = max(np.max(abs(cycle)) for cycle in cycles.values())
    return cycles[rate] * (_PEAK / peak)


def _marker(mode, side, rate, index):
    # A different 40 ms burst of band-limited white noise for each boundary.
    # Key by channel and test too, so a mismatched file cannot align.
    rng = np.random.default_rng([106, MODES.index(mode), SIDES.index(side), index])
    spectrum = np.zeros(341, complex)
    spectrum[20:] = np.exp(2j * np.pi * rng.random(321))
    cue = np.fft.irfft(spectrum, n=round(rate * 0.04))
    _fade(cue, rate)
    return cue * (_PEAK / np.max(abs(cue)))


def stimulus(mode, side, rate=48000):
    """Stereo float32 test signal, capped at −36 dBFS peak per output."""
    _check(mode, side, rate)
    if mode == "Guided":
        # Both stationary timing chirps come from Left, including on Right takes.
        return acoustics.stimulus(rate, side)
    roaming = mode == "Roaming"
    audio = np.zeros(((24 if roaming else 5) * rate, 2), dtype=np.float32)
    track = audio[:, SIDES.index(side)]
    times = (_FIRST, _SECOND, _LAST) if roaming else (_FIRST, _SECOND)
    for index, when in enumerate(times):
        cue = _marker(mode, side, rate, index)
        start = round(when * rate)
        track[start : start + len(cue)] = cue
    cycle = _pink(rate)
    for i, db in enumerate(_STEPS):
        start = round((0.8 + i) * rate)
        block = track[start : start + rate]
        block[:] = cycle * 10 ** (db / 20)
        _fade(block, rate)
    if roaming:
        walk = track[_SCAN.start * rate : _SCAN.stop * rate]
        walk[:] = np.tile(cycle, len(_SCAN))
        _fade(walk, rate)
    return audio


def _band_db(powers):
    return 10 * np.log10(np.maximum(powers, 1e-18))


def _guided(samples, rate, side):
    # The mobile recorder can start several seconds before playback. Locate
    # the first chirp before handing a short stationary clip to the usual path.
    start = round(_FIRST * rate)
    cue = acoustics.stimulus(rate, side)[start : start + round(0.08 * rate), 0]
    centered = samples - samples[: rate // 10].mean()
    # Search in chronological windows shorter than the 3.73 s chirp spacing.
    # A cleaner closing chirp must never displace the first one.
    split = round(3.3 * rate)
    try:
        first = acoustics._find_cue(centered, cue, rate // 10, split)
    except ValueError:
        first = acoustics._find_cue(centered, cue, split + 1, round(6.5 * rate))
    clip = samples[max(0, first - rate // 4) : first + round(4.1 * rate)]
    reading = acoustics.analyze(clip, rate, side)
    bins = np.searchsorted(reading.frequency_hz, _EDGES)
    power = 10 ** (reading.response_db / 10)
    levels = _band_db([power[a:b].mean() for a, b in zip(bins, bins[1:])])
    return dict(
        levels=levels.tolist(),
        spread=[0.0] * len(BANDS),
        snr=reading.snr_db,
        peak=reading.peak_dbfs,
        drift=reading.clock_ppm,
        step_error=None,
        warnings=list(reading.warnings),
    )


def _markers(samples, rate, mode, side):
    centered = samples - samples[: rate // 10].mean()

    def find(index, lo, hi):
        try:
            return acoustics._find_cue(centered, _marker(mode, side, rate, index), lo, hi)
        except ValueError:
            raise ValueError(
                "Missing white-noise marker. Check mode, side and recording."
            ) from None

    first = find(0, rate // 10, round(6.5 * rate))
    expected = first + 4 * rate
    margin = round(rate * 0.012)
    second = find(1, expected - margin, expected + margin)
    # Estimate the clock only during the stationary reference. Walking changes
    # propagation time, so the final marker is a consistency check only.
    capture_rate = (second - first) / (_SECOND - _FIRST)
    drift = (second - expected) * 1e6 / (4 * rate)
    if abs(drift) > 2000:
        raise ValueError("Unstable marker timing. Check the capture rate.")
    shifted = False
    if mode == "Roaming":
        expected = first + round((_LAST - _FIRST) * capture_rate)
        margin = round(0.04 * rate)
        last = find(2, expected - margin, expected + margin)
        shifted = abs(last - expected) > 0.012 * rate
    return first, capture_rate, drift, shifted


def _reject_dropouts(audio, rate):
    # Test original samples before windowing, including across cycle boundaries.
    edges = np.r_[0, np.flatnonzero(np.diff(audio)) + 1, len(audio)]
    if np.max(np.diff(edges)) >= rate // 100:
        raise ValueError("Dropout in test audio. Check the recorder and repeat.")


def _powers(frame):
    # Each slice is one clock-corrected second. Its FFT bins remain 1 Hz apart
    # even when the phone clock needs a different number of samples per cycle.
    spectrum = np.fft.rfft(frame * np.hanning(len(frame)), norm="forward")
    bins = np.ceil(_EDGES).astype(int)
    return np.add.reduceat(abs(spectrum[: bins[-1]]) ** 2, bins[:-1])


def _noise_survey(samples, rate, mode, side):
    first, capture_rate, drift, shifted = _markers(samples, rate, mode, side)
    silence = samples[first - rate // 10 : first - rate // 100]
    dc = silence.mean()
    floor = acoustics._rms_db(silence - dc)
    warnings = []

    def at(seconds):
        return first + round((seconds - _FIRST) * capture_rate)

    _reject_dropouts(samples[at(0.8) : at(3.8)], rate)
    plateaus = [samples[at(0.8 + i) : at(1.8 + i)] - dc for i in range(3)]
    # Compare the same part of each identical cycle, clear of fades and tails.
    a, b, c = [acoustics._rms_db(p[rate // 5 : -rate // 10]) for p in plateaus]
    step_error = b - (a + c) / 2 - _STEP
    if abs(step_error) > 0.5:
        warnings.append(_COMPRESSION)
    if abs(a - c) > 0.5:
        warnings.append(_GAIN)
    if shifted:
        warnings.append(_MOTION)
    if abs(drift) > 500:
        warnings.append(_DRIFT)

    roaming = mode == "Roaming"
    if roaming:
        _reject_dropouts(samples[at(_SCAN.start) : at(_SCAN.stop)], rate)
        frames = [samples[at(i) : at(i + 1)] - dc for i in _SCAN]
        signal = min(a, b, c, *(acoustics._rms_db(p) for p in frames))
    else:
        frames = [p / 10 ** (db / 20) for p, db in zip(plateaus, _STEPS)]
        signal = min(a, b, c)
    snr = signal - floor
    if snr < 6 or signal < -110:
        raise ValueError("Insufficient signal above the noise floor. Check the recording.")
    if snr < 20:
        warnings.append(_NOISY)
    peak = float(np.max(abs(samples)))
    if peak >= 0.999:
        warnings.append(_CLIP)

    # Average energy first, never dB. Spread describes variation along this
    # pass, not the precision of an SPL reading or a count of physical seats.
    ratios = np.array([_powers(p) for p in frames]) / _powers(_pink(rate))
    levels = _band_db(ratios.mean(axis=0))
    if roaming:
        low, high = np.percentile(_band_db(ratios), [10, 90], axis=0)
        spread = (high - low).tolist()
    else:
        spread = [0.0] * len(BANDS)
    return dict(
        levels=levels.tolist(),
        spread=spread,
        snr=snr,
        peak=float(acoustics._db(peak)),
        drift=drift,
        step_error=step_error,
        warnings=warnings,
    )


def analyze(samples, rate, mode, side):
    """Analyze bounded mono samples. Results contain no audio or identifiers."""
    _check(mode, side, rate)
    audio = np.asarray(samples)
    if (
        audio.dtype.kind not in "iuf"
        or audio.ndim != 1
        or not 3.9 * rate <= len(audio) <= 40 * rate
    ):
        raise ValueError("Expected a complete mono recording up to 40 seconds.")
    audio = audio.astype(float, copy=False)
    if not np.isfinite(audio).all() or np.max(abs(audio)) > 1:
        raise ValueError("Expected finite normalized mic samples between −1 and 1.")
    if mode == "Guided":
        return _guided(audio, rate, side)
    return _noise_survey(audio, rate, mode, side)


def simulate(mode, side, variant=0):
    """Return deterministic mono test data. Only explicit callers create audio."""
    if type(variant) is not int or not 0 <= variant <= 30:
        raise ValueError("Choose a simulated variant from 0 to 30.")
    rate = 48000
    source = stimulus(mode, side, rate)
    rng = np.random.default_rng(89 + variant)
    capture = rng.normal(0, 1e-6, len(source))
    for channel in range(2):
        signal = source[:, channel]
        if not signal.any():
            continue
        # Vary a short reflection with placement, then smoothly with motion.
        echo = 0.12 + 0.04 * (variant % 5)
        delay = round((0.004 + 0.0003 * variant + 0.0005 * channel) * rate)
        reflected = np.roll(signal, delay).astype(float)
        reflected[:delay] = 0
        reflected *= echo
        if mode == "Roaming":
            path = reflected[_SCAN.start * rate : _SCAN.stop * rate]
            path *= 1 + 0.75 * np.sin(np.linspace(0, 6 * np.pi, len(path)))
        capture += (0.8 - 0.08 * channel) * (signal + reflected)
    return capture, rate
