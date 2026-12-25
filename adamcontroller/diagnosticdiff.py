"""Compare saved, anonymized reports without addresses, sockets or user-supplied labels."""

import csv
import json
from dataclasses import dataclass
from pathlib import Path

from .servicetest import Package, Port, Result, Service

HEALTH = "Network health"
LAN = "LAN details"
SERVICES = "Services"
MAX_BYTES = 1024 * 1024
UNKNOWN = "Unknown"


@dataclass(frozen=True)
class Observation:
    family: str
    scope: str
    metrics: dict


def _mapping(value):
    if not isinstance(value, dict):
        raise ValueError("Expected a report object.")
    return value


def _records(value, limit):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError("Invalid report rows.")
    return map(_mapping, value)


def _number(value, *, integer=True):
    if value is None:
        return None
    if type(value) not in ((int,) if integer else (int, float)) or not 0 <= value <= 10**12:
        raise ValueError("Invalid count or timing.")
    return value


def _choice(value, choices):
    if not isinstance(value, str) or value not in choices:
        raise ValueError("Unsupported report code.")
    return value


def _health(data):
    mode = _choice(data.get("mode"), ("Demo", "Demo example", "Loopback", "LAN", "Disconnected"))
    metrics = {"Duration (s)": _number(data.get("elapsed_s"), integer=False)}
    for key, title in (
        ("same_target_reconnects", "Reconnects"),
        ("failed_operations", "Failed operations"),
        ("read_cycles", "Read cycles"),
        ("notifications", "Notifications"),
    ):
        metrics[title] = _number(data.get(key))
    slots = set()
    for peer in _records(data.get("slots"), 2):
        slot = _number(peer.get("slot"))
        if slot not in (1, 2) or slot in slots:
            raise ValueError("Invalid or repeated slot.")
        slots.add(slot)
        prefix = f"Slot {slot} · "
        n = _number(peer.get("samples"))
        if n is not None and n > 256:
            raise ValueError("Invalid sample count.")
        metrics[prefix + "Samples"] = n
        for key, title in (
            ("median_ms", "Median (ms)"),
            ("p95_ms", "95th percentile (ms)"),
            ("maximum_ms", "Maximum (ms)"),
        ):
            metrics[prefix + title] = _number(peer.get(key), integer=False) if n else None
        for key, title in (
            ("replies", "Replies"),
            ("timeouts", "Timeouts"),
            ("failures", "Failed requests"),
            ("read_retries", "Read retries"),
            ("after_hint", "Reads after hints"),
            ("polls_without_hint", "Polls without hints"),
        ):
            metrics[prefix + title] = _number(peer.get(key))
        metrics[prefix + "Session (s)"] = _number(peer.get("session_seconds"), integer=False)
    counts = {}
    seen = set()
    for item in _records(data.get("changes_by_field", []), 256):
        slot = _number(item.get("slot"))
        field = item.get("field")
        if not isinstance(field, str) or (slot, field) in seen or slot not in (1, 2):
            raise ValueError("Invalid change summary.")
        seen.add((slot, field))
        for key, title in (
            ("field_hint", "Field hints"),
            ("filter_hint", "Filter hints"),
            ("poll", "Poll changes"),
        ):
            metric = f"Slot {slot} · {title}"
            value = _number(item.get(key))
            total = counts.get(metric, 0)
            counts[metric] = None if value is None or total is None else total + value
    metrics.update(counts)
    return Observation(HEALTH, mode, metrics)


