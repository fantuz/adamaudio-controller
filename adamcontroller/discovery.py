"""Find OCA UDP endpoints using DNS-SD. Discovery alone can't verify the model."""

from ipaddress import IPv4Address
from math import isfinite
from time import monotonic, sleep

_SERVICE = "_oca._udp.local."


def discover(seconds: float = 3.0) -> list[tuple[str, str, int]]:
    """Return unique (display name, IPv4 address, UDP port) candidates."""
    if not isfinite(seconds) or seconds <= 0:
        raise ValueError("Discovery duration must be positive and finite.")

    try:
        from zeroconf import IPVersion, ServiceBrowser, ServiceStateChange, Zeroconf
    except ImportError as exc:
        raise RuntimeError("Install zeroconf to use automatic discovery.") from exc

    # The browser calls handlers on its own thread. Cancel joins it before we
    # read this dictionary. A changed service replaces its earlier addresses.
    services: dict[str, list[tuple[str, str, int]]] = {}

    def changed(zeroconf, service_type, name, state_change):
        key = name.casefold()
        if state_change == ServiceStateChange.Removed:
            services.pop(key, None)
            return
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
            ip = IPv4Address(address)
            if ip.is_multicast or ip.is_unspecified or address == "255.255.255.255":
                continue
            endpoints.append((label or address, address, info.port))
        services[key] = endpoints

    zc = Zeroconf(ip_version=IPVersion.V4Only)
    try:
        deadline = monotonic() + seconds
        browser = ServiceBrowser(zc, _SERVICE, handlers=[changed])
        try:
            sleep(seconds)
        finally:
            browser.cancel()
    finally:
        zc.close()

    # Two service instances can advertise the same socket. Return it once.
    unique = {}
    for key in sorted(services):
        for endpoint in services[key]:
            unique.setdefault(endpoint[1:], endpoint)
    return list(unique.values())
