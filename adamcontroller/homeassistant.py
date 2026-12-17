"""Generate a Home Assistant package without handling credentials or opening sockets."""

import json
from functools import partial

from .automation import http_base

_COMMANDS = (
    ("step_down", "step", -1),
    ("step_up", "step", 1),
    ("mute", "mute", True),
    ("unmute", "mute", False),
    ("dim", "dim", True),
    ("undim", "dim", False),
)


def _entity(field: str, title: str, unit: str = "", *, prefix, caption) -> list[str]:
    """Keep missing trim readings unavailable, including on an otherwise healthy pair."""
    value = f"value_json.get('{field}')"
    checks = [
        "value_json is mapping",
        "value_json.get('connected') is true",
        "value_json.get('mode') in ['demo', 'live']",
    ]
    lines = [
        f'      - name: "{caption} {title}"',
        f"        unique_id: {prefix}_{field}",
    ]
    if unit:
        lines.append(f'        unit_of_measurement: "{unit}"')
        # Jinja's number test also accepts booleans.
        checks.extend((f"{value} is number", f"{value} is not boolean"))
        if field == "age_ms":
            checks.append(f"{value} >= 0")
    elif field == "model":
        checks.extend((f"{value} is string", f"{value} | trim | length > 0"))
    elif field != "mode":
        checks.append(f"{value} is boolean")

    availability = "\n          and ".join(checks)
    lines.extend(
        [
            "        availability: >-",
            "          {{ " + availability + " }}",
            "        value_template: >-",
            "          {{ " + value + " if value_json is mapping else none }}",
        ]
    )
    return lines


def home_assistant_yaml(port: int, controls: bool = False, *, target: str = "") -> str:
    """Return a local REST package with one shared poll and optional fixed Demo actions."""
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Choose an HTTP port from 1024 to 65535.")
    if type(controls) is not bool:
        raise ValueError("Choose whether to include Demo commands.")
    base = f"http://127.0.0.1:{port}{http_base(target)}"
    prefix = f"adam_studio_{target}" if target else "adam_controller"
    commands = prefix if target else "adam_demo"
    caption = f"ADAM Studio {target[:8]}" if target else "ADAM Controller"
    entity = partial(_entity, prefix=prefix, caption=caption)
    auth = f"Authorization: !secret {prefix}_authorization"
    lines = [
        "# ADAM Controller Home Assistant package for a shared loopback interface.",
        f"# Set {prefix}_authorization in Home Assistant's secrets.yaml.",
        "rest:",
        f'  - resource: "{base}/status"',
        "    method: GET",
        "    scan_interval: 5",
        "    timeout: 3",
        "    headers:",
        f"      {auth}",
        "    sensor:",
        *entity("mode", "mode"),
        *entity("model", "model"),
        *entity("left_db", "left trim", "dB"),
        *entity("right_db", "right trim", "dB"),
        *entity("age_ms", "sample age", "ms"),
        "    binary_sensor:",
        *entity("muted", "all muted"),
        *entity("dimmed", "dimmed"),
        *entity("controls", "Demo commands enabled"),
    ]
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