def _lan(data):
    metrics = {}
    if data.get("search"):
        scan = _mapping(data["search"])
        for key, title in (
            ("advertised", "Advertisements"),
            ("endpoints", "Endpoints"),
            ("unresolved", "Unresolved"),
            ("withdrawn", "Withdrawn"),
        ):
            metrics[title] = _number(scan.get(key))
        metrics["Search"] = _choice(
            scan.get("outcome"),
            (
                "Search cancelled",
                "Search failed",
                "Candidates found, identity unverified",
                "Service seen without a usable IPv4 endpoint",
                "Services withdrawn",
                "No OCA advertisement observed",
            ),
        )
        if scan.get("limited") is True:
            metrics["Endpoints"] = None
            metrics["Unresolved"] = None
    if data.get("connection"):
        link = _mapping(data["connection"])
        metrics["Direct read"] = _choice(
            link.get("outcome"),
            ("Not started", "Verified read-only", "Failed", "Cancelled", "Timeout"),
        )
        metrics["Attempts"] = _number(link.get("attempts"))
        if link.get("checks"):
            statuses = [
                _choice(r.get("status"), ("OK", "Failed", "Timeout", "Mismatch"))
                for r in _records(link["checks"], 64)
            ]
            metrics["Direct timeouts"] = statuses.count("Timeout")
            metrics["Identity mismatches"] = statuses.count("Mismatch")
    if not metrics:
        raise ValueError("Empty LAN report.")
    return Observation(LAN, "Search and direct read", metrics)


def _services(data):
    scope = _choice(data.get("scope"), ("temporary-loopback",))
    metrics = {}
    for name, item in _mapping(data.get("checks")).items():
        title = Service[_choice(name, Service.__members__)].value
        state = _mapping(item)
        port = _choice(state.get("port"), Port.__members__)
        https = _choice(state.get("https"), Result.__members__)
        metrics[title + " · Port"] = Port[port].value
        metrics[title + " · HTTPS"] = Result[https].value
    package = data.get("package", "NOT_RUN")
    if package != "NOT_RUN":
        metrics["Home Assistant"] = Package[_choice(package, Package.__members__)].value
    if not metrics:
        raise ValueError("No service observations.")
    return Observation(SERVICES, scope, metrics)


def parse(data):
    raw = _mapping(data)
    if "format" not in raw and set(raw) == {"search", "connection"}:
        return _lan(raw)
    if type(raw.get("schema")) is not int or raw["schema"] != 1:
        raise ValueError("Unsupported report version.")
    if raw.get("format") == "adamaudio-controller/network-health":
        return _health(raw)
    if raw.get("format") == "adamcontroller-service-checks":
        return _services(raw)
    raise ValueError("Expected Network health, LAN details or Services & Security.")


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate report keys.")
    return obj


def load_reports(paths):
    """A replacement is atomic. Never combine old and new files after a failed import."""
    if not 1 <= len(paths) <= 3:
        raise ValueError("Choose one to three reports.")
    result = {}
    for path in paths:
        source = Path(path)
        if not source.is_file():
            raise ValueError("Expected a local file.")
        with source.open("rb") as f:
            buf = f.read(MAX_BYTES + 1)
        if len(buf) > MAX_BYTES:
            raise ValueError("Report too large.")
        try:
            obs = parse(json.loads(buf.decode("utf-8-sig"), object_pairs_hook=_unique))
        except RecursionError as exc:
            raise ValueError("Too many nested objects.") from exc
        if obs.family in result:
            raise ValueError("Choose only one file of each kind.")
        result[obs.family] = obs
    return result


def _display(value):
    if value is None:
        return UNKNOWN
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".")
    return str(value)


def _delta(left, right):
    if left is None or right is None:
        return UNKNOWN
    if left == right:
        return "Same"
    if isinstance(left, str):
        return "Changed"
    return f"{right - left:+.3f}".rstrip("0").rstrip(".")


def compare(before, after):
    """Return fixed-label strings. Never compare unavailable samples as zeros."""
    rows = []
    for family in (LAN, HEALTH, SERVICES):
        a, b = before.get(family), after.get(family)
        if not (a or b):
            continue
        mismatch = a and b and a.scope != b.scope
        if family == HEALTH:
            rows.append(
                (
                    family,
                    "Mode",
                    a.scope if a else UNKNOWN,
                    b.scope if b else UNKNOWN,
                    "Incompatible" if mismatch else "Same" if a and b else UNKNOWN,
                )
            )
        old = a.metrics if a else {}
        new = b.metrics if b else {}
        for name in old.keys() | new.keys():
            x, y = old.get(name), new.get(name)
            rows.append(
                (
                    family,
                    name,
                    _display(x),
                    _display(y),
                    "Incompatible" if mismatch else _delta(x, y),
                )
            )
    return sorted(rows, key=lambda r: (r[0], r[1]))


