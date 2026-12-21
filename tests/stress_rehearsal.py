"""100,000 local input events plus 1,000 disposable Studio recovery cases."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from adamcontroller.autorehearsal import EXAMPLES, HA, LOCAL, MIDI, OSC, Event, rehearse
from adamcontroller.presets import _checksum
from adamcontroller.studio import Studio
from adamcontroller.studiorecovery import RETAIN, preview, protected_save, versions


def events_test():
    events = (
        *EXAMPLES["Conflicting commands"],
        Event(1100, MIDI, "up", 127),
        Event(1200, MIDI, "up", 127),
        Event(1300, MIDI, "up", 0),
        Event(1400, HA, "step_down", age=499),
        Event(1500, OSC, "step_up", age=500),
        Event(1600, MIDI, "dial", 1),
        Event(1700, MIDI, "fader", 0),
        Event(1800, LOCAL, "disarm"),
        Event(1800, MIDI, "mute", 127),
        Event(1900, OSC, "step_down"),
        Event(2000, LOCAL, "reference"),
        Event(2200, HA, "dim"),
    )
    expected = rehearse(events)
    assert expected[0].conflict and expected[0].muted
    assert expected[5].dimmed and not expected[5].muted
    assert expected[9].outcome == "Held button"
    assert expected[12].outcome.startswith("Expired")
    assert all(
        (r.left, r.right, r.muted, r.dimmed) == (-18, -17, False, False) for r in expected[14:]
    )
    assert all(r.outcome.startswith("Stopped") for r in expected[17:])
    assert len(events) == 20
    for _ in range(5000):
        assert rehearse(events) == expected
    return 5000 * len(events)


def recovery_test():
    with TemporaryDirectory() as name:
        root = Path(name)
        path = root / "studio.json"
        copy = root / "copy.json"
        damaged = root / "damaged.json"
        workspace = Studio()
        workspace.save(path)
        for i in range(200):
            original = path.read_bytes()
            before = workspace.document()
            digest = _checksum(before)
            workspace.rename(workspace.rooms[0].id, f"Version {i}")
            with patch("adamcontroller.presets.os.replace", side_effect=OSError("interrupt")):
                try:
                    protected_save(workspace, path, digest)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Interrupted save was accepted")
            assert path.read_bytes() == original
            protected_save(workspace, path, digest)
            version = versions(path)[0]
            after = path.read_bytes()
            assert version.read_bytes() == original
            plan = preview(version, workspace)
            assert plan.rows[0][0] == "Changed"
            plan.recover(copy)
            assert copy.read_bytes() == original
            damaged.write_bytes(original[: i + 1])
            for call in (
                lambda: preview(damaged),
                lambda: plan.recover(copy),
                lambda: plan.recover(path),
            ):
                try:
                    call()
                except ValueError:
                    pass
                else:
                    raise AssertionError("Damaged input or existing destination was accepted")
            assert copy.read_bytes() == original and path.read_bytes() == after
            copy.unlink()
        assert len(versions(path)) == RETAIN
    return 200 * 5


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled.")
    start = monotonic()
    events = events_test()
    middle = monotonic()
    scenarios = recovery_test()
    print(
        f"{events:,} events in {middle - start:.3f}s, "
        f"{scenarios:,} recovery cases in {monotonic() - middle:.3f}s."
    )
