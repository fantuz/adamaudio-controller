"""Offline room measurements. No audio devices, LAN access or monitor writes.

Two chirps on the left channel bracket a logarithmic sweep. Their separation
measures clock drift. Their arrival provides a common acoustic reference across
takes, independent of any recording pre-roll or operating system latency.
"""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Measurement:
    side: str
    rate: int
    frequency_hz: np.ndarray
    response_db: np.ndarray  # dB relative to digital stimulus, with mic correction
    phase_deg: np.ndarray  # wrapped, strongest arrival's delay removed
    impulse_ms: np.ndarray
    impulse: np.ndarray  # signed, normalized to largest arrival
    decay_ms: np.ndarray
    decay_db: np.ndarray  # broadband reverse-integrated energy
    waterfall_ms: np.ndarray
    waterfall_db: np.ndarray  # time x frequency, relative to response peak
    delay_ms: float | None  # relative to left reference, undefined for both
    polarity: int  # sign of direct impulse, zero for ambiguous measurements
    level_dbfs: float  # unweighted mic RMS over sweep
    noise_dbfs: float  # unweighted mic RMS before reference
    peak_dbfs: float
    snr_db: float
    clock_ppm: float
    reflections: tuple[tuple[float, float], ...]  # ms and dB relative to arrival
    warnings: tuple[str, ...]


# Times in seconds relative to the start of the first timing chirp.
_SWEEP_START = 0.38
_SWEEP_LENGTH = 2.55
_CUE_GAP = 3.73


def _samples(seconds, rate):
    return round(seconds * rate)


def _db(amplitude):
    return 20 * np.log10(np.maximum(amplitude, 1e-9))


def _rms_db(samples):
    return float(_db(np.sqrt(np.mean(samples**2))))


def _tones(rate, side, level_dbfs):
    if rate not in (44100, 48000) or side not in ("Left", "Right", "Both"):
        raise ValueError("Use 44.1 or 48 kHz and Left, Right or Both.")
    if not -90 <= level_dbfs <= -12:
        raise ValueError("Choose a sweep peak between −90 and −12 dBFS.")
    amplitude = 10 ** (level_dbfs / 20)
    t = np.arange(_samples(0.08, rate)) / rate
    # Downward chirps have low cross-correlation with the rising sweep.
    cue = amplitude * np.sin(2 * np.pi * (8500 * t - 48000 * t**2))
    t = np.arange(_samples(_SWEEP_LENGTH, rate)) / rate
    k = np.log(21000 / 16) / _SWEEP_LENGTH
    sweep = amplitude * np.sin((2 * np.pi * 16 / k) * np.expm1(k * t))
    length = _samples(0.008, rate)
    fade = np.sin(np.linspace(0, np.pi / 2, length)) ** 2
    for tone in (cue, sweep):
        tone[:length] *= fade
        tone[-length:] *= fade[::-1]
    return cue, sweep


def stimulus(rate=48000, side="Left", level_dbfs=-36.0):
    """Return 4.4 s of stereo float32 audio. Both timing cues always use Left."""
    cue, sweep = _tones(rate, side, level_dbfs)
    audio = np.zeros((_samples(4.4, rate), 2), dtype=np.float32)
    first = _samples(0.4, rate)
    for start in (first, first + _samples(_CUE_GAP, rate)):
        audio[start : start + len(cue), 0] = cue
    start = first + _samples(_SWEEP_START, rate)
    channels = {"Left": [0], "Right": [1], "Both": [0, 1]}[side]
    audio[start : start + len(sweep), channels] = sweep[:, None]
    return audio


def _fft_length(n):
    return 1 << (n - 1).bit_length()


def _find_cue(audio, cue, lo, hi):
    """Normalized matched filter over valid start offsets, accepting inverted polarity."""
    hi = min(hi, len(audio) - len(cue))
    if lo > hi:
        raise ValueError("Recording ended before both left reference chirps.")
    block = audio[lo : hi + len(cue)]
    n = _fft_length(len(block))
    corr = np.fft.irfft(np.fft.rfft(block, n) * np.fft.rfft(cue, n).conj(), n)
    energy = np.concatenate(([0.0], np.cumsum(block**2)))
    power = energy[len(cue) :] - energy[: -len(cue)]
    score = np.abs(corr[: len(power)]) / np.sqrt(np.maximum(power, 1e-15) * np.sum(cue**2))
    peak = int(np.argmax(score))
    if score[peak] < 0.16:
        raise ValueError("Missing left reference chirp. Check the left output and mic routing.")
    return lo + peak


