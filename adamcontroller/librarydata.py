"""Read-only views of validated controller files. Never start a service or arm a cue."""

import hashlib
import json
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from . import backup, bass, bassio, presets, project, projects, studio, survey
from .backplate import SPECS
from .bassopt import PRIORITIES


@dataclass(frozen=True)
class Info:
    kind: str
    models: tuple[str, ...]
    summary: str
    thumbnail: tuple[float, ...] = ()


@dataclass(frozen=True)
class Difference:
    section: str
    field: str
    before: str
    after: str


@dataclass(frozen=True)
class Observation:
    source: str
    stage: str
    detail: str
    warning: str = ""


def _size(path):
    if str(path).replace("\\", "/").startswith("//") or ":" in path.name:
        raise ValueError("Choose a local project file.")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_reparse_tag", 0):
        raise ValueError("Choose a regular file without links.")
    return info.st_size


def _load(path):
    """Identify the format by content, then delegate all settings and checksum rules."""
    path = Path(path)
    size = _size(path)
    if size > project.MAX_BYTES:
        raise ValueError("Library files must be at most 48 MiB.")
    try:
        with path.open("rb") as stream:
            data = stream.read(size + 1)
        if len(data) != size:
            raise ValueError("File changed while reading. Check the latest version.")
        doc = json.loads(data, object_pairs_hook=presets._unique)
        fmt, model = doc.get("format"), doc.get("model")
        del doc, data  # Release large EQ data before loading the validated curves.
        if fmt == projects.FORMAT:
            return "Studio", projects.Project.load(path)
        if fmt == studio.FORMAT:
            return "Studio", projects.Project(studio.Studio.load(path))
        if fmt == project.FORMAT:
            return "EQ", project.read_project(path)
        if fmt in (bassio.FORMAT, "adam-placement-1"):
            return "Bass", bassio.load(path)
        if fmt == survey.FORMAT:
            return "Survey", survey.load(path)
        if fmt == presets._FORMAT:
            return "Preset", presets.load_preset(path)
        if fmt == backup._FORMAT:
            return "Backup", backup.load_backup(path, model=model)
    except (
        TypeError,
        AttributeError,
        KeyError,
        RecursionError,
        OverflowError,
        json.JSONDecodeError,
    ):
        raise ValueError("Invalid project file. Choose an intact local JSON document.") from None
    raise ValueError("Choose a Studio, EQ, bass, survey, stereo preset or panel backup file.")


def _preview(kind, obj):
    # Only controlled labels and counts are allowed in summaries. They can be exported.
    if kind == "Studio":
        rooms = obj.studio.rooms
        models = {p.model for r in rooms for p in r.pairs} | {m for r in rooms for m in r.subs}
        summary = (
            f"{len(rooms)} rooms · {len(obj.scenes)} scenes · {len(obj.cues)} cues"
            f" · {len(obj.calibrations)} calibrations"
        )
        return Info(kind, tuple(sorted(models)), summary)
    if kind == "Bass":
        plan = obj.current
        models = {sub.model for _, layout in obj.items() for sub in layout.subs}
        preview = bass.response(plan, np.geomspace(20, 300, 37)).db
        return Info(
            kind,
            tuple(sorted(models)),
            f"2.{len(plan.subs)} · {len(obj.plans)} alternatives · simulated",
            tuple(map(float, preview)),
        )
    if kind == "EQ":
        curves, settings, _ = obj
        curve = curves[settings.source]
        samples = ()
        if curve.hz[0] <= 20 and curve.hz[-1] >= 20000:
            levels = np.interp(np.geomspace(20, 20000, 37), curve.hz, curve.db)
            samples = tuple(map(float, levels))
        return Info(
            kind,
            (),
            f"{len(curves)} curves · {settings.mode} · {settings.low}–{settings.high} Hz",
            samples,
        )
    if kind == "Survey":
        origin = "simulated" if obj[0]["origin"] == "Demo" else "recorded"
        return Info(kind, (), f"{len(obj)} takes · {origin}", tuple(obj[-1]["levels"]))
    if kind == "Preset":
        models = tuple(dict.fromkeys(s["model"] for s in obj.sides))
        return Info(kind, models, "Stereo · " + " / ".join(s["voicing"] for s in obj.sides))
    return Info(kind, (obj.model,), f"Panel · {obj.mode or 'unknown voicing'}")


