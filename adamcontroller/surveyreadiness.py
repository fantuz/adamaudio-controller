"""Compare survey conditions. Never infer a room change from a monitor setting."""

from datetime import datetime
from time import monotonic

from . import pairreview
from .presets import display

_CONTROLS = (
    "model",
    "input",
    "voicing",
    "level",
    "delay",
    "bass",
    "desk",
    "presence",
    "treble",
    "mute",
    "sleep",
    "application",
    "bootloader",
)


def _display(key, value):
    if value is None:
        return "Unknown"
    if key == "sleep":
        return "Asleep" if value else "Awake"
    return display(key, value)


def compare(binding, before, after):
    """Only compare private readings bound to the same ordered monitors and source."""
    for doc in (before, after):
        if doc is not None:
            binding.validate(doc)
    if before is None and after is None:
        return [], "Monitor conditions unknown. Read a connected pair or review survey takes below."
    if before and after:
        if datetime.fromisoformat(before["created"]) > datetime.fromisoformat(after["created"]):
            raise ValueError("Before is newer than After. Check the snapshot dates.")
    rows = []
    for i, slot in enumerate(binding.slots):
        for key in _CONTROLS:
            old, new = (doc["readings"][i][key] if doc else None for doc in (before, after))
            state = pairreview.difference(key, new, old) if before and after else "One stage"
            if state != "Changed":
                if (before and old is None) or (after and new is None):
                    state = "Unknown"
                elif key in ("mute", "sleep") and (old or new):
                    state = "Check"
            rows.append(
                (state, slot, pairreview.FIELDS[key], _display(key, old), _display(key, new))
            )
    priorities = ("Changed", "Check", "Unknown", "One stage", "Matched")
    rows.sort(key=lambda r: priorities.index(r[0]))
    if any(r[0] == "Changed" for r in rows):
        note = (
            "Conditions changed. Check the highlighted settings before interpreting a difference."
        )
    elif any(r[0] == "Check" for r in rows):
        note = "A monitor was muted or asleep. Check the setup for both stages."
    elif not (before and after):
        note = "Only one stage available. Read the other stage to compare."
    elif any(r[0] == "Unknown" for r in rows):
        note = "No known difference. Missing fields prevent a complete comparison."
    else:
        note = "Digital settings matched when read. Recheck physical controls and routing."
    return rows, note


def measurement_hint(report, task):
    """Summarize the existing evidence rules without pooling different sources or rates."""
    name = " · ".join(task[k] for k in ("mode", "zone", "side"))
    places = [
        place
        for place in report["locations"]
        if all(place[k] == task[k] for k in ("mode", "zone", "side"))
    ]
    if not places:
        return f"{name} · No takes. Select a target on Capture or open a survey."
    if len(places) > 1:
        return (
            f"{name} · Different sources, sample rates or processing. Review each setup separately."
        )
    place = places[0]
    counts = [
        f"{stage} {place[stage.lower()]['distinct'] if place[stage.lower()] else 0}"
        for stage in ("Before", "After")
    ]
    prefix = " · ".join((name, place["origin"], *counts))
    band = min(
        place["bands"],
        key=lambda b: ("Withheld", "Indicative", "Repeatable").index(b["confidence"]),
    )
    missing = [stage for stage in ("Before", "After") if not place[stage.lower()]]
    hint = f"Missing {missing[0]}. " if missing else ""
    return f"{prefix} distinct takes. {hint}{band['confidence']}. {band['note']}"


def phone_hint(server):
    if server is None:
        return "Phone off. Use the Phone tab only if needed."
    steps = server.connection_steps()
    if "/display" not in steps:
        if "/task" in steps:
            return "Selection requested. Display unconfirmed. Refresh on the phone."
        return "Paired. Waiting for the selection." if "/pair" in steps else "Awaiting pairing."
    if monotonic() >= steps["/display"] + 60:
        return "Previous display receipt is over a minute old. Refresh on the phone."
    elapsed = max(0, steps["/display"] - steps["/task"]) * 1000
    return (
        f"Phone displayed the selection · {elapsed:.0f} ms including rendering. Check both screens."
    )


def rehearse():
    """Exercise the real marker and quality checks in memory, never opening a device."""
    import numpy as np

    from . import survey, survey_signal

    source = survey_signal.stimulus("Check", "Left")[:, 0].astype(float)
    rate = 48000
    size = round(len(source) * 1.00085)
    drift = np.fft.irfft(np.fft.rfft(source), size) * size / len(source)
    noise = source.copy()
    floor = source[2 * rate : round(2.5 * rate)].std() / 4
    noise[: round(0.4 * rate)] = np.random.default_rng(1).normal(0, floor, round(0.4 * rate))
    clip = source.copy()
    clip[rate] = 1
    interrupted = source.copy()
    interrupted[rate : rate + 960] = 0
    results = []
    for name, samples in (
        ("Reference", source),
        ("Clock drift", drift),
        ("Noise", noise),
        ("Clipping", clip),
        ("Interruption", interrupted),
    ):
        try:
            info = survey_signal.analyze(samples, rate, "Check", "Left")
        except ValueError as exc:
            if name != "Interruption" or "Dropout" not in str(exc):
                raise
            results.append("Interruption rejected")
            continue
        problems = survey.blockers(dict(info, processing="off"))
        observed = {
            "Reference": not problems,
            "Clock drift": bool(problems) and abs(info["drift"] - 850) < 15,
            "Noise": bool(problems) and info["snr"] < 20,
            "Clipping": bool(problems) and info["peak"] == 0,
        }
        if not observed.get(name):
            raise ValueError(f"{name} did not produce the expected result.")
        values = {
            "Reference": "clean",
            "Clock drift": f"{info['drift']:+.0f} ppm",
            "Noise": f"{info['snr']:.1f} dB SNR",
            "Clipping": "0 dBFS",
        }
        results.append(f"{name} {values[name]}")
    return " · ".join(results)
