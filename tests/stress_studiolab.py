"""Optional loopback stress test. Run python -m tests.stress_studiolab from the repo."""

from contextlib import closing
from time import monotonic

from adamcontroller.studio import Studio
from adamcontroller.studiolab import NetworkLab


def stress():
    studio = Studio()
    studio.add_room("Annex A", ("A7V", "A8H"), ("Sub8 PRO", "Sub10 PRO"))
    studio.add_room("Annex B", ("A7V", "A8H"), ("Sub8 PRO", "Sub10 PRO"))
    studio.add_room("Annex C", ("A4V", "A44H"), ("Sub8 PRO",))
    targets = studio.groups[0].members  # Main studio and Editing desk
    with closing(NetworkLab(studio.rooms)) as lab:
        peers = [device.peer for device in lab.devices]
        initial = [peer.snapshot()["values"] for peer in peers]
        if len(peers) != 32:
            raise AssertionError("Expected a full 32-device lab.")
        start = monotonic()
        for step in range(1000):
            action = ("down", "up", "mute", "unmute")[step % 4]
            lab.apply(targets, action)  # Includes readback and a check for unrelated writes.
        final = [peer.snapshot() for peer in peers]
        # Independently check each peer by position. Index 2 is a read-only sub.
        if [s["writes"] for s in final] != [1000, 1000, 0, 1000, 1000] + [0] * 27:
            raise AssertionError("Unexpected per-device write counts.")
        if [s["values"] for s in final] != initial or any(s["dropped"] for s in final):
            raise AssertionError("State drift or packet loss detected.")
        print(
            f"Passed 1000 group commands on 32 loopback peers in {monotonic() - start:.2f}s. "
            "4000 writes, 0 outside the target, no drops. Original settings verified.",
            flush=True,
        )


if __name__ == "__main__":
    stress()
