"""Statistics for a bounded, chronological window of completed actions."""

from math import ceil
from statistics import median
from typing import NamedTuple


class Sample(NamedTuple):
    action: str
    duration_ns: int
    failed: bool

    @property
    def ms(self):
        return self.duration_ns / 1_000_000


def summary(samples, threshold_ms):
    times = [s.ms for s in samples]
    ordered = sorted(times)
    n = len(times)
    return dict(
        count=n,
        failed=sum(s.failed for s in samples),
        slow=sum(ms >= threshold_ms for ms in times),
        last_ms=times[-1] if n else None,
        median_ms=median(s.duration_ns for s in samples) / 1_000_000 if n else None,
        p95_ms=ordered[ceil(n * 0.95) - 1] if n else None,
        p99_ms=ordered[ceil(n * 0.99) - 1] if n else None,
        max_ms=ordered[-1] if n else None,
        jitter_ms=sum(abs(b - a) for a, b in zip(times, times[1:])) / (n - 1) if n > 1 else None,
    )


def breakdown(samples, threshold_ms):
    groups = {}
    for sample in samples:
        groups.setdefault(sample.action, []).append(sample)
    return dict(
        threshold_ms=threshold_ms,
        overall=summary(samples, threshold_ms),
        actions={k: summary(v, threshold_ms) for k, v in sorted(groups.items())},
        samples=[dict(action=s.action, ms=s.ms, failed=s.failed) for s in samples],
    )
