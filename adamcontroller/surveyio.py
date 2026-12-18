"""File and phone adapters. Analysis retains only the derived survey record."""

import io
import wave
from pathlib import Path

import numpy as np

from . import survey, survey_signal

DURATION = {"Check": 5, "Guided": 4.4, "Roaming": 24}


def target(mode="Check", side="Left", zone=None, stage="Before"):
    if (
        mode not in survey.LOCATIONS
        or side not in survey_signal.SIDES
        or stage not in survey.STAGES
    ):
        raise ValueError("Choose a valid survey target.")
    choices = survey.LOCATIONS[mode]
    if zone is None:
        zone = choices[0]
    if zone not in choices:
        raise ValueError("Select a location available in this measurement mode.")
    return dict(mode=mode, side=side, zone=zone, stage=stage)


def sequence(mode, stage):
    return [
        target(mode, side, zone, stage)
        for zone in survey.LOCATIONS[mode]
        for side in survey_signal.SIDES
    ]


def missing(rows, mode, stage):
    """Only clean, independent observations count toward completion."""
    completed = {
        (row["zone"], row["side"])
        for row in rows
        if row["mode"] == mode and row["stage"] == stage and not survey.blockers(row)
    }
    return [t for t in sequence(mode, stage) if (t["zone"], t["side"]) not in completed]


def record(task, samples, rate, processing, origin):
    info = target(**task)
    analysis = survey_signal.analyze(samples, rate, info["mode"], info["side"])
    if processing != "off":
        analysis["warnings"].append(
            "Voice processing is active." if processing == "on" else "Voice processing is unknown."
        )
    return survey.validate(
        [dict(info, origin=origin, processing=processing, rate=rate, **analysis)]
    )[0]


def example(task):
    info = target(**task)
    modes = survey.LOCATIONS[info["mode"]]
    variant = modes.index(info["zone"]) + (8 if info["stage"] == "After" else 0)
    samples, rate = survey_signal.simulate(info["mode"], info["side"], variant)
    return record(info, samples, rate, "off", "Demo")


def read_wav(path, task):
    """Reject ambiguous sources. No per-take normalization or channel mixing."""
    try:
        with survey._path(path).open("rb") as stream:
            data = stream.read(4_000_001)
        if len(data) > 4_000_000:
            raise ValueError("Use a mono recording up to 40 seconds.")
        with wave.open(io.BytesIO(data), "rb") as wav:
            rate = wav.getframerate()
            n = wav.getnframes()
            if (
                wav.getnchannels() != 1
                or wav.getsampwidth() != 2
                or rate not in (44100, 48000)
                or not 3.9 * rate <= n <= 40 * rate
            ):
                raise ValueError(
                    "Use a 44.1 or 48 kHz mono 16-bit PCM WAV lasting 3.9 to 40 seconds."
                )
            raw = wav.readframes(n)
            if len(raw) != 2 * n:
                raise ValueError("Recording is incomplete.")
    except (OSError, wave.Error, EOFError, OverflowError) as exc:
        raise ValueError("Cannot read this recording. Choose a complete PCM WAV.") from exc
    return record(
        task, np.frombuffer(raw, dtype="<i2").astype(float) / 32768.0, rate, "unknown", "File"
    )


def write_new(path, suffix, data):
    name = survey._path(Path(path))
    if name.suffix.lower() != suffix:
        raise ValueError(f"Choose a new {suffix} file.")
    try:
        with name.open("xb") as output:
            output.write(data)
    except FileExistsError:
        raise ValueError("Choose a new filename. Existing files are preserved.") from None
    except OSError:
        raise ValueError("Cannot save here. Choose a writable local folder.") from None


def write_signal(path, task):
    info = target(**task)
    audio = survey_signal.stimulus(info["mode"], info["side"])
    if (
        audio.shape != (int(48000 * DURATION[info["mode"]]), 2)
        or not np.isfinite(audio).all()
        or np.max(abs(audio)) > 10 ** (-36 / 20) + 1e-7
    ):
        raise ValueError("Signal exceeded its output limits.")
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        wav.writeframes(np.trunc(audio * 32768).astype("<i2").tobytes())
    write_new(path, ".wav", out.getvalue())


def write_page(path):
    from .phonepage import PAGE

    write_new(path, ".html", PAGE)
