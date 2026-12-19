"""Short-lived firmware observations. This module owns no device or transport."""

import json
from dataclasses import dataclass, replace
from pathlib import Path
from time import monotonic

from .firmware import application_version, component_versions
from .updates import inventory_comparison

FRESH_SECONDS = 60


@dataclass(frozen=True, eq=False)
class _Request:
    slot: int
    started: float


@dataclass(frozen=True)
class _Reading:
    observed: float | None = None
    model: str | None = None
    profile: str | None = None
    support: str | None = None
    source: str | None = None
    status: str = "Not read"
    application: str | None = None
    build_id: str | None = None
    bootloader: str | None = None
    comparison: str | None = None
    reference: str | None = None

    def unavailable(self, status):
        return replace(
            self,
            status=status,
            application=None,
            build_id=None,
            bootloader=None,
            comparison=None,
            reference=None,
        )

    def public(self, slot, now):
        age = None if self.observed is None else int(now - self.observed)
        expired = age is not None and age >= FRESH_SECONDS
        return {
            "slot": slot + 1,
            "model": self.model,
            "profile": self.profile,
            "support": self.support,
            "source": self.source,
            "age_seconds": age,
            "status": "Stale" if expired else self.status,
            "application": None if expired else self.application,
            "build_id": None if expired else self.build_id,
            "bootloader": None if expired else self.bootloader,
            "comparison": None if expired else self.comparison,
            "reference": None if expired else self.reference,
        }


def _reading(snapshot, now):
    # Only canonical profile data, known transport labels and validated versions
    # can leave this boundary. Never retain the original report or user labels.
    source = (
        "Demo"
        if snapshot.simulated
        else {"tcp": "LAN TCP", "udp": "LAN UDP"}.get(snapshot.transport)
    )
    profile = snapshot.profile
    if not profile or not source:
        return _Reading(now, source=source, status="Unknown device")
    fields = snapshot.fields
    application = identifier = boot = None
    status = "Not reported" if snapshot.a7v_controls else "No application query"
    try:
        if snapshot.a7v_controls:
            application, identifier = application_version(fields, profile.model)
            if application:
                status = "Reported"
    except ValueError:
        status = "Invalid application"
    try:
        boot = component_versions(fields).get(0)
    except ValueError:
        status = "Invalid components"
    comparison = reference = None
    if identifier and not snapshot.simulated:
        comparison, reference = inventory_comparison(identifier, snapshot.firmware_check)
    return _Reading(
        observed=now,
        model=profile.model,
        profile=profile.family,
        support=snapshot.support,
        source=source,
        status=status,
        application=application,
        build_id=identifier,
        bootloader=boot,
        comparison=comparison,
        reference=reference,
    )


class Inventory:
    """One pending read per slot. Superseded and completed tickets never become valid again."""

    def __init__(self, slots, *, clock=monotonic):
        if type(slots) is not int or slots not in (1, 2):
            raise ValueError("Choose one or two firmware slots.")
        self._clock = clock
        self._replay = False
        self._pending = [None] * slots
        self._readings = [_Reading()] * slots

    def begin(self, slot):
        if type(slot) is not int or slot not in range(len(self._readings)):
            raise ValueError("Invalid firmware slot.")
        ticket = _Request(slot, self._clock())
        self._pending[slot] = ticket
        self._readings[slot] = self._readings[slot].unavailable("Reading")
        return ticket

    def finish(self, ticket, snapshot=None):
        slot = ticket.slot
        if slot >= len(self._pending) or self._pending[slot] is not ticket:
            return False
        self._pending[slot] = None
        now = self._clock()
        if snapshot is None or now - ticket.started >= FRESH_SECONDS:
            self._readings[slot] = self._readings[slot].unavailable("No reply")
            return False
        self._readings[slot] = _reading(snapshot, now)
        return True

    def rows(self):
        now = self._clock()
        for slot, ticket in enumerate(self._pending):
            if ticket and now - ticket.started >= FRESH_SECONDS:
                self._pending[slot] = None
                self._readings[slot] = self._readings[slot].unavailable("No reply")
        return [reading.public(index, now) for index, reading in enumerate(self._readings)]

    def report(self):
        """Capture a detached public snapshot, including expiry at this instant."""
        return {
            "format": "adam-controller/firmware-inventory-1",
            "replay": self._replay,
            "expires_after_seconds": FRESH_SECONDS,
            "slots": self.rows(),
        }

    def save(self, path):
        doc = self.report()
        with Path(path).open("x", encoding="utf-8") as output:
            output.write(json.dumps(doc, indent=2) + "\n")


def replay():
    """Step through an isolated synthetic pair. Each yield advances only the example."""
    from .explorer import Snapshot

    now = 0
    example = Inventory(2, clock=lambda: now)
    example._replay = True
    unit = {"Model": "A7V", "Manufacturer": "Simulation"}
    app = {"Application firmware": "2024-01-02 03:04:05", "Firmware ID": "0x10443105"}
    report = Snapshot("", simulated=True, fields={**unit, **app}, transport="demo")
    loader = Snapshot("", simulated=True, fields={**unit, "Firmware components": "#0 1.2.3"})
    first = example.begin(0)
    example.finish(first, report)
    example.finish(example.begin(1), loader)
    yield example, "Slot 1 reports an application build. Slot 2 reports only a bootloader."
    now += 5
    example.finish(first, loader)
    yield example, "Duplicate ignored. The original reading keeps its age."
    now += 5
    late = example.begin(0)
    example.finish(example.begin(0))
    yield example, "Slot 1 timed out. Its previous build is no longer available."
    now += 5
    example.finish(late, report)
    yield example, "An older reply arrived out of order. Slot 1 stays unavailable."
    now += 5
    example.finish(example.begin(0), report)
    yield example, "A fresh reply restores slot 1. Slot 2 has not changed."
    now = FRESH_SECONDS
    yield example, "Slot 2 expired at 60 seconds. Slot 1 is still fresh."
