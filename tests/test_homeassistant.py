"""Offline checks of the exact fields, templates and actions in the exported package."""

import json
import os
import re
import unittest
from unittest.mock import patch

from adamcontroller.homeassistant import home_assistant_dashboard, home_assistant_yaml

AUTHORIZATION = "Authorization: !secret adam_controller_authorization"


def entities(package):
    """Index emitted blocks by the stable names Home Assistant stores in its registry."""
    records = {}
    for block in package.split("\n      - name: ")[1:]:
        _, identifier, *body = block.splitlines()
        key = identifier.removeprefix("        unique_id: adam_controller_")
        if key in records:
            raise AssertionError(f"Duplicate entity {key}")
        records[key] = "\n".join(body)
    return records


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.readonly = home_assistant_yaml(8765)
        self.commands = home_assistant_yaml(8765, controls=True)
        self.sensors = entities(self.readonly)

    def test_shared_poll_and_timeout(self):
        self.assertEqual(self.readonly.count("/v1/status"), 1)
        self.assertIn(
            'rest:\n  - resource: "https://127.0.0.1:8765/v1/status"\n'
            "    method: GET\n    scan_interval: 5\n    timeout: 3\n"
            "    headers:\n      " + AUTHORIZATION + "\n    sensor:\n",
            self.readonly,
        )

    def test_no_commands_by_default(self):
        self.assertEqual(self.readonly, home_assistant_yaml(8765, False))
        self.assertTrue(self.commands.startswith(self.readonly))
        for text in ("rest_command:", "/v1/command", "payload:", "method: post"):
            self.assertNotIn(text, self.readonly)

    def test_only_literal_loopback_endpoints(self):
        for port in (1024, 8765, 65535):
            with self.subTest(port=port):
                package = home_assistant_yaml(port, True)
                urls = re.findall(r'(?:resource|url): "([^"]+)"', package)
                local = f"https://127.0.0.1:{port}/v1/"
                self.assertEqual(urls, [local + "status"] + [local + "command"] * 6)
                self.assertNotIn("resource_template", package)

    def test_port_rejects_invalid_values_and_yaml_injection(self):
        for port in (None, True, False, 0, -1, 1023, 65536, 1234.0, "8765", "8765\nother:"):
            with self.subTest(port=port), self.assertRaises(ValueError):
                home_assistant_yaml(port)

    def test_command_export_requires_boolean(self):
        for controls in (None, 0, 1, "true", "false", []):
            with self.subTest(controls=controls), self.assertRaises(ValueError):
                home_assistant_yaml(8765, controls)

    def test_secrets_are_always_indirect(self):
        token = "abc123" * 8
        with patch.dict(os.environ, ADAM_CONTROLLER_TOKEN=token):
            for enabled in (False, True):
                package = home_assistant_yaml(8765, enabled)
                self.assertNotIn(token, package)
                self.assertNotIn("Bearer", package)
                headers = [s.strip() for s in package.splitlines() if "Authorization:" in s]
                self.assertEqual(headers, [AUTHORIZATION] * (7 if enabled else 1))

    def test_no_io_and_stable_output(self):
        with (
            patch("socket.socket", side_effect=AssertionError("No connection")),
            patch("builtins.open", side_effect=AssertionError("No file access")),
        ):
            self.assertEqual(home_assistant_yaml(8765, True), self.commands)
        self.assertTrue(self.commands.endswith("\n"))
        self.assertNotIn("\t", self.commands)

    def test_sensor_fields_and_stable_unique_ids(self):
        scalar, binary = self.readonly.split("\n    binary_sensor:\n")
        self.assertEqual(
            set(self.sensors),
            {
                "model",
                "mode",
                "left_db",
                "right_db",
                "age_ms",
                "muted",
                "dimmed",
                "controls",
                "difference_db",
                "pair_known",
                "aging",
            },
        )
        self.assertEqual(scalar.count("unique_id:"), 6)
        self.assertEqual(binary.count("unique_id:"), 5)
        self.assertEqual(self.sensors, entities(home_assistant_yaml(9966)))

    def test_availability_requires_connected_and_recognized_mode(self):
        for key, block in self.sensors.items():
            with self.subTest(field=key):
                availability, value = block.split("        value_template: >-\n")
                self.assertIn("availability: >-\n          {{ value_json is mapping", availability)
                self.assertIn("value_json.get('connected') is true", availability)
                self.assertIn("value_json.get('mode') in ['demo', 'live']", availability)
                self.assertIn("value_json.get('age_ms') is integer", availability)
                self.assertIn("value_json.get('age_ms') >= 0", availability)
                self.assertIn("value_json.get('age_ms') < 7000", availability)
                self.assertIn("if value_json is mapping", value)
                self.assertIn("else none }}", value)
                if key not in ("difference_db", "pair_known", "aging"):
                    self.assertIn(f"(value_json.get('{key}'))", value)
                self.assertNotIn("default(", block)

    def test_trim_independence_and_age_guards(self):
        for key in ("left_db", "right_db"):
            with self.subTest(field=key):
                block = self.sensors[key]
                self.assertIn('unit_of_measurement: "dB"', block)
                self.assertIn(f"value_json.get('{key}') is number", block)
                self.assertIn(f"value_json.get('{key}') is not boolean", block)
                self.assertIn(f"-20 <= value_json.get('{key}') <= 6", block)
                self.assertIn(f"value_json.get('{key}') % 0.5 == 0", block)
        self.assertNotIn("left_db", self.sensors["right_db"])
        self.assertNotIn("right_db", self.sensors["left_db"])
        self.assertIn('unit_of_measurement: "ms"', self.sensors["age_ms"])

    def test_derivations_share_the_existing_response(self):
        diff = self.sensors["difference_db"]
        self.assertIn('unit_of_measurement: "dB"', diff)
        self.assertIn("value_json.get('right_db') - value_json.get('left_db')", diff)
        for key in ("left_db", "right_db"):
            for block in (diff, self.sensors["pair_known"]):
                self.assertIn(f"value_json.get('{key}') is number", block)
        self.assertIn("value_json.get('age_ms') >= 5000", self.sensors["aging"])
        self.assertNotIn("states(", self.readonly)
        self.assertEqual(self.readonly.count("resource:"), 1)

    def test_read_only_dashboard_uses_default_entity_names_without_secrets(self):
        token = "ab" * 24
        with patch.dict(os.environ, ADAM_CONTROLLER_TOKEN=token):
            dashboard = home_assistant_dashboard()
        self.assertEqual(dashboard, home_assistant_dashboard())
        self.assertEqual(dashboard.count("type: entities"), 2)
        self.assertEqual(dashboard.count("show_header_toggle: false"), 2)
        parts = self.readonly.split("\n    binary_sensor:\n")
        expected = {
            domain + "." + name.lower().replace(" ", "_")
            for domain, part in zip(("sensor", "binary_sensor"), parts)
            for name in re.findall(r'- name: "([^"]+)"', part)
        }
        identifiers = re.findall(r"- entity: (\S+)", dashboard)
        self.assertEqual(len(identifiers), 11)
        self.assertEqual(set(identifiers), expected)
        self.assertIn("sensor.adam_controller_left_trim", identifiers)
        self.assertIn("binary_sensor.adam_controller_both_trims_known", identifiers)
        for fragment in (
            token,
            "!secret",
            "authorization",
            "http:",
            "service:",
            "action:",
            "rest_command",
        ):
            self.assertNotIn(fragment, dashboard.lower())

    def test_nonempty_model_and_boolean_sensors(self):
        self.assertIn("value_json.get('model') is string", self.sensors["model"])
        self.assertIn("value_json.get('model') | trim | length > 0", self.sensors["model"])
        for key in ("muted", "dimmed", "controls"):
            self.assertIn(f"value_json.get('{key}') is boolean", self.sensors[key])

    def test_exact_json_types_and_actions(self):
        actions = self.commands.split("\nrest_command:\n")[1]
        self.assertNotIn("{{", actions)
        expected = {
            "step_up": ("step", 1),
            "step_down": ("step", -1),
            "mute": ("mute", True),
            "unmute": ("mute", False),
            "dim": ("dim", True),
            "undim": ("dim", False),
        }
        for block in actions.split("  adam_demo_")[1:]:
            name, _, body = block.partition(":\n")
            action, value = expected.pop(name)
            with self.subTest(command=name):
                self.assertIn("    method: post\n    headers:\n      " + AUTHORIZATION, body)
                self.assertIn('    content_type: "application/json"', body)
                self.assertIn("    timeout: 3", body)
                (payload,) = re.findall(r"    payload: '([^']+)'", body)
                data = json.loads(payload)
                self.assertEqual(data, {"action": action, "value": value})
                self.assertIs(type(data["value"]), type(value))
        self.assertEqual(expected, {})