def _has_dropout(segment, rate, drift, dc):
    # Check original ADC samples. Resampling can turn a silent gap into a
    # nonconstant signal. Leave room for the fades and L/R arrival difference.
    capture_rate = rate * (1 + drift)
    start = _samples(_SWEEP_START + 0.04, capture_rate)
    stop = _samples(_SWEEP_START + _SWEEP_LENGTH - 0.04, capture_rate)
    sweep = segment[start:stop]
    # Find constant runs of at least 10 ms regardless of buffer boundaries.
    edges = np.r_[0, np.flatnonzero(np.diff(sweep)) + 1, len(sweep)]
    held = sweep[edges[:-1][np.diff(edges) >= _samples(0.01, rate)]]
    return np.any((abs(held) < 0.01) | (abs(held - dc) < 0.01))


def _align(audio, rate, cue):
    centered = audio - np.mean(audio[: _samples(0.08, rate)])
    gap = _samples(_CUE_GAP, rate)
    margin = _samples(0.012, rate)
    first = _find_cue(
        centered,
        cue,
        _samples(0.1, rate),
        min(_samples(2.6, rate), len(audio) - gap - len(cue) + margin),
    )
    last = _find_cue(centered, cue, first + gap - margin, first + gap + margin)
    segment = audio[first:last]
    drift = len(segment) / gap - 1
    if abs(drift) > 0.002:
        raise ValueError("Reference timing is unstable. Check the input and output clocks.")
    noise = audio[first - _samples(0.1, rate) : first - _samples(0.01, rate)]
    dc = np.mean(noise)
    dropout = _has_dropout(segment, rate, drift, dc)
    if len(segment) != gap:
        # Periodic resampling between identical chirps avoids high-frequency
        # attenuation from linear interpolation. The sweep is well inside.
        segment = np.fft.irfft(np.fft.rfft(segment), gap) * gap / len(segment)
    cue_change = _rms_db(centered[last : last + len(cue)]) - _rms_db(
        centered[first : first + len(cue)]
    )
    return segment - dc, _rms_db(noise - dc), drift * 1e6, cue_change, dropout


def _deconvolve(segment, sweep, rate):
    start = _samples(_SWEEP_START, rate)
    pre = _samples(0.14, rate)
    y = segment[start - pre : start + len(sweep) + _samples(0.7, rate)]
    n = _fft_length(len(y))
    ref = np.fft.rfft(sweep, n)
    power = abs(ref) ** 2
    inverse = ref.conj() / (power + 1e-6 * power.max())
    # Taper the inverse outside the analysis band where excitation is weak.
    hz = np.fft.rfftfreq(n, 1 / rate)
    inverse *= np.clip(hz / 12, 0, 1) * np.clip((21000 - hz) / 1000, 0, 1)
    ir = np.fft.irfft(np.fft.rfft(y, n) * inverse, n)
    radius = _samples(0.03, rate)
    arrivals = ir[pre - radius : pre + radius]
    offset = int(np.argmax(abs(arrivals))) - radius
    peak = pre + offset
    floor = np.mean(ir[peak + _samples(0.56, rate) : peak + _samples(0.65, rate)] ** 2)
    if ir[peak] ** 2 < 64 * max(floor, np.mean(arrivals**2)) or abs(ir[peak]) < 1e-9:
        raise ValueError("No clear sweep arrival. Check the selected output and mic.")
    return ir, peak, offset, floor


def _correction(correction, hz):
    if correction is None:
        return np.zeros_like(hz)
    freq, db = (np.asarray(v, dtype=float) for v in correction)
    if (
        freq.ndim != 1
        or db.shape != freq.shape
        or len(freq) < 2
        or not np.isfinite(freq).all()
        or not np.isfinite(db).all()
        or freq[0] <= 0
        or np.any(np.diff(freq) <= 0)
        or np.any(abs(db) > 120)
    ):
        raise ValueError("Use ascending positive mic frequencies and finite dB corrections.")
    return np.interp(np.log(hz), np.log(freq), db)


