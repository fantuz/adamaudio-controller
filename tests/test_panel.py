"""Backplate changes, mixed reads and identity checks without LAN access."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

from adamcontroller.cli import main
from adamcontroller.panel import watch


class Fixture:
    """No write methods. Only allow the four expected EQ getters."""

    def __init__(self):
        self.voicing = Mock(return_value="UNR")
        self.identity = Mock(return_value=("A7V", "SYNTHETIC-SERIAL"))
        self.level = Mock(return_value=0)
        self.input = Mock(return_value="XLR")
        self.close = Mock()

    def _call(self, obj, level, method):
        if (level, method) != (5, 1) or obj not in range(0x03010065, 0x03010069):
            raise AssertionError("Unexpected method")
        return 3, bytes([0, 255, 1])


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.device = Fixture()
        self.now = 0.0
        for target, fn in (("monotonic", lambda: self.now), ("sleep", self.sleep)):
            p = patch("adamcontroller.panel." + target, side_effect=fn)
            p.start()
            self.addCleanup(p.stop)

    def sleep(self, duration):
        self.now += duration

    def test_three_modes_and_stable_gain(self):
        self.device.voicing.side_effect = ["UNR", "UNR", "Ext", "Ext", "Pure", "Pure", "UNR", "UNR"]
        events = []
        out = watch(self.device, 1.3, events.append)
        self.assertEqual(out["samples"], 4)
        self.assertEqual(out["observed_voicings"], ["Ext", "Pure", "UNR"])
        self.assertEqual(out["raw_gain_values"], [0])
        self.assertEqual(out["different_at_end"], {})
        self.assertEqual(events, out["changes"])
        self.assertNotIn("SYNTHETIC-SERIAL", json.dumps(out))

    def test_transition_skips_mixed_read_and_preserves_nonzero_gain(self):
        self.device.voicing.side_effect = ["UNR", "UNR", "UNR", "Pure", "Pure", "Pure"]
        self.device.level.side_effect = [-2, 6, -8]
        out = watch(self.device, 1)
        self.assertEqual(out["samples"], 2)
        self.assertEqual(out["transition_samples_discarded"], 1)
        self.assertEqual(out["raw_gain_values"], [-8, -2])
        self.assertEqual(out["different_at_end"]["Voicing"], ["UNR", "Pure"])

    def test_serial_replacement_and_other_models_rejected(self):
        for who in [("Sub8 PRO", "id"), ("A7V", "")]:
            self.device.identity.return_value = who
            with self.assertRaises(ValueError):
                watch(self.device, 1)
            self.device.voicing.assert_not_called()
        self.device.identity.side_effect = [("A7V", "one"), ("A7V", "two")]
        with self.assertRaisesRegex(RuntimeError, "changed"):
            watch(self.device, 1)

    def test_cli_json_and_limits(self):
        out = io.StringIO()
        with (
            patch("adamcontroller.cli.Speaker", return_value=self.device) as factory,
            redirect_stdout(out),
            redirect_stderr(io.StringIO()),
        ):
            for invalid in ("0", "301", "nan"):
                self.assertEqual(main(["panel", "192.0.2.1", "--seconds", invalid]), 2)
            factory.assert_not_called()
            self.assertEqual(main(["panel", "192.0.2.1", "--seconds", "1", "--json"]), 0)
        self.assertEqual(len(json.loads(out.getvalue())["changes"]), 1)
        self.device.close.assert_called_once()
        self.assertNotIn("192.0.2.1", out.getvalue())
