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
    "queue_spike": Scenario(
        "One slow reply", "Delay one probe by 300 ms. Check how many paths agree.", "Delivered"
    ),
    "clock_step": Scenario(
        "Clock jump", "Jump the browser clock forward. Withhold the network offset.", "Delivered"
    ),
    "resume": Scenario(
        "Manual retry",
        "Lose the upload reply and two retries. Send the identical take again after reconnecting.",
        "Recovered",
    ),
    "ack": Scenario(
        "Lost delivery receipt",
        "Lose the reply after delivery. Retry without duplication.",
        "Recovered",
    ),
    "sleep": Scenario(
        "Phone wakes after sleep",
        "Resume after 90 seconds. Confirm a fresh display before collecting new probes.",
        "Recovered",
    ),
    "queued": Scenario(
        "Delayed upload",
        "Wait 45 seconds before sending. Check drift and the age of the oldest clock probe.",
        "Delivered",
    ),
    "retake": Scenario(
        "Retake after Wi-Fi outage",
        "Reject an expired upload, confirm the selection again and make a fresh take.",
        "Recovered",
    ),
    "ended": Scenario(
        "Expired during sleep",
        "Wake after 20 minutes. A new invitation is required.",
        "Blocked",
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


def guidance(scenario):
    """Next action for the simulated condition, never a claim about a real phone."""
    return {
        "expired": "Start a new invitation and scan its QR code once.",
        "ended": "Stop the old session. Start a new one and pair again.",
        "changed": "Discard the old take. Refresh and compare the side on both screens.",
        "stale": "Repeat the measurement with new probes. Do not reuse the old audio.",
        "gap": "Keep the page open until the desktop confirms receipt.",
        "queue_spike": "Check clock overlap to see how many probes the estimate used.",
        "clock_step": "Use fresh probes for the next take once the clock is stable.",
        "resume": "The retry confirmed one delivery. No new recording is needed.",
        "ack": "Check the desktop for the take before repeating a measurement.",
        "spikes": "Move closer to Wi-Fi and repeat if timing remains unstable.",
        "untimed": "Network timing is missing. Check acoustic markers separately.",
        "queued": "Check the desktop for receipt. A late upload does not measure sound travel.",
        "retake": "Only the new take was delivered. Review it before continuing.",
        "clean": "Check that the side and position agree before any real recording.",
    }.get(scenario, "Keep the phone awake. Refresh the selection and compare both screens.")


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

    def refresh():
        current = request("/task", {})
        _check(current["task"] == task and "/display" not in server.connection_steps())
        request("/display", {"receipt": selection["receipt"]}, expected=409)
        _check("/display" not in server.connection_steps())
        _check(request("/display", {"receipt": current["receipt"]}).get("display") is True)
        log("Resume", f"Old receipt rejected · fresh display confirmed for {side}")
        return current

    if scenario in ("sleep", "ended"):
        server.elapsed += 90_000 if scenario == "sleep" else 1_200_000
        if scenario == "ended":
            request("/task", {}, expected=410)
            log("Wake", "410 · Session expired while asleep")
            return blocked(0)
        _check("Refresh" in server.progress())
        log("Wake", f"90 s asleep · browser clock drift {90 * drift / 1000:+.2f} ms")
        selection = refresh()

    def capture(*, compact=False):
        # Five browser probes, 1.2 s timeout. Never re-time an old recording.
        probes = []
        for index, quarter in enumerate((2, 1, 4, 0, 3), 1):
            stage = f"Probe {index}"
            if scenario == "untimed" or (scenario == "spikes" and index in (2, 4)):
                server.elapsed += 1200
                log(stage, "Timeout · excluded")
                continue
            step = 1500 if scenario == "clock_step" and index >= 3 else 0
            start = browser_ms() + step
            extra = 300 if scenario == "queue_spike" and index == 4 else jitter * quarter // 4
            ping = request("/clock", {"start": start}, extra=extra)
            end = browser_ms() + step
            probes.append([ping["id"], end])
            if not compact:
                log(stage, f"Round trip {end - start:.2f} ms")
        server.elapsed += 5000
        log("Retake" if compact else "Payload", "5 s synthetic pattern · 44.1 kHz")
        return dict(
            ticket=selection["ticket"], rate=_RATE, processing="off", sha256=_DIGEST, times=probes
        )

    started = server.elapsed
    metadata = capture()
    times = metadata["times"]
    if scenario == "queued":
        server.elapsed += 45_000
        age = server.elapsed - started  # Equal forward delays cancel at server arrival.
        log("Queue", f"Oldest probe {age / 1000:.3f} s · clock drift {age * drift / 1e6:+.2f} ms")
    if scenario == "retake":
        server.elapsed += 125_000
        request("/take", metadata, _PATTERN, expected=409)
        _check(server.poll() is None)
        log("Upload 1", "409 · Wi-Fi restored too late for these probes")
        selection = refresh()
        metadata = capture(compact=True)
        _check(not {v[0] for v in times}.intersection(v[0] for v in metadata["times"]))
        times = metadata["times"]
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
    for attempt in range(2 if scenario == "retake" else 1, 5 if scenario == "resume" else 4):
        started = server.elapsed
        stage = f"Upload {attempt}"
        if scenario == "resume" and attempt in (2, 3):
            server.elapsed += 20_000
            log(stage, "Offline · WAV retained")
        elif scenario == "gap" and attempt < 3:
            # Neither request reaches the recorder during this interruption.
            _check(server.poll() is None)
            server.elapsed += 20_000
            log(stage, "Wi-Fi down · no delivery")
        else:
            if scenario == "resume" and attempt == 4:
                log("Resume", "User retries the same take · no new recording")
            ack = request("/take", metadata, _PATTERN)
            _check(ack.get("accepted") == selection["ticket"])
            capture = server.poll()
            if capture is not None:
                _check(capture["task"] == task and len(capture["samples"]) == _RATE * 5)
                deliveries += 1
                timing = capture["timing"]
            _check(deliveries == 1 and server.poll() is None)
            if scenario not in ("ack", "resume") or attempt != 1:
                log(stage, "Delivered once" if capture else "Retry confirmed · no duplicate")
                break
            # The browser starts its timeout before sending the request.
            server.elapsed = started + 20_000
            log(stage, "Delivered · reply lost")
        server.elapsed += 500 * attempt
    outcome = (
        "Recovered"
        if attempt > 1 or scenario in ("missing", "late", "spikes", "sleep")
        else "Delivered"
    )
    return Simulation(outcome, len(times), attempt, deliveries, timing, tuple(events))