def _spectra(ir, peak, rate, correction):
    """1/12-octave band powers and cumulative spectral decay at 20 ms intervals."""
    hz = np.geomspace(20, 20000, 241)
    adjustments = _correction(correction, hz)
    pre = _samples(0.10, rate)
    taper = _samples(0.025, rate)
    window = ir[peak - pre : peak + _samples(0.55, rate)].copy()
    window[:taper] *= np.hanning(2 * taper)[:taper]
    window[-taper:] *= np.hanning(2 * taper)[taper:]
    n = _fft_length(len(window))
    bins = np.fft.rfftfreq(n, 1 / rate)
    band = 2 ** (1 / 24)
    lo = np.searchsorted(bins, np.maximum(20, hz / band))
    hi = np.maximum(lo + 1, np.searchsorted(bins, np.minimum(20000, hz * band)))
    times = np.arange(0, 301, 20)
    curves = []
    fade_size = _samples(0.008, rate)
    fade = np.hanning(2 * fade_size)[:fade_size]
    for ms in times:
        if ms:
            end = pre + _samples(ms / 1000, rate)
            window[: end - fade_size] = 0
            window[end - fade_size : end] *= fade
        spectrum = np.fft.rfft(window, n)
        if ms == 0:
            aligned = spectrum * np.exp(2j * np.pi * bins * pre / rate)
            phase = np.angle(np.interp(hz, bins, aligned), deg=True)
        powers = np.concatenate(([0.0], np.cumsum(abs(spectrum) ** 2)))
        gain = np.sqrt((powers[hi] - powers[lo]) / (hi - lo))
        curves.append(_db(gain) + adjustments)
    return hz, curves[0], phase, times, np.array(curves) - curves[0].max()


def _time_data(ir, peak, rate, floor):
    pre, post = _samples(0.002, rate), _samples(0.06, rate)
    times = np.arange(-pre, post) * 1000 / rate
    impulse = ir[peak - pre : peak + post] / abs(ir[peak])
    # Distinct strong arrivals in the first 50 ms. These are candidates,
    # including possible ringing, not inferred wall distances.
    direct = abs(ir[peak])
    echoes = abs(ir[peak : peak + _samples(0.05, rate)]).copy()
    spacing = _samples(0.001, rate)
    echoes[:spacing] = 0
    reflections = []
    for _ in range(5):
        i = int(np.argmax(echoes))
        if echoes[i] < max(0.02 * direct, 6 * np.sqrt(floor)):
            break
        reflections.append((i * 1000 / rate, float(_db(echoes[i] / direct))))
        echoes[i - spacing : i + spacing + 1] = 0
    tail = ir[peak : peak + _samples(0.55, rate)]
    energy = np.cumsum((tail**2 - floor)[::-1])[::-1]
    decay_ms = np.arange(501)
    steps = np.rint(decay_ms * rate / 1000).astype(int)
    energy = np.minimum.accumulate(energy[steps])
    decay = 10 * np.log10(np.maximum(energy / max(energy[0], 1e-18), 1e-9))
    return times, impulse, decay_ms, decay, tuple(sorted(reflections))


