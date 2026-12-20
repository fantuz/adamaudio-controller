"""Generate a Home Assistant package and dashboard without credentials or I/O."""

import json

from .automation import FRESH_SECONDS, http_base
from .stereo import MAX_LEVEL, MIN_LEVEL

_POLL_SECONDS = 5
_SENSORS = {
    "mode": "mode",
    "model": "model",
    "left_db": "left trim",
    "right_db": "right trim",
    "age_ms": "sample age",
    "difference_db": "trim difference",
}
_FLAGS = {
    "muted": "all muted",
    "dimmed": "dimmed",
    "controls": "Demo commands enabled",
    "pair_known": "both trims known",
    "aging": "sample aging",
}

_COMMANDS = (
    ("step_down", "step", -1),
    ("step_up", "step", 1),
    ("mute", "mute", True),
    ("unmute", "mute", False),
    ("dim", "dim", True),
    ("undim", "dim", False),
)


def _trim(field):
    value = f"value_json.get('{field}')"
    # Jinja's number test includes booleans. Check bounds before arithmetic.
    return (
        f"{value} is number and {value} is not boolean"
        f" and {MIN_LEVEL / 2:g} <= {value} <= {MAX_LEVEL / 2:g}"
        f" and {value} % 0.5 == 0"
    )


def _entity(field: str, title: str, prefix, caption, target) -> list[str]:
    """Guard the expression itself too. Consumers may render it even when unavailable."""
    value = f"value_json.get('{field}')"
    checks = [
        "value_json is mapping",
        "value_json.get('connected') is true",
        "value_json.get('mode') in ['demo', 'live']",
        "value_json.get('age_ms') is integer",
        "value_json.get('age_ms') >= 0",
        f"value_json.get('age_ms') < {FRESH_SECONDS * 1000}",
    ]
    if target:
        checks.extend(
            ("value_json.get('mode') == 'demo'", f"value_json.get('target_id') == '{target}'")
        )
    lines = [
        f'      - name: "{caption} {title}"',
        f"        unique_id: {prefix}_{field}",
    ]
    if field.endswith("_db"):
        lines.append('        unit_of_measurement: "dB"')
    if field == "age_ms":
        lines.append('        unit_of_measurement: "ms"')
    elif field == "aging":
        value = f"value_json.get('age_ms') >= {_POLL_SECONDS * 1000}"
    elif field in ("left_db", "right_db"):
        checks.append(_trim(field))
    elif field == "difference_db":
        checks.extend((_trim("left_db"), _trim("right_db")))
        value = "value_json.get('right_db') - value_json.get('left_db')"
    elif field == "pair_known":
        value = _trim("left_db") + " and " + _trim("right_db")
    elif field == "model":
        checks.extend((f"{value} is string", f"{value} | trim | length > 0"))
    elif field in _FLAGS:
        checks.append(f"{value} is boolean")
        if field == "controls":
            checks.append(f"(value_json.get('mode') == 'demo' or {value} is false)")

    availability = "\n          and ".join(checks)
    lines.extend(
        [
            "        availability: >-",
            "          {{ " + availability + " }}",
            "        value_template: >-",
            "          {{ (" + value + ") if " + availability + " else none }}",
        ]
    )
    return lines


def home_assistant_yaml(port: int, controls: bool = False, *, target: str = "") -> str:
    """Return a local REST package with one shared poll and optional fixed Demo actions."""
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Choose an HTTPS port from 1024 to 65535.")
    if type(controls) is not bool:
        raise ValueError("Choose whether to include Demo commands.")
    base = f"https://127.0.0.1:{port}{http_base(target)}"
    prefix = f"adam_studio_{target}" if target else "adam_controller"
    commands = prefix if target else "adam_demo"
    caption = f"ADAM Studio {target[:8]}" if target else "ADAM Controller"
    auth = f"Authorization: !secret {prefix}_authorization"
    lines = [
        "# ADAM Controller Home Assistant package for a shared loopback interface.",
        "# Keep HTTPS verification on. Trust the issuer shown under TLS… on the desktop.",
        "# Automatic issuer changes on app restart. For unattended use see docs/HTTPS.md.",
        f"# Set {prefix}_authorization in Home Assistant's secrets.yaml.",
        "rest:",
        f'  - resource: "{base}/status"',
        "    method: GET",
        f"    scan_interval: {_POLL_SECONDS}",
        "    timeout: 3",
        "    headers:",
        f"      {auth}",
    ]
    for domain, fields in (("sensor", _SENSORS), ("binary_sensor", _FLAGS)):
        lines.append(f"    {domain}:")
        for field, title in fields.items():
            lines.extend(_entity(field, title, prefix, caption, target))
    if controls:
        lines.extend(("", "# Each action queues a single Demo command.", "rest_command:"))
        for name, action, value in _COMMANDS:
            payload = json.dumps({"action": action, "value": value}, separators=(",", ":"))
            lines.extend(
                [
                    f"  {commands}_{name}:",
                    f'    url: "{base}/command"',
                    "    method: post",
                    "    headers:",
                    f"      {auth}",
                    '    content_type: "application/json"',
                    f"    payload: '{payload}'",
                    "    timeout: 3",
                ]
            )
    return "\n".join(lines) + "\n"


def home_assistant_dashboard() -> str:
    """Local controller only. Use the default entity IDs derived from the displayed names."""
    lines = [
        "# For the desktop package. Adjust entity IDs if they differ in Home Assistant.",
        "title: ADAM Controller",
        "views:",
        "  - title: Monitors",
        "    path: adam-monitors",
        "    cards:",
    ]
    groups = (
        ("Stereo", ("left_db", "right_db", "difference_db", "pair_known", "muted", "dimmed")),
        ("Session", ("mode", "model", "age_ms", "aging", "controls")),
    )
    for title, fields in groups:
        lines.extend(
            [
                "      - type: entities",
                f"        title: {title}",
                "        show_header_toggle: false",
                "        entities:",
            ]
        )
        for field in fields:
            domain, names = ("sensor", _SENSORS) if field in _SENSORS else ("binary_sensor", _FLAGS)
            slug = names[field].lower().replace(" ", "_")
            label = (
                "Trim difference (right minus left)"
                if field == "difference_db"
                else names[field].capitalize()
            )
            lines.extend(
                [
                    f"          - entity: {domain}.adam_controller_{slug}",
                    f"            name: {label}",
                ]
            )
    return "\n".join(lines) + "\n"
