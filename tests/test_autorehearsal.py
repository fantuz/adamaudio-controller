"""Rehearse the four input paths without touching the real controller."""

import unittest
from unittest.mock import patch

from adamcontroller.autorehearsal import (
    DEFAULT_RULES,
    EXAMPLES,
    HA,
    LOCAL,
    MAX_EVENTS,
    MIDI,
    OSC,
    Event,
    rehearse,
)


class AutomationRehearsalTests(unittest.TestCase):
    def setUp(self):
        for target in (
            "socket.socket",
            "adamcontroller.midi._open_input",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.Speaker",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)

    def test_replay_and_stopped_inputs(self):
        for events in EXAMPLES.values():
            self.assertEqual(rehearse(events), rehearse(events))
        result = rehearse(EXAMPLES["Late request and stop"])
        self.assertEqual((result[0].left, result[0].right), (-19, -18))
        self.assertIn("Expired", result[1].outcome)
        self.assertTrue(result[2].outcome.startswith("Stopped"))
        self.assertIn("Conflict", result[3].outcome)
        self.assertTrue(result[4].outcome.startswith("Stopped"))
        self.assertTrue(all((r.left, r.right) == (-19, -18) for r in result))

    def test_midi_presses_dial_and_virtual_absolute_fader(self):
        rows = rehearse(EXAMPLES["Held button and dial"])
        self.assertEqual([r.muted for r in rows[:4]], [True, True, True, False])
        self.assertEqual(rows[1].outcome, "Held button")
        self.assertEqual([r.left for r in rows[4:]], [-19, -18, -19, -18])
        held = rehearse([Event(0, MIDI, "dial", 64)])
        self.assertEqual(held[0].outcome, "Ignored dial value")

    def test_action_priority_ignores_arrival_order(self):
        events = EXAMPLES["Conflicting commands"][:3]
        for sequence in (events, events[::-1]):
            results = rehearse(sequence)
            self.assertEqual(sum("Applied" in r.outcome for r in results), 1)
            self.assertTrue(all(r.conflict and r.muted and not r.dimmed for r in results))
            self.assertEqual(results[0].left, -18)
        rows = rehearse([Event(0, HA, "unmute"), Event(0, OSC, "mute")])
        self.assertIn("Conflict", rows[0].outcome)
        self.assertTrue(rows[-1].muted)

    def test_osc_and_package_messages_and_freshness(self):
        with patch("adamcontroller.osc._decode", return_value=None):
            self.assertEqual(rehearse([Event(0, OSC, "dim")])[0].outcome, "OSC rejected")
        for source in (HA, OSC):
            for key in ("mute", "unmute", "dim", "undim", "step_up", "step_down"):
                event = Event(0, source, key, age=499)
                self.assertIn("Applied", rehearse([event])[0].outcome)
                self.assertIn("/adam/" if source == OSC else "adam_demo_", event.inspect())
                self.assertIn("Expired", rehearse([Event(0, source, key, age=500)])[0].outcome)

    def test_priority_cooldown_and_disarm(self):
        events = EXAMPLES["Rule priority"]
        rows = rehearse((*events, Event(6000, OSC, "mute")), rules=DEFAULT_RULES)
        self.assertIn("Rule Mute", rows[0].outcome)
        self.assertFalse(rows[0].dimmed)
        self.assertFalse(rows[3].muted)
        self.assertIn("Cooldown", rows[3].outcome)
        self.assertFalse(rows[-1].muted)
        self.assertFalse(rehearse(events)[0].muted)

    def test_pair_limits_presets_and_dim(self):
        upper = rehearse([Event(i, HA, "step_up") for i in range(18)])
        self.assertIn("Blocked", upper[-1].outcome)
        self.assertEqual((upper[-1].left, upper[-1].right), (-1, 0))
        lower = rehearse([Event(i, OSC, "step_down") for i in range(23)])
        self.assertIn("Blocked", lower[-1].outcome)
        self.assertEqual((lower[-1].left, lower[-1].right), (-40, -39))
        preset = rehearse(
            [
                Event(0, HA, "mute"),
                Event(1, LOCAL, "quiet"),
                Event(2, OSC, "dim"),
                Event(3, HA, "undim"),
            ]
        )
        self.assertEqual([r.left for r in preset], [-18, -30, -40, -30])
        self.assertTrue(all(r.muted for r in preset))

    def test_input_bounds_and_order(self):
        for args in (
            (0, MIDI, "up", 128),
            (0, OSC, "step_up", 1),
            (False, OSC, "mute"),
            (0, "unknown", "up"),
            (0, HA, "other"),
            (0, MIDI, "down", 1, 2),
        ):
            with self.assertRaises(ValueError):
                Event(*args)
        events = [Event(i, HA, "mute") for i in range(MAX_EVENTS)]
        self.assertEqual(len(rehearse(events)), MAX_EVENTS)
        for invalid in (events[::-1], events + events[:1], [object()]):
            with self.assertRaises(ValueError):
                rehearse(invalid)