def analyze(capture, rate=48000, side="Left", level_dbfs=-36.0, *, correction=None):
    """Analyze a mono capture, rejecting missing cues, silence and unusable takes.

    Mic correction is (frequency_hz, additive_db) and affects magnitude curves
    only. All level diagnostics are uncalibrated digital dBFS.
    """
    cue, sweep = _tones(rate, side, level_dbfs)
    audio = np.asarray(capture, dtype=float)
    if audio.ndim != 1 or not 3.9 * rate <= len(audio) <= 10 * rate:
        raise ValueError("Expected a complete mono sweep recording (3.9–10 seconds).")
    if not np.all(np.isfinite(audio)) or np.max(abs(audio)) > 1.001:
        raise ValueError("Expected finite normalized mic samples in the range −1 to 1.")
    peak_dbfs = float(_db(np.max(abs(audio))))
    segment, noise_dbfs, clock_ppm, cue_change, dropout = _align(audio, rate, cue)
    start = _samples(_SWEEP_START, rate)
    recorded = segment[start : start + len(sweep)]
    level = _rms_db(recorded)
    snr = level - noise_dbfs
    if snr < 6 or level < -110:
        raise ValueError("Insufficient sweep signal above the noise floor. Check mic routing.")
    if dropout:
        raise ValueError("Dropout in sweep. Check mic processing and audio buffers.")
    ir, peak, offset, floor = _deconvolve(segment, sweep, rate)
    hz, response, phase, waterfall_ms, waterfall_db = _spectra(ir, peak, rate, correction)
    times, impulse, decay_ms, decay, echoes = _time_data(ir, peak, rate, floor)
    warnings = []
    if peak_dbfs >= _db(0.999):
        warnings.append("Possible mic clipping. Reduce gain and repeat.")
    if snr < 20:
        warnings.append("Low signal-to-noise ratio. Reduce background noise and repeat.")
    if abs(clock_ppm) > 500:
        warnings.append("Large clock drift. Check input and output sample rates.")
    if abs(cue_change) > 3:
        warnings.append("Reference level changed. Disable automatic gain and repeat.")
    return Measurement(
        side=side,
        rate=rate,
        frequency_hz=hz,
        response_db=response,
        phase_deg=phase,
        impulse_ms=times,
        impulse=impulse,
        decay_ms=decay_ms,
        decay_db=decay,
        waterfall_ms=waterfall_ms,
        waterfall_db=waterfall_db,
        delay_ms=None if side == "Both" else offset * 1000 / rate,
        polarity=0 if side == "Both" else int(np.sign(ir[peak])),
        level_dbfs=level,
        noise_dbfs=noise_dbfs,
        peak_dbfs=peak_dbfs,
        snr_db=snr,
        clock_ppm=clock_ppm,
        reflections=echoes,
        warnings=tuple(warnings),
    )


def average_response(measurements):
    """Equal-weight spatial power mean. Use a single side and frequency grid."""
    items = list(measurements)
    if not items:
        raise ValueError("Choose at least one measurement to average.")
    first = items[0]
    if any(
        item.side != first.side or not np.array_equal(item.frequency_hz, first.frequency_hz)
        for item in items[1:]
    ):
        raise ValueError("Average the same channel and frequency grid across positions.")
    powers = [10 ** (item.response_db / 10) for item in items]
    return first.frequency_hz.copy(), 10 * np.log10(np.mean(powers, axis=0))


def _room_ir(rate, channel, position):
    """Deterministic example with an LF roll-off, room modes and discrete echoes."""
    rng = np.random.default_rng([channel, position])
    direct = _samples(0.006 + 0.00075 * channel + (1 - 2 * channel) * 0.00009 * position, rate)
    t = np.arange(_samples(0.6, rate)) / rate
    h = np.zeros(direct + len(t))
    tail = h[direct:]
    tail[0] = 1
    cutoff = 2 * np.pi * 37
    tail -= cutoff / rate * np.exp(-cutoff * t)
    for delay, gain in ((0.0032, 0.19), (0.0075, -0.13), (0.014, 0.08)):
        tail[_samples(delay + 0.00025 * position + 0.0004 * channel, rate)] += gain
    for freq, strength in ((63, 0.0011), (112, -0.0005), (197, 0.0004)):
        tail += strength * rng.uniform(0.5, 1.3) * np.sin(2 * np.pi * freq * t) * np.exp(-15 * t)
    tail += rng.normal(0, 0.002, len(t)) * np.exp(-20 * t) * (t > 0.01)
    return h * (0.60 if channel else 0.75)


def simulate(rate=48000, side="Left", position=0, level_dbfs=-36.0):
    """Return a synthetic mic capture at one of five positions. Never plays sound."""
    if not isinstance(position, int) or not 0 <= position <= 4:
        raise ValueError("Choose a simulated position from 0 to 4.")
    stereo = stimulus(rate, side, level_dbfs)
    mic = np.random.default_rng(120 + position).normal(0, 1e-5, len(stereo))
    for channel in (0, 1):
        if not np.any(stereo[:, channel]):
            continue
        h = _room_ir(rate, channel, position)
        n = _fft_length(len(h) + len(stereo) - 1)
        output = np.fft.rfft(stereo[:, channel].astype(float), n) * np.fft.rfft(h, n)
        mic += np.fft.irfft(output, n)[: len(stereo)]
    return mic
