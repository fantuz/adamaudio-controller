"""A shared, offline path from stereo measurements to verified Studio rehearsal."""

import json

from . import __version__
from .matchcycle import run_cycle
from .matchplan import MatchPlan, build_plan, reference, to_project, validate_plan
from .presets import _checksum
from .stereoreview import BANDS, file_pair, local, session_pair
from .studio import PAIR_MODELS, Studio


def _levels(scene):
    levels = scene.members[0].levels
    return {"left": levels.left / 2, "right": levels.right / 2}


def rehearse(studio: Studio, plan: MatchPlan, interrupt=False):
    """Report only bounded observations. Do not serialize the Studio or source traces."""
    validate_plan(studio, plan)
    cycle = run_cycle(studio, plan, interrupt=interrupt)
    if cycle["interrupted"] is not interrupt or not all(
        cycle[key] is True for key in ("restored", "stale_blocked", "bystanders_unchanged")
    ):
        raise ValueError("Could not verify recovery. Recheck the selected Demo pair.")
    member = plan.before.members[0]
    return {
        "format": "adamaudio-controller/match",
        "schema": 1,
        "version": __version__,
        "mode": "demo",
        "status": "recovered" if interrupt else "verified",
        "target": {
            "model": member.model,
            "before_db": _levels(plan.before),
            "matched_db": _levels(plan.matched),
            "cut_db": {"left": plan.left_db, "right": plan.right_db},
            "muted": member.levels.muted,
            "ceiling_db": member.levels.ceiling / 2,
        },
        "measurement": {
            "source": plan.source,
            "after_source": plan.after_source,
            "simulated": plan.simulated,
            "corrected": plan.corrected,
            "band_hz": list(plan.band),
            "gap_db": plan.gap_db,
            "predicted_db": plan.predicted_db,
            "actual_db": plan.actual_db,
        },
        "cycle": cycle,
        "scope": "Rehearsal only. No live changes, playback or acoustic verification.",
    }


def _save_new(data, path):
    path = local(path)
    payload = json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
    try:
        # Exclusive creation prevents replacing existing input, reports or projects.
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
    except FileExistsError:
        raise ValueError("Choose a new filename. Existing files are preserved.") from None
    except OSError:
        raise ValueError("Could not save. Choose a writable local folder.") from None


def save_project(studio, plan, path):
    doc = to_project(studio, plan).document()
    _save_new(dict(doc, sha256=_checksum(doc)), path)


def save_report(report, path):
    _save_new(report, path)


def demo_match(
    *,
    model="A7V",
    band=BANDS[0],
    files=None,
    session=None,
    after_files=None,
    after_session=None,
    same_reference=False,
    interrupt=False,
    project_out=None,
):
    """Use an independent Studio and keep the reviewed project at its original levels."""
    if model not in PAIR_MODELS:
        raise ValueError("Choose a supported A Series Demo model.")
    if interrupt and project_out is not None:
        raise ValueError("Complete a normal rehearsal before exporting a project.")
    if (files and session) or (after_files and after_session):
        raise ValueError("Choose one source per measurement.")
    if (after_files or after_session) and not (files or session):
        raise ValueError("An after measurement needs an imported baseline.")
    if (files or session) and not same_reference:
        raise ValueError("Check the measurement setup first, then use --same-reference.")
    measurement = file_pair(*files) if files else session_pair(session) if session else reference()
    after = (
        file_pair(*after_files)
        if after_files
        else session_pair(after_session)
        if after_session
        else None
    )
    studio = Studio()
    pair = next(p for room in studio.rooms for p in room.pairs if p.model == model)
    plan = build_plan(studio, pair.id, measurement, band, after)
    report = rehearse(studio, plan, interrupt)
    if project_out is not None:
        save_project(studio, plan, project_out)
    return report


def describe_report(report):
    target, measurement = report["target"], report["measurement"]
    yield f"Studio Demo · {target['model']} · {report['status']} · v{report['version']}"
    low, high = measurement["band_hz"]
    provenance = "simulated" if measurement["simulated"] else "imported"
    yield f"{measurement['source']} ({provenance}) · {low}-{high} Hz"
    yield f"Left minus Right {measurement['gap_db']:+.2f} dB"
    for side in ("left", "right"):
        yield f"{side.title()} {target['before_db'][side]:+.1f} to {target['matched_db'][side]:+.1f} dB ({target['cut_db'][side]:+.1f} dB)"
    yield f"Predicted gap {measurement['predicted_db']:+.2f} dB"
    if measurement["actual_db"] is not None:
        yield f"Follow-up gap {measurement['actual_db']:+.2f} dB"
    for entry in report["cycle"]["events"]:
        yield f"{entry['stage']} · {entry['detail']}"
    yield report["scope"]
