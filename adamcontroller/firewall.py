"""Read-only hints for a Windows discovery retry. These never authorize network access."""

import os
import sys


def _covers_mdns(ports):
    for item in (ports or "*").split(","):
        first, _, last = item.strip().partition("-")
        if first == "*" or (
            first.isdigit()
            and (last or first).isdigit()
            and int(first) <= 5353 <= int(last or first)
        ):
            return True
    return False


def rule_hint(policy, executable):
    """Check this exact binary, inbound UDP and active profiles. A rule is only a hint."""
    profiles = policy.CurrentProfileTypes
    if not profiles:
        return "unknown"
    path = os.path.normcase(os.path.abspath(executable)).casefold()
    allowed = False
    for rule in policy.Rules:
        app = rule.ApplicationName
        if not app or os.path.normcase(os.path.expandvars(app)).casefold() != path:
            continue
        # NET_FW_RULE_DIR_IN, UDP or NET_FW_IP_PROTOCOL_ANY.
        if not rule.Enabled or rule.Direction != 1 or not rule.Profiles & profiles:
            continue
        if rule.Protocol not in (17, 256):
            continue
        if rule.Protocol == 17 and not _covers_mdns(rule.LocalPorts):
            continue
        if rule.Action == 0:  # NET_FW_ACTION_BLOCK
            return "blocked"
        if rule.Action == 1:
            allowed = True
    return "allow" if allowed else "missing"


def discovery_hint(*, profiles=None):
    if sys.platform != "win32":
        return ""
    try:
        from comtypes import CoInitialize, CoUninitialize
        from comtypes.client import CreateObject

        CoInitialize()
        try:
            policy = CreateObject("HNetCfg.FwPolicy2", dynamic=True)
            if profiles is not None:
                active = policy.CurrentProfileTypes
                profiles.extend(
                    name
                    for flag, name in ((1, "Domain"), (2, "Private"), (4, "Public"))
                    if active & flag
                )
            return rule_hint(policy, sys.executable)
        finally:
            CoUninitialize()
    except Exception:
        # Missing COM support, disabled service or policy restrictions must never
        # prevent the normal explicit scan or the manual IPv4 workflow.
        return "unknown"
