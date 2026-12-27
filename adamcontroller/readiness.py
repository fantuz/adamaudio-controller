"""Small, repeatable checks on private in-memory fixtures. No Qt or device access."""

from datetime import datetime, timezone
from functools import partial
from platform import machine, system
from time import perf_counter

import numpy as np

from . import __version__
from .models import active_model
from .projects import Project
from .response import Curve
from .scenes import Comparison, apply, capture, preview
from .stereoreview import Pair, assessment
from .studio import MAX_HISTORY, PAIR_MODELS, SUB_MODELS, Studio
from .studioqualification import STAGES, build_bundle, empty_progress, recovery_round_trip
from .timeline import Cue, Timeline

DEFERRED = (
    "Physical speakers, subwoofers and restore readback",
    "Microphone, playback and room acoustics",
    "Physical MIDI and Home Assistant deployment",
    "Visible flicker and screen reader announcements",
)


def _require(condition):
    # Frozen builds may run with Python assertions disabled.
    if not condition:
        raise ValueError("Unexpected result")


def _blocked(operation, *args):
    try:
        operation(*args)
    except ValueError:
        return
    raise ValueError("Expected operation to be blocked")


def _controls(model):
    _require(active_model(model) == model)
    studio = Studio()
    pair = studio.add_room("Test", (model,)).pairs[0]
    before = pair.current
    studio.apply(pair.id, "step", -1)
    _require((pair.left, pair.right) == (before.left - 1, before.right - 1))
    studio.apply(pair.id, "step", 1)
    _require(pair.current == before)
    studio.apply(pair.id, "mute", True)
    _require(pair.muted)
    studio.apply(pair.id, "mute", False)
    studio.apply(pair.id, "dim", True)
    _require(pair.dimmed and pair.left < before.left and pair.right < before.right)
    studio.apply(pair.id, "dim", False)
    _require(pair.current == before)
    studio.configure(pair.id, -1, 0, 0)
    limit = pair.current
    _blocked(studio.apply, pair.id, "step", 1)
    _require(pair.current == limit)
    studio.undo(pair.id)
    _require(pair.current == before)
    return "0.5 dB steps, mute, Dim, ceiling and undo"


def _boundaries():
    _require(set(PAIR_MODELS) == {"A4V", "A44H", "A7V", "A77H", "A8H"})
    _require(set(SUB_MODELS) == {"Sub8 PRO", "Sub10 PRO"})
    studio = Studio()
    for sub in SUB_MODELS:
        _require(active_model(sub) is None)
        _blocked(studio.add_room, sub, (sub,))
    room = studio.add_room("Sub test", ("A7V",), SUB_MODELS)
    _require(studio.targets(room.id) == tuple(room.pairs) and len(room.pairs) == 1)
    return "Sub8 PRO and Sub10 PRO excluded from writes"


def _linked():
    studio = Studio()
    group = studio.groups[0]
    left, right = studio.targets(group.id)
    studio.configure(right.id, -1, 0, 0)
    baseline = studio.document()
    _blocked(studio.apply, group.id, "step", 1)
    _require(studio.document() == baseline)
    initial = (left.current, right.current)
    for _ in range(100):
        studio.apply(group.id, "step", -1)
        studio.apply(group.id, "step", 1)
    _require(initial == (left.current, right.current))
    _require(all(len(pair.checkpoints) == MAX_HISTORY for pair in (left, right)))
    return "200 steps, no drift and a blocked group raise"


def _scenes():
    original = Studio()
    source = original.document()
    studio = Project.from_studio(original).studio
    target, other = studio.add_room("Twins", ("A7V", "A7V")).pairs
    start = target.current
    a = capture(studio, target.id, "A")
    reviewed = preview(studio, a)
    studio.apply(target.id, "mute", True)
    b = capture(studio, target.id, "B")
    _blocked(apply, studio, a, reviewed)
    _require(target.muted)
    comparison = Comparison(studio, a, b)
    comparison.switch("A")
    _require(target.current == start)
    comparison.switch("B")
    _require(target.muted)
    comparison.switch("A")
    comparison.restore()
    _require(target.muted and other.current == start and not other.checkpoints)
    _require(original.document() == source)
    return "Stale preview blocked, A/B restored, twin isolated"


def _cues():
    studio = Studio()
    pair = studio.rooms[0].pairs[0]
    start = pair.current
    a = capture(studio, pair.id, "Original")
    studio.apply(pair.id, "step", -1)
    b = capture(studio, pair.id, "Lower")
    studio.undo(pair.id)
    cues = (Cue(1, b.id), Cue(2, a.id))
    run = Timeline(studio, (a, b), cues)
    _require(run.advance(0) == [])
    _require(run.advance(1) == [cues[0]] and pair.left == start.left - 1)
    _require(run.advance(1) == [])
    _require(run.advance(5) == [cues[1]] and pair.current == start)
    _require(not run.running and run.advance(6) == [])
    return "Two cues, one late tick and no repeats"


def _reference():
    hz = np.geomspace(20, 20000, 961)
    pair = Pair(
        Curve("Reference L", hz, np.full_like(hz, 1.5), side="Left", simulated=True),
        Curve("Reference R", hz, np.zeros_like(hz), side="Right", simulated=True),
        source="reference",
    )
    result = assessment(pair)["current"]
    delta = result["left_minus_right_db"]
    _require(abs(delta - 1.5) <= 0.1 and result["suggested_db"] == {"left": -1.5, "right": 0.0})
    return f"L minus R {delta:+.2f} dB, cut Left by 1.5 dB"


def _studio_review():
    """Exercise the v4 review path without files, devices, audio or services."""
    studio = Studio()
    target_id = studio.rooms[0].id
    progress = empty_progress(studio, target_id)
    progress["reviews"] = {stage.key: "reviewed" for stage in STAGES}
    progress["recovery_verified"] = recovery_round_trip(studio)
    report = build_bundle(studio, target_id, progress)
    _require(report["target"]["models"] == ["A7V"])
    _require(len(report["stages"]) == len(STAGES))
    _require(len(report["crosswalk"]) == 22)
    _require(
        all(
            report["scope"][item] == "NOT RUN"
            for item in ("hardware", "acoustics", "microphone", "playback", "phone")
        )
    )
    return "Seven stages, 22-check crosswalk and stopped recovery"


def self_test():
    """Return only fixed labels and synthetic observations, even after failures."""
    cases = [
        *((model, partial(_controls, model)) for model in ("A4V", "A44H", "A7V", "A77H", "A8H")),
        ("Read-only subs", _boundaries),
        ("Linked pairs", _linked),
        ("Scene recall", _scenes),
        ("Cue timing", _cues),
        ("Stereo match", _reference),
        ("Studio review", _studio_review),
    ]
    rows = []
    for name, check in cases:
        start = perf_counter()
        try:
            detail = check()
            status = "PASS"
        except Exception:
            status, detail = "FAIL", "Unexpected result. Repeat and check installation."
        rows.append(
            dict(
                name=name,
                status=status,
                detail=detail,
                elapsed_ms=round((perf_counter() - start) * 1000, 3),
            )
        )
    return dict(
        format="adamaudio-controller/self-test",
        schema=1,
        version=__version__,
        platform=system(),
        architecture=machine(),
        completed_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        simulated=True,
        status="passed" if all(r["status"] == "PASS" for r in rows) else "failed",
        results=rows,
        not_run=list(DEFERRED),
    )
