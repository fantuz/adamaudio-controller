"""Redacted snapshots of verified state. No endpoints, command arguments or audio."""

import json
from pathlib import Path
from time import perf_counter_ns

from .lab import CHOICES, validate_frame
from .models import active_model

FORMAT = "adam-controller/replay-1"
LIMIT = 600
MAX_MS = 1_800_000
MAX_BYTES = 1_048_576
ACTIONS = frozenset(
    """demo connect connect_single step set_dim set_level set_mute set_sleep set_input
    set_voicing identify channel_mute solo trim_channel set_brightness panel_apply
    panel_restore panel_read read_brightness preset_read preset_apply device_info
    poll wake_verified mute_verified enable lock other""".split()
)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated key in recording.")
    return result


def validate(data):
    if (
        not isinstance(data, dict)
        or data.keys() != {"format", "models", "frames"}
        or data["format"] != FORMAT
    ):
        raise ValueError("Choose a controller replay file.")
    models, frames = data["models"], data["frames"]
    if (
        not isinstance(models, list)
        or len(models) not in (1, 2)
        or any(not isinstance(m, str) or active_model(m) != m for m in models)
        or not isinstance(frames, list)
        or not 1 <= len(frames) <= LIMIT
    ):
        raise ValueError("Unsupported models or recording length.")
    previous = 0
    for i, frame in enumerate(frames):
        if not isinstance(frame, dict) or frame.keys() != {"ms", "action", "failed", "values"}:
            raise ValueError("Invalid recording frame.")
        ms, action, states = frame["ms"], frame["action"], frame["values"]
        if (
            type(ms) is not int
            or not previous <= ms <= MAX_MS
            or type(frame["failed"]) is not bool
            or not isinstance(action, str)
            or (i == 0 and (ms or action != "start" or frame["failed"]))
            or (i > 0 and action not in ACTIONS)
            or not isinstance(states, list)
            or len(states) != len(models)
            or (frame["failed"] and states != frames[i - 1]["values"])
        ):
            raise ValueError("Invalid time, action or monitor count.")
        for state in states:
            validate_frame(state)
        previous = ms
    return data


def load_recording(path):
    with Path(path).open("rb") as src:
        content = src.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("Recording exceeds 1 MiB.")
    try:
        return validate(json.loads(content.decode("utf-8-sig"), object_pairs_hook=_unique))
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid replay. Choose an unmodified recording.") from exc


def save_recording(path, data):
    encoded = json.dumps(validate(data), separators=(",", ":"), allow_nan=False)
    Path(path).write_text(encoded, encoding="utf-8")


def _states(log):
    states = []
    for i, c in enumerate(log.channels):
        values = dict(log.panel.get(i, {}).get("values", {}))
        values.update(mute=5 if c["mute"] else 1, sleep=int(c["sleep"]))
        for key in ("input", "voicing"):
            values[key] = {name: raw for raw, name in CHOICES[key].items()}[c[key]]
        if c["trim_db"] is not None:
            values["level"] = int(2 * c["trim_db"])
        validate_frame(values)
        states.append(values)
    return states


class Recorder:
    """One opt-in take in memory. Stop before changing connections or identities."""

    def __init__(self):
        self.data = None
        self.active = False
        self.reason = ""

    def start(self, log):
        if not log.channels or log.stale:
            raise ValueError("Wait for verified readings before recording.")
        models = [c["model"] for c in log.channels]
        first = dict(ms=0, action="start", failed=False, values=_states(log))
        self.data = validate(dict(format=FORMAT, models=models, frames=[first]))
        self.origin = perf_counter_ns()
        self.reason = ""
        self.active = True

    def stop(self, reason="Recording stopped."):
        if self.active:
            self.active = False
            self.reason = reason

    def check_time(self):
        elapsed = (perf_counter_ns() - self.origin) // 1_000_000
        if elapsed >= MAX_MS:
            self.stop("Reached 30 minutes.")
        return elapsed

    def capture(self, log, action, failed=False):
        if not self.active:
            return
        elapsed = self.check_time()
        if not self.active:
            return
        frames = self.data["frames"]
        previous = frames[-1]
        if self.data["models"] != [c["model"] for c in log.channels]:
            self.stop("Model changed.")
            return
        try:
            values = previous["values"] if failed else _states(log)
        except (ValueError, KeyError):
            self.stop("A reading was outside the replay profile.")
            return
        if action == "poll" and previous["failed"] == failed and values == previous["values"]:
            return
        frames.append(dict(ms=elapsed, action=action, failed=failed, values=values))
        if len(frames) >= LIMIT:
            self.stop("Reached 600 frames.")
