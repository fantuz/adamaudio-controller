"""Find OCA endpoints using DNS-SD. Discovery alone can't verify the model."""

from dataclasses import dataclass, field
from ipaddress import IPv4Address
from math import isfinite
from threading import Event
from time import monotonic, sleep

_SERVICE = "_oca._udp.local."
_TCP_SERVICE = "_oca._tcp.local."
MAX_SERVICES = 256


def adapters():
    """Enumerate local IPv4 addresses only when requested. No multicast probe."""
    try:
        from ifaddr import get_adapters  # Provided by zeroconf.
    except ImportError as exc:
        raise RuntimeError("Adapter list unavailable. Use automatic discovery.") from exc
    rows = {}
    for adapter in get_adapters():
        name = "".join(c for c in (adapter.nice_name or "") if c.isprintable()).strip()
        for entry in adapter.ips:
            if not isinstance(entry.ip, str):  # IPv6 addresses are tuples.
                continue
            address = IPv4Address(entry.ip)
            if not (address.is_loopback or address.is_unspecified or address.is_multicast):
                rows[str(address)] = name[:80] or "IPv4"
    return sorted(rows.items())


@dataclass
class Scan:
    """One explicit browse. Only aggregate counts leave the LAN details view."""

    interface: str = ""
    retry: bool = False
    cancel: Event = field(default_factory=Event)
    advertised: int = 0
    unresolved: int = 0
    withdrawn: int = 0
    limited: bool = False
    profiles: list = field(default_factory=list)

    def report(self, hint, count, failed=False):
        if self.cancel.is_set():
            outcome = "Search cancelled"
        elif failed:
            outcome = "Search failed"
        elif count:
            outcome = "Candidates found, identity unverified"
        elif self.unresolved:
            outcome = "Service seen without a usable IPv4 endpoint"
        elif self.advertised:
            outcome = "Services withdrawn"
        else:
            outcome = "No OCA advertisement observed"
        return {
            "outcome": outcome,
            "adapter": "Selected" if self.interface else "Automatic",
            "advertised": self.advertised,
            "unresolved": self.unresolved,
            "withdrawn": self.withdrawn,
            "endpoints": count,
            "limited": self.limited,
            "windows_profiles": list(self.profiles),
            "firewall_hint": hint or "unavailable",
            "retry": self.retry,
        }


def describe_scan(report):
    if not report:
        return "No scan yet. Choose an adapter and use Find monitors."
    profiles = ", ".join(report["windows_profiles"]) or "unavailable"
    return (
        report["outcome"]
        + (" (retry)" if report["retry"] else "")
        + (" · service limit reached" if report["limited"] else "")
        + f"\nAdapter: {report['adapter']}  ·  Services: {report['advertised']}  ·  "
        f"Unresolved: {report['unresolved']}  ·  Withdrawn: {report['withdrawn']}"
        f"\nUDP endpoints: {report['endpoints']}  ·  Windows profiles: {profiles}"
        f"  ·  App rule: {report['firewall_hint']}"
    )


def discover(seconds: float = 3.0, *, include_tcp=False, scan=None) -> list[tuple[str, str, int]]:
    """Return (name, host, port). Only diagnostics opt into tcp:// hosts."""
    if not isfinite(seconds) or seconds <= 0:
        raise ValueError("Discovery duration must be positive and finite.")

    try:
        from zeroconf import IPVersion, ServiceBrowser, ServiceStateChange, Zeroconf
    except ImportError as exc:
        raise RuntimeError("Install zeroconf to use automatic discovery.") from exc

    options = {}
    if scan is not None:
        if scan.cancel.is_set():
            return []
        if scan.interface:
            if scan.interface not in dict(adapters()):
                raise ValueError("The selected IPv4 adapter is unavailable. Choose another.")
            options["interfaces"] = [scan.interface]

    # The browser calls handlers on its own thread. Cancel joins it before we
    # read this dictionary. A changed service replaces its earlier addresses.
    services: dict[str, list[tuple[str, str, int]]] = {}
    observed = set()

    def changed(zeroconf, service_type, name, state_change):
        tcp = service_type == _TCP_SERVICE
        if service_type != _SERVICE and not (include_tcp and tcp):
            return
        key = name.casefold()
        if state_change == ServiceStateChange.Removed:
            services.pop(key, None)
            return
        if scan is not None and scan.cancel.is_set():
            return
        if key not in observed and len(observed) >= MAX_SERVICES:
            if scan is not None:
                scan.limited = True
            return
        observed.add(key)
        # A failed update must not leave the previous address selectable.
        services[key] = []
        # Avoid holding up cancellation on a queue of unresolvable names.
        remaining_ms = int((deadline - monotonic()) * 1000)
        if remaining_ms <= 0:
            return
        try:
            info = zeroconf.get_service_info(service_type, name, timeout=min(500, remaining_ms))
        except (OSError, ValueError):
            return
        if info is None or info.port is None or not 1 <= info.port <= 65535:
            return
        label = name[: -len(service_type) - 1]
        label = "".join(c for c in label if c.isprintable()).strip()
        endpoints = []
        for address in info.parsed_addresses(IPVersion.V4Only):
            try:
                ip = IPv4Address(address)
            except ValueError:
                continue
            if ip.is_multicast or ip.is_unspecified or address == "255.255.255.255":
                continue
            host = f"tcp://{address}" if tcp else address
            endpoints.append((label or address, host, info.port))
        services[key] = endpoints

    zc = Zeroconf(ip_version=IPVersion.V4Only, **options)
    try:
        deadline = monotonic() + seconds
        types = [_SERVICE, _TCP_SERVICE] if include_tcp else _SERVICE
        browser = ServiceBrowser(zc, types, handlers=[changed])
        try:
            if scan is None:
                sleep(seconds)
            else:
                scan.cancel.wait(seconds)
        finally:
            browser.cancel()
    finally:
        zc.close()

    if scan is not None:
        scan.advertised = len(observed)
        scan.unresolved = sum(not group for group in services.values())
        scan.withdrawn = len(observed) - len(services)
        if scan.cancel.is_set():
            return []

    return unique_endpoints(services)


def unique_endpoints(services):
    """Two service instances can advertise the same socket. Return it once."""
    unique = {}
    for key in sorted(services):
        for endpoint in services[key]:
            unique.setdefault(endpoint[1:], endpoint)
    return list(unique.values())