def inspect_file(path):
    """Comparable log grids for Bass and full-range EQ. Surveys show the last take."""
    return _preview(*_load(path))


def public_summary(path):
    """No paths, arbitrary labels, timestamps, room IDs, curves or user-provided notes."""
    item = inspect_file(path)
    return {"kind": item.kind, "models": list(item.models), "summary": item.summary}


def _plot_key(kind, obj):
    if kind == "Bass":
        return kind
    if kind == "EQ":
        curves, settings, _ = obj
        c = curves[settings.source]
        if not c.warnings and c.side and c.position:
            return kind, c.side, c.position, c.simulated, c.corrected
    if kind == "Survey":
        last = obj[-1]
        if last["processing"] == "off":
            key = survey.profile(last), last["zone"]
            for loc in survey.summary(obj)["locations"]:
                if (survey.profile(loc), loc["zone"]) == key and all(
                    b["confidence"] != "Withheld" for b in loc["bands"]
                ):
                    return kind, key


def overlay(before_path, after_path):
    """Withhold unmatched, incomplete or flagged response overlays."""
    a, b = _load(before_path), _load(after_path)
    key = _plot_key(*a)
    if key is not None and key == _plot_key(*b):
        x, y = _preview(*a).thumbnail, _preview(*b).thumbnail
        if x and y:
            return x, y
    return (), ()


def _value(value):
    if value is None:
        return "Unavailable"
    if isinstance(value, bool):
        return "On" if value else "Off"
    if isinstance(value, (list, tuple)):
        return " · ".join(map(str, value)) or "None"
    return str(value)


def _levels(levels):
    return {
        "Left (dB)": levels.left / 2,
        "Right (dB)": levels.right / 2,
        "Ceiling (dB)": levels.ceiling / 2,
        "Mute": levels.muted,
        "Dim reduction (dB)": levels.restore / 2,
    }


def _studio_sections(obj):
    """Preserve full stable IDs as keys even for identical models in different rooms."""
    for room in obj.studio.rooms:
        yield ("Room", room.id), {"Name": room.name, "Subs": room.subs}
        for pair in room.pairs:
            yield (
                ("Pair", pair.id),
                {
                    "Room": room.name,
                    "Model": pair.model,
                    **_levels(pair.current),
                    "Undo history": _history(pair.checkpoints),
                },
            )
    for group in obj.studio.groups:
        yield ("Group", group.id), {"Name": group.name, "Pairs": sorted(group.members)}
    for scene in obj.scenes:
        yield ("Scene", scene.id), {"Name": scene.name, "Target": scene.target_id}
        for m in scene.members:
            yield (
                ("Scene pair", scene.id, m.pair_id),
                {
                    "Model": m.model,
                    **_levels(m.levels),
                },
            )
    for cue in obj.cues:
        yield (
            (f"Cue at {cue.seconds} s",),
            {"Scene": obj.scene(cue.scene_id).name, "Scene ID": cue.scene_id},
        )
    for i, cal in enumerate(obj.calibrations, 1):
        yield (
            (f"Calibration {i}",),
            {
                "Pair": cal.pair_id,
                "Model": cal.model,
                "UTC": cal.when,
                "Event": cal.event,
                "Simulated": cal.simulated,
                "Mic corrected": cal.corrected,
                "Confidence": cal.confidence,
                "Left cut (dB)": cal.left_db,
                "Right cut (dB)": cal.right_db,
                "Worst gap (dB)": cal.worst_db,
                "Predicted (dB)": cal.predicted_worst_db,
                "Follow-up (dB)": cal.after_worst_db,
                "Warnings": cal.warnings,
                "Blocked": cal.blocked,
                "Review": cal.balance_key,
            },
        )
        for reading in cal.readings:
            yield (
                (f"Calibration {i}", reading.seat),
                {
                    "Repeats": reading.repeats,
                    "Gaps (dB)": reading.gaps,
                    "Follow-up gaps (dB)": reading.observed,
                },
            )


def _history(checkpoints):
    if not checkpoints:
        return "Empty"
    key = presets._checksum([asdict(c) for c in checkpoints])
    return f"{len(checkpoints)} · {checkpoints[-1].action} · {key[:12]}"


