"""Run python -m tests.stress_virtualphone for 2,800 isolated sessions outside CI."""

from collections import Counter
from time import monotonic
from unittest.mock import patch

from adamcontroller.virtualphone import SCENARIOS, simulate


def stress():
    start = monotonic()
    counts = Counter()
    with patch("socket.socket", side_effect=AssertionError("Offline exercise opened a socket")):
        for i in range(200):
            scale = i % 100
            for key, scenario in SCENARIOS.items():
                report = simulate(
                    key,
                    side="Left" if i % 2 == 0 else "Right",
                    delay=1 + scale * 399 // 99,
                    jitter=scale * 300 // 99,
                    drift=scale * 2000 // 99 - 1000,
                )
                if report.outcome != scenario.expected or report.deliveries != (
                    scenario.expected != "Blocked"
                ):
                    raise AssertionError(f"Incorrect delivery in {key} round {i + 1}")
                counts[report.outcome] += 1
    print(
        f"PASS {counts.total()} virtual phone sessions in {monotonic() - start:.2f}s "
        f"({counts['Delivered']} delivered, {counts['Recovered']} recovered, "
        f"{counts['Blocked']} blocked as expected). No sockets."
    )


if __name__ == "__main__":
    stress()
