"""One offline phone rehearsal through the recorder's actual in-memory state machine."""

import hashlib
import ssl
from dataclasses import dataclass
from urllib.parse import urlsplit

from .phone import PhoneServer

# The load contains only a fixed test pattern. It never enters the audio or survey tools.
_RATE = 44100
_PATTERN = b"\x00\x01\x00\xff" * (_RATE * 5 // 2)
_DIGEST = hashlib.sha256(_PATTERN).hexdigest()


@dataclass(frozen=True)
class Scenario:
    name: str
    hint: str
    expected: str


SCENARIOS = {
    "clean": Scenario(
        "Normal transfer", "Confirm both selections and deliver one take.", "Delivered"
    ),
    "expired": Scenario(
        "Expired invitation", "Wait 20 minutes before pairing. Start a new invitation.", "Blocked"
    ),
    "missing": Scenario(
        "Missing display receipt",
        "Wi-Fi drops before the phone confirms the display. Refresh the selection.",
        "Recovered",
    ),
    "late": Scenario(
        "Late display receipt",
        "Leave the page hidden for a minute. Reject its late receipt and refresh.",
        "Recovered",
    ),
    "spikes": Scenario(
        "Wi-Fi delay spikes", "Two probes time out. Use the remaining timing samples.", "Recovered"
    ),
    "untimed": Scenario(
        "All probes lost",
        "Transfer without network timing. Marker checks remain separate.",
        "Delivered",
    ),
    "gap": Scenario(
        "Wi-Fi interrupted", "Lose two upload attempts and retry the same take.", "Recovered"
    ),
    "ack": Scenario(
        "Lost delivery receipt",
        "Lose the reply after delivery. Retry without duplication.",
        "Recovered",
    ),
    "changed": Scenario(
        "Selection changed", "Switch sides before upload. Repeat with the new selection.", "Blocked"
    ),
    "stale": Scenario(
        "Expired timing", "Wait two minutes after the probes. Repeat with fresh timing.", "Blocked"
    ),
}


@dataclass(frozen=True)
class Simulation:
    outcome: str
    probes: int
    attempts: int
    deliveries: int
    timing: str
    events: tuple[tuple[int, str, str], ...]


class _OfflineServer(PhoneServer):
    """No listener, network stack or real deadline. Never patch a running service."""

    def __init__(self):
        super().__init__("127.0.0.1", 0, ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER))
        self.elapsed = 0
        self._address = "virtual.invalid"
        self._issue_invitation()

    def _now(self):
        return 100 + self.elapsed / 1000

    def start(self):
        raise RuntimeError("The virtual phone cannot start a listener.")


def _check(condition):
    if not condition:
        raise RuntimeError("The recorder response differed from the expected rehearsal.")


def simulate(scenario="clean", *, side="Left", delay=15, jitter=8, drift=0):
    """Replay one bounded case. Only relative times and fixed labels leave this function."""
    if scenario not in SCENARIOS or side not in ("Left", "Right"):
        raise ValueError("Unknown virtual phone scenario or side.")
    for value, low, high in ((delay, 1, 400), (jitter, 0, 300), (drift, -1000, 1000)):
        if type(value) is not int or not low <= value <= high:
            raise ValueError("Check the virtual Wi-Fi and clock settings.")
    server = _OfflineServer()
    try:
        return _run(server, scenario, side, delay, jitter, drift)
    finally:
        server.stop()