def _bass_sections(obj):
    for name, layout in obj.items():
        room = layout.room
        yield (
            (name, "Layout"),
            {
                "System": f"2.{len(layout.subs)}",
                "Shared sub output": layout.shared,
                **{f"{k.title()} (m)": getattr(room, k) for k in ("width", "length", "height")},
                "Reflection": room.reflection,
                "Left gap (m)": room.left,
                "Right gap (m)": room.right,
                "Front gap (m)": room.front,
                "Tweeter height (m)": room.tweeter,
                "Seat X (m)": room.seat_x,
                "Seat Y (m)": room.seat_y,
                "Ear height (m)": room.ear,
                "High-pass": layout.hp,
                "High-pass (Hz)": layout.hp_hz,
                "Low-pass": layout.lp,
                "Low-pass (Hz)": layout.lp_hz,
            },
        )
        for label, sub in zip(("Sub A", "Sub B"), layout.subs):
            yield (
                (name, label),
                {
                    "Model": sub.model,
                    "X (m)": sub.x,
                    "Y (m)": sub.y,
                    "Height (m)": sub.z,
                    "Gain (dB)": sub.gain,
                    "Delay (ms)": sub.delay,
                    "Invert": sub.invert,
                },
            )
    score, reason = bassio.metrics(obj.current, PRIORITIES[1])
    yield (
        ("Current", "Predicted"),
        {
            "Balanced score": round(score.value, 3) if score else None,
            "Worst seat (dB RMS)": round(score.worst, 3) if score else None,
            "Warning": reason,
        },
    )


def _shape(values):
    if values is None:
        return None
    # Equal extrema do not establish identical responses. Use canonical little-endian bytes.
    key = hashlib.sha256(np.asarray(values, dtype="<f8").tobytes()).hexdigest()
    return f"{values.min():g} to {values.max():g} · {key[:12]}"


def _eq_sections(obj):
    curves, s, custom = obj
    yield (
        ("EQ",),
        {
            "Mode": s.mode,
            "Before curve": s.source + 1,
            "After curve": s.after + 1,
            "Target": s.target,
            "Low (Hz)": s.low,
            "High (Hz)": s.high,
            "Cut limit (dB)": s.max_cut,
            "Filter limit": s.max_filters,
            "Match levels": s.match,
        },
    )
    items = [(f"Curve {i}", c) for i, c in enumerate(curves, 1)]
    if custom:
        items.append(("Custom target", custom))
    for label, c in items:
        yield (
            (label,),
            {
                "Name": c.name,
                "Side": c.side,
                "Position": c.position,
                "Tag": c.tag,
                "Simulated": c.simulated,
                "Mic corrected": c.corrected,
                "Warnings": c.warnings,
                "Clear takes": c.clear_takes,
                "Points": len(c.hz),
                "Frequency (Hz)": _shape(c.hz),
                "Level (dB)": _shape(c.db),
                "Phase (degrees)": _shape(c.phase),
            },
        )


def _survey_sections(rows):
    for i, row in enumerate(rows, 1):
        yield (
            (f"Take {i}",),
            {
                "Mode": row["mode"],
                "Side": row["side"],
                "Zone": row["zone"],
                "Stage": row["stage"],
                "Source": row["origin"],
                "Voice processing": row["processing"],
                "Rate (Hz)": row["rate"],
                "SNR (dB)": row["snr"],
                "Peak (dBFS)": row["peak"],
                "Drift (ppm)": row["drift"],
                "Step error (dB)": row["step_error"],
                "Warnings": row["warnings"],
                "Levels (dB)": row["levels"],
                "Spread (dB)": row["spread"],
            },
        )


def _settings(side):
    fields = {}
    for key, label in presets.LABELS.items():
        if key not in side:
            continue
        if key in SPECS and SPECS[key].unit:
            spec = SPECS[key]
            fields[f"{label} ({spec.unit})"] = round(spec.scale * side[key], 2)
        elif key == "level":
            fields["Ext trim (dB)"] = None if side[key] is None else side[key] / 2
        else:
            fields[label] = presets.display(key, side[key])
    return fields