def observations(reports):
    """Look for co-occurrence, not causes. Local binds and LAN searches use different routes."""
    notes = []
    if LAN in reports:
        values = reports[LAN].metrics
        if values.get("Endpoints") == 0 and values.get("Search") not in (
            "Search failed",
            "Search cancelled",
        ):
            if values.get("Direct read") == "Verified read-only":
                notes.append("No search candidates despite a verified direct read.")
            else:
                notes.append("No search candidates.")
            if SERVICES in reports:
                checks = reports[SERVICES].metrics
                passed = sum(
                    checks.get(s.value + " · HTTPS") == Result.PASSED.value for s in Service
                )
                checked = sum(s.value + " · HTTPS" in checks for s in Service)
                if checked:
                    notes.append(
                        f"Empty search alongside {passed}/{checked} local HTTPS checks passed. "
                        "Local HTTPS does not test multicast discovery."
                    )
        if values.get("Identity mismatches"):
            notes.append("Identity changed. Verify monitor assignments before reconnecting.")
    if SERVICES in reports:
        states = reports[SERVICES].metrics
        if any(
            v not in (Port.FREE.value, Port.AUTO.value)
            for k, v in states.items()
            if k.endswith(" · Port")
        ):
            notes.append("Check proposed ports. An existing listener may be intentional.")
        if any(v != Result.PASSED.value for k, v in states.items() if k.endswith(" · HTTPS")):
            notes.append("At least one temporary HTTPS check did not pass.")
    if HEALTH in reports and any(
        v for k, v in reports[HEALTH].metrics.items() if k.endswith(" · Timeouts")
    ):
        notes.append("The session recorded timeouts.")
    return notes


def _route_advice(values):
    """Keep discovery, identity and recovery outcomes distinct, even after a retry."""
    search = values.get("Search")
    direct = values.get("Direct read")
    if search == "Search failed":
        yield "Search failed. Check the selected adapter and whether discovery can start."
    elif search == "Search cancelled":
        yield "Search was cancelled. Repeat it before drawing conclusions about discovery."
    if search == "Services withdrawn" or values.get("Withdrawn"):
        yield "Services withdrew. Confirm power and Ethernet, then repeat discovery."
    if search == "Service seen without a usable IPv4 endpoint" or values.get("Unresolved"):
        yield "Advertisements arrived. Check IPv4 on the monitor network and selected adapter."
    if search == "No OCA advertisement observed" and values.get("Endpoints") == 0:
        if direct == "Verified read-only":
            yield (
                "Discovery missed candidates while direct verification succeeded. Check the "
                "selected adapter, multicast routing and the app's firewall permission."
            )
        else:
            yield (
                "No advertisements. Check the adapter and Ethernet link. Compare a separate "
                "read-only identity check using a known address."
            )
    elif values.get("Endpoints") and direct != "Verified read-only":
        yield "Discovery found candidates. Verify each identity independently before editing."
    if direct == "Verified read-only":
        if values.get("Direct timeouts") or (values.get("Attempts") or 0) > 1:
            yield (
                "Direct verification succeeded after retries or timeouts. Keep editing locked "
                "until the readback is stable. Avoid repeated rapid reconnects."
            )
    elif direct in ("Failed", "Timeout"):
        yield (
            "Direct verification did not finish. Close competing controllers, wait for a "
            "stable link and verify the saved identities read-only."
        )
    elif direct == "Cancelled":
        yield "Direct verification was cancelled. Identity remains unconfirmed."


