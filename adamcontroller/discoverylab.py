"""Offline discovery and retry rehearsal. All times and endpoints are invented."""

from dataclasses import dataclass
from random import Random

from .discovery import Scan, unique_endpoints
from .reconnect import ConnectionAttempt, VerifiedLink

ADAPTERS = ("Automatic", "Studio Ethernet", "Guest Wi-Fi")
SCENARIOS = {
    "clear": "Two monitors",
    "duplicate": "Duplicate advertisements",
    "late": "Late reply after allow",
    "missing": "No advertisements",
    "filtered": "Multicast blocked",
    "busy": "Discovery port busy",
    "unresolved": "Missing IPv4 address",
    "withdrawn": "Service withdrawn",
    "drop": "Link drops once",
    "offline": "Link stays down",
    "replace": "Right monitor replaced",
}
_LINK = VerifiedLink(("192.0.2.11", "192.0.2.12"), ("demo-L", "demo-R"), ("Left", "Right"))


@dataclass(frozen=True)
class Result:
    scans: tuple
    connection: dict
    timeline: tuple
    advice: str


class _Timeline:
    """Use virtual time for both simulated replies and actual retry policy."""

    def __init__(self):
        self.time = 0
        self.rows = []

    def note(self, stage, message):
        self.rows.append((self.time, stage, message))

    def is_set(self):
        return False

    def wait(self, seconds):
        self.note("Wait", f"Read-only retry in {seconds} s")
        self.time += seconds * 1000


class _Simulation:
    def __init__(self, scenario, adapter, loss, latency, jitter, seed):
        self.scenario = scenario
        self.adapter = adapter
        self.rng = Random(seed)
        self.loss, self.latency, self.jitter = loss, latency, jitter
        self.clock = _Timeline()
        self.attempt = ConnectionAttempt(_LINK)
        self.attempt.cancel = self.clock

    def delay(self):
        if self.rng.randrange(100) < self.loss:
            return None
        return max(0, self.latency + self.rng.randint(-self.jitter, self.jitter))

    def scan(self, retry):
        case = self.scenario
        scan = Scan(interface="" if self.adapter == ADAPTERS[0] else self.adapter, retry=retry)
        scan.profiles.append("Guest" if self.adapter == ADAPTERS[2] else "Studio")
        port_busy = case == "busy"
        hint = "Blocked" if case == "filtered" else "Allowed"
        title = "Search 2" if retry else "Search 1"
        timeline = self.clock
        timeline.note(title, self.adapter)
        if case == "late" and not retry:
            hint = "Missing"
            timeline.note(title, "No app rule yet")
        services = {}
        if port_busy:
            timeline.note(title, "Not started · discovery port in use")
        else:
            start = timeline.time
            arrivals = []
            if case not in ("filtered", "missing") and self.adapter != ADAPTERS[2]:
                for slot, side in enumerate(_LINK.sides):
                    delay = self.delay()
                    if case == "late" and not retry:
                        delay = 3100
                    if delay is not None and delay < 3000:
                        arrivals.append((delay, side, slot))
            for delay, side, slot in sorted(arrivals):
                timeline.time = start + delay
                endpoint = (side, _LINK.addresses[slot], 49494)
                services[side] = [endpoint]
                scan.advertised += 1
                event = "Advertised"
                if slot == 1:
                    if case == "duplicate":
                        services["Second name"] = [("Second name", *endpoint[1:])]
                        scan.advertised += 1
                        event = "Two names for one socket"
                    elif case == "withdrawn":
                        del services[side]
                        scan.withdrawn += 1
                        event = "Advertised then withdrawn"
                    elif case == "unresolved":
                        services[side] = []
                        scan.unresolved += 1
                        event = "No usable IPv4"
                timeline.note(title, f"{side} · {event}")
            timeline.time = start + 3000
        count = len(unique_endpoints(services))
        report = scan.report(hint, count, failed=port_busy)
        timeline.note(title, f"{count} endpoints · " + report["outcome"])
        return report

    def close(self):
        # No sockets, sessions or pending operations to dispose.
        pass

    def _execute(self, action, values, ceiling, options):
        if action != "connect" or values != _LINK.addresses:
            raise ValueError("Only the fixed Demo pair is available.")
        for slot, side in enumerate(_LINK.sides):
            for stage in ("Identity", "Readback"):
                reply = self.delay()
                if self.scenario == "offline" or (
                    self.scenario == "drop" and slot == 1 and self.attempt.attempt == 1
                ):
                    reply = None
                identity = (
                    "replacement"
                    if self.scenario == "replace" and slot == 1
                    else _LINK.identities[slot]
                )
                start = self.clock.time
                try:
                    self.attempt.measure(slot, stage, self.read, reply, identity)
                finally:
                    row = self.attempt.rows[-1]
                    row["ms"] = self.clock.time - start
                    self.clock.note(f"Read {row['attempt']}", f"{side} · {stage} · {row['status']}")

    def read(self, delay, identity):
        if delay is None or delay > 1000:
            self.clock.time += 1000
            raise TimeoutError
        self.clock.time += delay
        return identity

    def run(self):
        scans = [self.scan(False)]
        if not scans[0]["endpoints"] and scans[0]["firewall_hint"] == "Missing":
            self.clock.time += 250
            self.clock.note("Windows", "New allow rule · one search retry")
            scans.append(self.scan(True))
        self.clock.note("Connect", "Use the previously verified Demo pair")
        try:
            self.attempt.connect(self, "connect", _LINK.addresses, 0, {})
        except RuntimeError as exc:
            advice = str(exc)
            if self.scenario == "busy":
                advice = "Search port in use. " + advice
        else:
            if self.scenario == "busy":
                advice = (
                    "Discovery did not start. Check for a port conflict before searching again."
                )
            elif self.adapter == ADAPTERS[2]:
                advice = (
                    "Select Studio Ethernet to search. A direct read can use a different route."
                )
            elif self.scenario == "filtered":
                advice = "Multicast is blocked in this example. Check the adapter and app rule."
            elif scans[-1]["endpoints"] < 2:
                advice = "Search missed a monitor. A saved address can still reach it directly."
            elif self.scenario == "duplicate":
                advice = "Two names resolved to one socket. Count the endpoint only once."
            elif self.attempt.attempt > 1:
                advice = "Both identities match again. No setting was replayed."
            else:
                advice = "Only a direct identity check can confirm the pair."
        return Result(tuple(scans), self.attempt.report(), tuple(self.clock.rows), advice)


def rehearse(scenario="clear", adapter=ADAPTERS[0], *, loss=0, latency=35, jitter=10, seed=1):
    """Replay identical inputs deterministically, without examining the host network."""
    if scenario not in SCENARIOS or adapter not in ADAPTERS:
        raise ValueError("Choose a listed scenario and adapter.")
    for value, maximum in ((loss, 100), (latency, 4000), (jitter, 2000), (seed, 9999)):
        if type(value) is not int or not 0 <= value <= maximum:
            raise ValueError("Simulation input out of range.")
    return _Simulation(scenario, adapter, loss, latency, jitter, seed).run()