def _sections(kind, obj):
    if kind == "Studio":
        yield from _studio_sections(obj)
    elif kind == "Bass":
        yield from _bass_sections(obj)
    elif kind == "EQ":
        yield from _eq_sections(obj)
    elif kind == "Survey":
        yield from _survey_sections(obj)
    elif kind == "Preset":
        yield ("Stereo",), {"Name": obj.name}
        for label, side in zip(presets.SIDES, obj.sides):
            yield (label,), _settings(side)
    else:
        yield ("Panel",), _settings(dict(obj, voicing=obj.mode, model=obj.model))


def _studio_labels(obj):
    """Saved IDs determine correspondence. Names are only a guide when reading results."""
    labels = {room.id: room.name for room in obj.studio.rooms}
    labels.update({g.id: g.name for g in obj.studio.groups})
    labels.update({s.id: s.name for s in obj.scenes})
    for room in obj.studio.rooms:
        for pair in room.pairs:
            labels[pair.id] = f"{room.name} · {pair.model}"
    return labels


def compare(before_path, after_path):
    """Ordered changes only. Display missing fields separately from unknown readings."""
    kind, before = _load(before_path)
    other, after = _load(after_path)
    if kind != other:
        raise ValueError("Compare files of the same kind.")
    left, right = dict(_sections(kind, before)), dict(_sections(kind, after))
    labels = _studio_labels(before) | _studio_labels(after) if kind == "Studio" else {}
    results = []
    for key in left | right:
        a, b = left.get(key, {}), right.get(key, {})
        section = " · ".join(f"{labels[k]} ({k})" if k in labels else k for k in key)
        for label in a | b:
            if label not in a or label not in b or a[label] != b[label]:
                results.append(
                    Difference(
                        section,
                        label,
                        _value(a.get(label, "—")),
                        _value(b.get(label, "—")),
                    )
                )
    return results


def _signals(kind, obj):
    """Keep only the setup needed to flag a changed assumption between files."""
    if kind == "Bass":
        p, room = obj.current, obj.current.room
        return {
            "room geometry": (room.dimensions, room.reflection),
            "speaker placement": p.sources,
            "listening position": room.seat,
            "crossover": (p.hp, p.hp_hz, p.lp, p.lp_hz),
            "sub settings": (p.shared, tuple((s.model, s.gain, s.delay, s.invert) for s in p.subs)),
        }
    if kind in ("Preset", "Backup"):
        sides = obj.sides if kind == "Preset" else [dict(obj, model=obj.model, voicing=obj.mode)]
        exclude = {"brightness", "alternate", "rear_leds"}
        return {
            "signal settings": [{k: v for k, v in s.items() if k not in exclude} for s in sides]
        }
    if kind == "Studio":
        return {
            "pair settings": {
                p.id: (r.id, p.model, p.current, r.subs) for r in obj.studio.rooms for p in r.pairs
            }
        }
    if kind == "EQ":
        curves, settings, custom = obj
        c = curves[settings.source]
        return {
            "EQ plan": (settings, (_shape(custom.db), _shape(custom.hz)) if custom else None),
            "input location or correction": (c.side, c.position, c.simulated, c.corrected),
        }
    return {"survey setup": {survey.profile(row) for row in obj}}


def _studio_log(source, obj):
    if not obj.calibrations:
        yield Observation(source, "Demo settings", "No calibration entries in this Studio file.")
    if len(obj.calibrations) > 32:
        yield Observation(
            source, "History", "Showing the most recent 32 entries. Open Studio for all."
        )
    rooms = {p.id: room.name for room in obj.studio.rooms for p in room.pairs}
    for cal in obj.calibrations[-32:]:
        stage = "Simulated" if cal.simulated else "Measured · imported"
        key = f"{cal.when} · {rooms[cal.pair_id]} · {cal.model}"
        corrected = "corrected" if cal.corrected else "uncorrected"
        yield Observation(
            source,
            stage,
            f"{key} · {cal.event} · {cal.confidence} · {corrected} · "
            f"{len(cal.readings)} seats · worst gap {cal.worst_db:g} dB",
            " ".join(filter(None, [cal.blocked, *cal.warnings])),
        )
        if not cal.blocked:
            yield Observation(
                source,
                "Predicted",
                f"{key} · L {cal.left_db:+g} / R {cal.right_db:+g} dB · "
                f"worst gap {cal.predicted_worst_db:g} dB",
            )
        if cal.after_worst_db is not None:
            yield Observation(
                source,
                f"{stage} · follow-up",
                f"{key} · worst gap {cal.after_worst_db:g} dB",
            )


