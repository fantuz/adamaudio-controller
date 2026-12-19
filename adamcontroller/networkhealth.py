"""Bounded, passive telemetry. Worker snapshots contain no monitor identifiers."""

import json
from collections import deque
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from statistics import median
from time import monotonic, perf_counter

from .events import EMITTERS

STALE_AFTER = 7
CHANNEL_FIELDS = ("voicing", "level", "input", "mute", "sleep")
PANEL_FIELDS = (
    "bass",
    "desk",
    "presence",
    "treble",
    "delay",
    "brightness",
    "rear_leds",
    "alternate",
)
READS = ("poll", "panel_read")


@dataclass(frozen=True)
class Frame:
    started: float
    replies: int
    failures: int
    timeouts: int
    retries: int
    latencies: tuple
    subscriptions: int
    batches: int
    fields: tuple
    last_hint: float | None
    loopback: bool


class Traffic:
    """Owned exclusively by a single Speaker in the connection worker."""

    def __init__(self):
        self.started = monotonic()
        self.latencies = deque(maxlen=256)
        self.replies = self.failures = self.batches = 0
        self.fields = ()
        self.last_hint = None

    def notified(self, names):
        self.batches += 1
        self.fields = tuple(sorted(names))
        self.last_hint = monotonic()

    def replied(self, start):
        self.replies += 1
        # Some Windows Python runtimes advance monotonic in 15.6 ms ticks.
        self.latencies.append(round((perf_counter() - start) * 1000, 3))

    def frame(self, client):
        return Frame(
            self.started,
            self.replies,
            self.failures,
            client.timeouts,
            client.read_retries,
            tuple(self.latencies),
            client.event_count,
            self.batches,
            self.fields,
            self.last_hint,
            client.ip.startswith("127."),
        )


def frames(clients):
    """Copy only the current sockets' counters, never touch the network."""
    return tuple(
        traffic.frame(client)
        if type(traffic := getattr(client, "traffic", None)) is Traffic
        else None
        for client in clients
    )


def differences(before, after, old_panel=None, new_panel=None):
    """Return only known field names. Raw values and identifiers stay private."""
    changed = []
    if before is not None:
        changed.extend(k for k in CHANNEL_FIELDS if getattr(before, k) != getattr(after, k))
    if old_panel and new_panel:
        changed.extend(k for k in PANEL_FIELDS if old_panel.get(k) != new_panel.get(k))
    return tuple(changed)


def timings(values):
    if not values:
        return None, None, None
    samples = sorted(values)
    return round(median(samples), 3), samples[ceil(0.95 * len(samples)) - 1], samples[-1]