def recovery_advice(before, after):
    """Explain saved observations. The anonymous files cannot establish a shared cause."""
    if not (before or after):
        return []
    reports = after or before
    notes = ["Reviewing After." if after else "Reviewing Before only."]
    for group in (after, before):
        if LAN in group and group[LAN].metrics.get("Identity mismatches"):
            stage = "After" if group is after else "Before"
            return [
                f"Stop · {stage} recorded an identity mismatch. Keep editing locked. "
                "Verify the physical assignments independently before comparing slots or reconnecting."
            ]
    if LAN in reports:
        notes.extend(_route_advice(reports[LAN].metrics))
    else:
        notes.append("Add LAN details for discovery and direct verification evidence.")
    if HEALTH not in reports:
        notes.append("Add Network health for response times, timeouts and reconnect counts.")
        return notes
    current = reports[HEALTH]
    if current.scope != "LAN":
        notes.append(
            f"Network health mode · {current.scope}. These figures cannot establish a "
            "physical link problem. Assess LAN details separately."
        )
    else:
        notes.append("Network health mode · LAN. Check that the reports cover the same session.")
    prior = before.get(HEALTH) if after else None
    if prior and prior.scope != current.scope:
        notes.append("Different network modes. Compare matching modes for latency changes.")
        prior = None
    metrics = current.metrics
    reconnects = metrics.get("Reconnects")
    if reconnects:
        notes.append(
            f"Same-target reconnects · {reconnects}. Check for session resets before comparing "
            "counts. Record a fresh, uninterrupted interval."
        )
    for slot in (1, 2):
        prefix = f"Slot {slot} · "
        if prefix + "Samples" not in metrics:
            continue
        facts = []
        p95 = prefix + "95th percentile (ms)"
        value = metrics.get(p95)
        previous = prior.metrics.get(p95) if prior else None
        if value is not None:
            if previous is not None and previous != value:
                direction = "rose" if value > previous else "fell"
                facts.append(f"p95 {direction} from {_display(previous)} to {_display(value)} ms")
            else:
                facts.append(f"p95 {_display(value)} ms")
        else:
            facts.append("response timing unavailable")
        for key in ("Timeouts", "Read retries", "Failed requests"):
            count = metrics.get(prefix + key)
            if count:
                facts.append(f"{key.lower()} {count}")
        action = "Compare similar traffic and confirm the slot assignment."
        if len(facts) > 1:
            action = "Compare a fresh read-only session of similar length."
        if value is None or (metrics.get(prefix + "Samples") or 0) < 20:
            action += " Collect more replies before judging slow responses."
        notes.append(prefix + ", ".join(facts) + ". " + action)
    notes.append(
        "P95 describes the slower replies in the retained window. Verify matching slots and "
        "time periods. Separate reports cannot establish the cause of a delay."
    )
    return notes


HEADERS = ("Report", "Observation", "Before", "After", "Change")


def save(path, before, after, *, simulated=False):
    if not before or not after:
        raise ValueError("Load both groups first.")
    with Path(path).open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADERS)
        if simulated:
            writer.writerow(("Example", "Synthetic reports only", "", "", ""))
        writer.writerows(compare(before, after))
        for stage, reports in (("Before", before), ("After", after)):
            for note in observations(reports):
                writer.writerow(("Context", stage, note, "", ""))
        for note in recovery_advice(before, after):
            writer.writerow(("Next steps", "Offline review", note, "", ""))


def example():
    """Generate two snapshots without starting a listener or enumerating adapters."""
    from .discoverylab import rehearse
    from .networkhealth import sample_health

    def snapshot(fault):
        sim = rehearse("filtered" if fault else "clear")
        health = sample_health().report()
        if not fault:
            peer = health["slots"][1]
            peer.update(timeouts=0, failures=0, read_retries=0, median_ms=4, p95_ms=5, maximum_ms=5)
        services = dict(
            format="adamcontroller-service-checks",
            schema=1,
            scope="temporary-loopback",
            checks={
                s.name: dict(
                    port="BUSY" if fault and s == Service.STUDIO else "FREE", https="PASSED"
                )
                for s in Service
            },
        )
        items = [
            parse(health),
            parse(services),
            parse(dict(search=sim.scans[-1], connection=sim.connection)),
        ]
        return {obs.family: obs for obs in items}

    return snapshot(False), snapshot(True)