def _eq_log(source, obj):
    curves, settings, _ = obj
    for role, i in [("Before", settings.source), ("After", settings.after)]:
        if role == "After" and settings.mode != project.COMPARE:
            break
        curve = curves[i]
        stage = "Simulated" if curve.simulated else "Measured · imported"
        yield Observation(
            source,
            f"{stage} · {role}",
            f"{curve.name} · {curve.side or 'unknown side'} · {curve.position or 'unknown position'}"
            f" · {'corrected' if curve.corrected else 'uncorrected'} · {len(curve.hz)} points",
            " ".join(curve.warnings),
        )
    if settings.mode == project.PLAN:
        band = f"{settings.target} · {settings.low}–{settings.high} Hz"
        try:
            result = project.analyze(*obj)
        except ValueError as exc:
            yield Observation(source, "Withheld", band, str(exc))
            return
        filters = " · ".join(f"{f.frequency:g} Hz {f.gain:g} dB Q{f.q:g}" for f in result.filters)
        yield Observation(
            source,
            "Predicted",
            f"{band} · {filters or 'No cuts'} · RMS {result.rms_before:.2f} → {result.rms_after:.2f} dB",
            " ".join(result.warnings),
        )


def _survey_log(source, rows):
    report = survey.summary(rows)
    stage = "Simulated" if report["simulated"] else "Measured · imported"
    for p in report["locations"]:
        quality = min(
            p["bands"],
            key=lambda b: ("Withheld", "Indicative", "Repeatable").index(b["confidence"]),
        )
        counts = [p[key]["distinct"] if p[key] else 0 for key in ("before", "after")]
        yield Observation(
            source,
            stage,
            f"{p['mode']} · {p['side']} · {p['zone']} · {p['origin']} · {p['rate']} Hz · "
            f"processing {p['processing']} · distinct Before {counts[0]} / After {counts[1]} · "
            f"{quality['confidence']}",
            quality["note"] if quality["confidence"] != "Repeatable" else "",
        )


def _observations(source, kind, obj):
    if kind == "Studio":
        yield from _studio_log(source, obj)
    elif kind == "Survey":
        yield from _survey_log(source, obj)
    elif kind == "EQ":
        yield from _eq_log(source, obj)
    elif kind == "Bass":
        p = obj.current
        dims = " × ".join(f"{v:g}" for v in p.room.dimensions)
        seat = ", ".join(f"{v:g}" for v in p.room.seat)
        positions = " · ".join(
            f"{name} ({x:g}, {y:g}, {z:g})" for name, (x, y, z) in zip("LRAB", p.sources)
        )
        yield Observation(source, "Simulated", f"{dims} m · Seat ({seat}) · {positions} m")
        score, reason = bassio.metrics(p, PRIORITIES[1])
        detail = f"2.{len(p.subs)} · HP {p.hp} {p.hp_hz:g} Hz · LP {p.lp} {p.lp_hz:g} Hz"
        if score:
            detail += f" · balanced {score.value:.2f} · worst seat {score.worst:.2f} dB RMS"
        yield Observation(source, "Predicted", detail, reason)
    else:
        info = _preview(kind, obj)
        yield Observation(
            source,
            "Saved settings",
            f"{' / '.join(info.models)} · {info.summary}",
            "The file alone cannot establish the current speaker settings.",
        )


def calibration(paths):
    """Read the supplied revisions in order. Linking files never proves a common setup."""
    if len(paths) > 64 or sum(_size(Path(p)) for p in paths) > 128 * 1024 * 1024:
        raise ValueError("Review up to 64 files and 128 MiB at a time.")
    rows, previous = [], {}
    for i, path in enumerate(paths, 1):
        kind, obj = _load(path)
        source = f"{i} · {kind}"
        now = _signals(kind, obj)
        if kind in previous:
            last, old = previous[kind]
            changed = [key for key, value in now.items() if old[key] != value]
            if changed:
                rows.append(
                    Observation(
                        source,
                        "Review",
                        f"Compared with {last} · changed {', '.join(changed)}.",
                        "Earlier calibration may be stale. Verify the setup before reusing results.",
                    )
                )
        previous[kind] = source, now
        rows.extend(_observations(source, kind, obj))
    return rows