class NetworkHealth:
    """Presentation-thread state. Switching targets starts a separate observation."""

    def __init__(self, clock=monotonic):
        self.clock = clock
        self.identity = ()
        self.mode = "Disconnected"
        self.reconnects = 0
        self.timeline = deque(maxlen=256)
        self.begin()

    def begin(self, *, preserve=False):
        if not preserve:
            self.started = self.clock()
            self.timeline.clear()
            self.reconnects = 0
        self.peers = ()
        self.channels = ()
        self.panels = {}
        self.verified = None
        self.failed = False
        self.hints = self.reads = self.errors = 0
        self.after_hint = [0, 0]
        self.delays = [None, None]
        self.seen = [0, 0]
        self.last_source = []
        self.changes = [(), ()]

    def add(self, kind, slot=None, fields=()):
        self.timeline.append(
            {
                "elapsed_s": round(self.clock() - self.started, 3),
                "observation": kind,
                "slot": slot,
                "fields": list(fields),
            }
        )

    def hint(self, fields):
        # A pair-level hint is only a cue to read again. The worker reports
        # the contributing socket(s) on the next result.
        safe = tuple(sorted(set(fields).intersection(EMITTERS.values())))
        if safe:
            self.hints += 1
            self.add("Notification", fields=safe)

    def observe(self, result):
        action = result.action
        if action in ("disconnect", "demo"):
            if action == "disconnect" and self.identity:
                self.add("Disconnected")
                self.begin(preserve=True)
            else:
                self.identity = ()
                self.begin()
            self.mode = "Demo" if action == "demo" and not result.error else "Disconnected"
            return
        if not result.live or action == "discover":
            return
        packets = getattr(result, "network", ())
        channels = result.channels or ()
        identity = tuple((ch.model, ch.serial) for ch in channels)
        connecting = action in ("connect", "connect_single")
        if connecting:
            self.mode = "Loopback" if packets and all(p and p.loopback for p in packets) else "LAN"
            same = bool(identity and not result.error and identity == self.identity)
            self.begin(preserve=same)
            self.identity = ()
            if identity and not result.error:
                self.reconnects += int(same)
                self.identity = identity
                self.add("Reconnected" if self.reconnects else "Connected")
        elif identity and identity != self.identity:
            # Ignore results from replaced identities, even for the same model.
            return
        if packets:
            self.peers = packets
        if result.error:
            self.errors += 1
            self.failed = True
            self.add("Operation failed")
            return
        if not channels:
            return
        self.verified = self.clock()
        if self.failed:
            self.add("Readback resumed")
        self.failed = False
        reading = action in READS
        if reading:
            self.reads += 1
        self.last_source = []
        for index, channel in enumerate(channels):
            peer = self.peers[index] if index < len(self.peers) else None
            source = "Readback" if not reading else "Poll"
            if peer and peer.batches > self.seen[index] and peer.last_hint is not None:
                self.seen[index] = peer.batches
                self.delays[index] = round(max(0.0, self.verified - peer.last_hint) * 1000, 1)
                self.add("Read after notification", index + 1, peer.fields)
                source = "After hint"
                if reading:
                    self.after_hint[index] += 1
            self.last_source.append(source)
            previous = self.channels[index] if index < len(self.channels) else None
            panel = None
            if getattr(result, "panel_index", None) == index:
                panel = result.panel
            elif index < len(getattr(result, "panels", ())):
                panel = result.panels[index]
            changed = differences(previous, channel, self.panels.get(index), panel)
            if changed and reading:
                self.changes[index] = changed
                self.add("Change on read", index + 1, changed)
            if panel:
                self.panels[index] = panel.copy()
        self.channels = channels

    def report(self):
        now = self.clock()
        age = None if self.verified is None else now - self.verified
        slots = []
        for i, p in enumerate(self.peers):
            if p is None:
                continue
            p50, p95, maximum = timings(p.latencies)
            slots.append(
                dict(
                    slot=i + 1,
                    session_seconds=round(now - p.started, 1),
                    samples=len(p.latencies),
                    median_ms=p50,
                    p95_ms=p95,
                    maximum_ms=maximum,
                    replies=p.replies,
                    failures=p.failures,
                    timeouts=p.timeouts,
                    read_retries=p.retries,
                    subscriptions=p.subscriptions,
                    notification_batches=p.batches,
                    after_hint=self.after_hint[i],
                    polls_without_hint=self.reads - self.after_hint[i],
                    latest_hint_to_read_ms=self.delays[i],
                    observed_changes=list(self.changes[i]),
                )
            )
        return dict(
            format="adamaudio-controller/network-health",
            schema=1,
            mode=self.mode,
            elapsed_s=round(now - self.started, 1),
            readback_age_s=None if age is None else round(age, 3),
            stale=age is None or age >= STALE_AFTER or self.failed,
            same_target_reconnects=self.reconnects,
            failed_operations=self.errors,
            read_cycles=self.reads,
            notifications=self.hints,
            slots=slots,
            timeline=list(self.timeline),
        )

    def save(self, path):
        payload = json.dumps(self.report(), indent=2, allow_nan=False)
        with Path(path).open("x", encoding="utf-8") as out:
            out.write(payload + "\n")


def sample_health():
    """Generate a frozen example only on request, separate from all real counters."""
    now = 0.0
    health = NetworkHealth(clock=lambda: now)
    health.mode = "Demo example"
    health.add("Connected")
    now = 3.91
    health.hint({"mute"})
    now = 4.0
    health.add("Read after notification", 1, ("mute",))
    health.add("Change on read", 1, ("mute",))
    health.after_hint[0] = 1
    health.delays[0] = 90
    health.changes[0] = ("mute",)
    now = 6.0
    health.reads = 3
    health.peers = (
        Frame(0, 5, 0, 0, 0, (4, 4.3, 3.9, 5, 4), 7, 1, ("mute",), 3.91, False),
        Frame(0, 5, 1, 1, 1, (6, 6.2, 5.4, 5, 7), 7, 0, (), None, False),
    )
    health.verified = now
    return health
