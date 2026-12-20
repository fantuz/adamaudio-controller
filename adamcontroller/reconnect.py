"""Read-only connection attempts. Retry only a timeout on the last verified target."""

from dataclasses import dataclass
from threading import Event
from time import perf_counter

from .protocol import endpoint

PAUSES = (5, 15)


@dataclass(frozen=True)
class VerifiedLink:
    """Ephemeral. The endpoint and identity must both match in the same slot."""

    addresses: tuple
    identities: tuple
    sides: tuple

    def matches(self, values):
        try:
            return tuple(map(endpoint, values)) == tuple(map(endpoint, self.addresses))
        except ValueError:
            return False


class ConnectionAttempt:
    def __init__(self, previous=None, *, automatic=False):
        self.previous = previous
        self.automatic = automatic
        self.cancel = Event()
        self.rows = []
        self.attempt = 0
        self.outcome = "Not started"
        self.progress = "Checking the last verified monitors…"
        self.stage = ""

    def _check(self):
        if self.cancel.is_set():
            self.outcome = "Cancelled"
            raise RuntimeError("Connection cancelled.")

    def measure(self, slot, stage, func, *args):
        self._check()
        side = self.previous.sides[slot] if self.previous else f"Slot {slot + 1}"
        self.stage = f"{side} · {stage}"
        self.progress = f"Attempt {self.attempt} · {self.stage}"
        started = perf_counter()
        status = "Failed"
        try:
            value = func(*args)
            if self.previous and stage == "Identity" and value != self.previous.identities[slot]:
                status = "Mismatch"
                raise RuntimeError(f"{side} identity changed. Check the monitor assignment.")
            status = "OK"
            return value
        except Exception as exc:
            if isinstance(exc, TimeoutError) or isinstance(exc.__cause__, TimeoutError):
                status = "Timeout"
            raise
        finally:
            self.rows.append(
                {
                    "attempt": self.attempt,
                    "side": side,
                    "stage": stage,
                    "status": status,
                    "ms": round((perf_counter() - started) * 1000, 3),
                }
            )

    def connect(self, session, action, values, ceiling, options):
        """Only a connection read may be retried. Never retry validation or writes."""
        if (
            action not in ("connect", "connect_single")
            or self.attempt
            or (self.automatic and not self.previous)
        ):
            raise ValueError("Start a new read-only connection.")
        session.close()
        self.outcome = "Failed"
        if self.previous and not self.previous.matches(values):
            raise ValueError("The addresses changed. Connect and verify the monitors again.")
        pauses = iter(PAUSES)
        if self.automatic:
            wait = next(pauses)
            self.progress = f"Read timed out. Reconnecting read-only in {wait} s…"
            self.cancel.wait(wait)
        while True:
            self._check()
            self.attempt += 1
            start = len(self.rows)
            try:
                result = session._execute(action, values, ceiling, options)
                self._check()
                self.outcome = "Verified read-only"
                return result
            except Exception as exc:
                session.close()
                self._check()
                if len(self.rows) == start or self.rows[-1]["status"] != "Timeout":
                    raise
                seconds = next(pauses, None)
                if not self.previous or seconds is None:
                    self.outcome = "Timeout"
                    raise RuntimeError(
                        f"{self.stage} timed out. Wait before reconnecting. See LAN details."
                    ) from exc
                self.progress = f"{self.stage} timed out. Retrying read-only in {seconds} s…"
                self.cancel.wait(seconds)

    def report(self):
        return {
            "kind": "Automatic" if self.automatic else "Reconnect" if self.previous else "Connect",
            "outcome": self.outcome,
            "attempts": self.attempt,
            "checks": list(self.rows),
        }