def _run(server, scenario, side, delay, jitter, drift):
    events = []
    times = []
    task = dict(mode="Check", stage="Before", zone="Desk", side=side)

    def log(stage, message):
        events.append((server.elapsed, stage, message))

    def request(route, data, pcm=b"", *, expected=200, extra=0):
        server.elapsed += delay
        code, reply = server._request(route, bearer, data, pcm)
        server._observe(route, code)
        server.elapsed += delay + extra
        _check(code == expected)
        return reply

    def browser_ms():
        # Browser starts 25 ms ahead. Only its elapsed time accumulates oscillator drift.
        return 100_025 + server.elapsed * (1 + drift / 1_000_000)

    def blocked(attempts):
        _check(server.poll() is None)
        return Simulation("Blocked", len(times), attempts, 0, "", tuple(events))

    server.configure(task)
    server._observe("/", 200)
    bearer = "Bearer " + urlsplit(server.url).fragment
    log("Invitation", "Opened a new virtual page")
    if scenario == "expired":
        server.elapsed += 1_200_000
        request("/pair", {}, expected=410)
        _check(not server.url and "/pair" not in server.connection_steps())
        log("Pair", "410 · Expired invitation rejected")
        return blocked(0)
    bearer = "Bearer " + request("/pair", {})["session"]
    _check(not server.url and "/pair" in server.connection_steps())
    log("Pair", "Paired once · invitation retired")
    selection = request("/task", {})
    if scenario in ("missing", "late"):
        if scenario == "missing":
            server.elapsed += 4500
            log("Display", "Receipt missing · no confirmation")
        else:
            server.elapsed += 60_000
            request("/display", {"receipt": selection["receipt"]}, expected=409)
            log("Display", "409 · Expired receipt rejected")
        _check("/display" not in server.connection_steps())
        old = selection
        selection = request("/task", {})
        request("/display", {"receipt": old["receipt"]}, expected=409)
        _check("/display" not in server.connection_steps())
        log("Refresh", "409 · Previous receipt rejected")
    _check(selection["task"] == task)
    ack = request("/display", {"receipt": selection["receipt"]})
    _check(ack.get("display") is True and "/display" in server.connection_steps())
    log("Display", f"Confirmed · Before / Check / Desk / {side}")

    # Five browser probes, 1.2 s timeout. Vary the return path in a reproducible order.
    for index, quarter in enumerate((2, 1, 4, 0, 3), 1):
        stage = f"Probe {index}"
        if scenario == "untimed" or (scenario == "spikes" and index in (2, 4)):
            server.elapsed += 1200
            log(stage, "Timeout · excluded")
            continue
        start = browser_ms()
        ping = request("/clock", {"start": start}, extra=jitter * quarter // 4)
        end = browser_ms()
        times.append([ping["id"], end])
        log(stage, f"Round trip {end - start:.2f} ms")

    server.elapsed += 5000
    log("Payload", "5 s synthetic pattern · 44.1 kHz")
    metadata = dict(
        ticket=selection["ticket"], rate=_RATE, processing="off", sha256=_DIGEST, times=times
    )
    if scenario in ("changed", "stale"):
        if scenario == "changed":
            server.configure(dict(task, side="Right" if side == "Left" else "Left"))
            log("Selection", "Desktop switched sides")
        else:
            server.elapsed += 120_000
            log("Timing", "Clock probes expired")
        request("/take", metadata, _PATTERN, expected=409)
        log("Upload 1", "409 · Take rejected")
        return blocked(1)

    deliveries = 0
    timing = ""
    for attempt in range(1, 4):
        started = server.elapsed
        stage = f"Upload {attempt}"
        if scenario == "gap" and attempt < 3:
            # Neither request reaches the recorder during this interruption.
            _check(server.poll() is None)
            server.elapsed += 20_000
            log(stage, "Wi-Fi down · no delivery")
        else:
            ack = request("/take", metadata, _PATTERN)
            _check(ack.get("accepted") == selection["ticket"])
            capture = server.poll()
            if capture is not None:
                _check(capture["task"] == task and len(capture["samples"]) == _RATE * 5)
                deliveries += 1
                timing = capture["timing"]
            _check(deliveries == 1 and server.poll() is None)
            if scenario != "ack" or attempt != 1:
                log(stage, "Delivered once" if capture else "Retry confirmed · no duplicate")
                break
            # The browser starts its timeout before sending the request.
            server.elapsed = started + 20_000
            log(stage, "Delivered · reply lost")
        server.elapsed += 500 * attempt
    outcome = (
        "Recovered" if attempt > 1 or scenario in ("missing", "late", "spikes") else "Delivered"
    )
    return Simulation(outcome, len(times), attempt, deliveries, timing, tuple(events))
