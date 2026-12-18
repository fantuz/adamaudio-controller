"""Rehearse one reviewed stereo match on an isolated, in-memory Studio."""

from contextlib import closing
from dataclasses import replace

from . import scenes
from .automation import COMMAND_TTL, Gateway, studio_snapshot
from .matchplan import MatchPlan, apply_plan, to_project
from .studio import Studio


def _others(studio, target):
    # A write followed by a compensating write still changes the undo history.
    return tuple(
        (room.id, p.id, p.model, p.current, tuple(p.checkpoints))
        for room in studio.rooms
        for p in room.pairs
        if p.id != target
    )


def _levels(member):
    state = member.levels
    mute = "on" if state.muted else "off"
    return f"Left {state.left / 2:+.1f} dB · Right {state.right / 2:+.1f} dB · mute {mute}"


def run_cycle(studio: Studio, plan: MatchPlan, interrupt=False) -> dict:
    """Verify queue expiry, a fresh action, optional scene application and recovery.

    A mismatch discards the copy. Never use an unexpected readback as permission
    to write the original settings over a change made outside the rehearsal.
    """
    if type(interrupt) is not bool:
        raise ValueError("Choose a complete or interrupted rehearsal.")
    trial = to_project(studio, plan).studio
    before = plan.before
    target = before.target_id
    original = before.members[0]
    if trial.pair(target) is studio.pair(target):
        raise ValueError("Rehearsal needs an independent Demo pair.")
    others = _others(studio, target)
    baseline = studio.document()
    events = []

    def record(stage, detail):
        events.append(dict(stage=stage, detail=detail))

    # A fixed clock makes the first command expire exactly at the deadline.
    now = 0.0
    gateway = Gateway(
        True,
        clock=lambda: now,
        target=target,
        members=((target, original.model),),
        ephemeral=True,
    )

    def verify(member):
        if _others(trial, target) != others:
            raise ValueError("Another pair or its history changed. Rehearsal stopped.")
        if scenes.preview(trial, before).members != (member,):
            raise ValueError("The selected pair changed unexpectedly. Rehearsal stopped.")
        gateway.publish(studio_snapshot(target, trial.targets(target)), now, ready=True)
        status, observed = gateway.request(gateway.token, "status")
        levels = member.levels
        if status != 200 or observed != dict(
            target_id=target,
            pair_count=1,
            mode="demo",
            model=member.model,
            connected=True,
            controls=True,
            age_ms=0,
            muted=levels.muted,
            dimmed=False,
            left_db=levels.left / 2,
            right_db=levels.right / 2,
        ):
            raise ValueError("Automation readback did not match the selected Demo pair.")

    toggled = replace(original, levels=replace(original.levels, muted=not original.levels.muted))
    action = ("mute", toggled.levels.muted)

    def queue():
        if gateway.request(gateway.token, *action)[0] != 202:
            raise ValueError("Automation did not accept the Demo request.")

    with closing(gateway):
        verify(original)
        record("Baseline", _levels(original))
        queue()
        now += COMMAND_TTL
        if gateway.take() is not None:
            raise ValueError("An expired automation command was delivered.")
        verify(original)
        record("Queue expiry", f"Expired command discarded after {COMMAND_TTL * 1000:g} ms.")

        queue()
        command = gateway.take()
        if command != action or gateway.take() is not None:
            raise ValueError("Expected one fresh mute command.")
        if scenes.preview(trial, before) != before:
            raise ValueError("The target changed while the command was queued.")
        trial.apply(target, *command)
        verify(toggled)
        record("Automation", _levels(toggled))

        # Derive the restore guard from the intended state, independently of
        # the current trial. A changed ceiling or mute state rejects recovery.
        expected = replace(before, members=(toggled,))
        if interrupt:
            record("Interrupted", "Stopped after automation, before the trim change.")
        else:
            scenes.apply(trial, before, expected)
            verify(original)
            apply_plan(trial, plan)
            expected = replace(before, members=plan.matched.members)
            verify(expected.members[0])
            record("Match", _levels(expected.members[0]))
        scenes.apply(trial, before, expected)
        verify(original)
        record("Restored", _levels(original))

    if studio.document() != baseline:
        raise ValueError("Studio changed during rehearsal. Review the target again.")
    record("Isolation", f"Studio unchanged. Other pairs checked with history · {len(others)}")
    return dict(
        restored=True,
        interrupted=interrupt,
        stale_blocked=True,
        bystanders_unchanged=True,
        events=events,
    )
