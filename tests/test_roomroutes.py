import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from adamcontroller.autorehearsal import HA, MIDI, OSC, Event
from adamcontroller.roomroutes import MAX_ROUTES, Route, preview
from adamcontroller.roomroutesui import RoutingDialog
from adamcontroller.studio import Studio
from tests.qt_helpers import dispose_window


class RoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.s = Studio()
        self.group = self.s.groups[0].id
        self.main = self.s.rooms[0].pairs[0]
        self.same = self.s.rooms[3].pairs[0]
        self.original = self.s.document()

    def test_priority_and_independent_pairs(self):
        routes = (
            Route(self.group, Event(0, MIDI, "down", 127)),
            Route(self.same.id, Event(0, OSC, "step_down", age=499)),
            Route(self.main.id, Event(0, HA, "mute")),
            Route(self.same.id, Event(250, OSC, "step_up", age=500)),
        )
        with patch("socket.socket", side_effect=AssertionError):
            result = preview(self.original, self.s, routes)
        self.assertIn("Conflict", result.events[0][-1])
        self.assertIn("Expired", result.events[-1][-1])
        self.assertEqual([p[-1] for p in result.pairs], [1, 0, 0, 1, 0, 0])
        self.assertEqual(result.pairs[0][4], "Off → On")
        self.assertEqual(result.pairs[3][3], "-9.5 / -9.0")
        self.assertNotIn(self.main.id, result.csv())
        self.assertNotIn(self.s.rooms[0].name, result.csv())
        self.assertEqual(self.original, self.s.document())
        self.assertEqual(result, preview(self.original, self.s, routes))

    def test_group_limit_and_stale_targets(self):
        desk = self.s.rooms[1].pairs[0]
        self.s.configure(desk.id, 0, 0, 0)
        routes = (Route(self.group, Event(0, HA, "step_up")),)
        with self.assertRaises(ValueError):
            preview(self.original, self.s, routes)
        source = self.s.document()
        result = preview(source, self.s, routes)
        self.assertIn("Blocked", result.events[0][-1])
        self.assertTrue(all(p[-1] == 0 for p in result.pairs))
        self.assertEqual(self.s.document(), source)
        with self.assertRaises(ValueError):
            preview(source, self.s, routes + (Route("unknown", Event(1, OSC, "mute")),))
        self.s.remove_group(self.group)
        with self.assertRaises(ValueError):
            preview(source, self.s, routes)

    def test_bounds_and_unordered(self):
        routes = [Route(self.group, Event(i, MIDI, "mute", 127)) for i in range(MAX_ROUTES)]
        report = preview(self.original, self.s, routes)
        self.assertEqual(len(report.events), MAX_ROUTES)
        self.assertEqual(report.pairs[0][-1], MAX_ROUTES)
        self.assertEqual(report.pairs[0][4], "Off → Off")
        for invalid in (
            routes + [routes[-1]],
            routes[::-1],
            [Route(self.group, Event(0, MIDI, "fader", 1))],
        ):
            with self.assertRaises(ValueError):
                preview(self.original, self.s, invalid)

    def test_removed_target_never_selects_the_first_room(self):
        self.s.remove_group(self.group)
        dialog = RoutingDialog(self.s, self.group)
        self.addCleanup(dispose_window, dialog)
        self.assertFalse(dialog.add.isEnabled())
        self.assertIsNone(dialog.target.currentData())
        dialog.target.setCurrentIndex(dialog.target.findData(self.same.id))
        self.assertTrue(dialog.add.isEnabled())
        dialog.add.click()
        self.assertEqual(dialog.report.pairs[3][-1], 1)
        self.assertEqual(dialog.report.pairs[0][-1], 0)

    def test_dialog_example_replay_and_stale(self):
        dialog = RoutingDialog(self.s, self.group)
        self.addCleanup(dispose_window, dialog)
        dialog.show()
        self.app.processEvents()
        self.assertEqual(dialog.target.currentData(), self.group)
        dialog.add.click()
        self.assertEqual(dialog.states.item(0, 6).text(), "1")
        self.assertEqual(dialog.states.item(1, 6).text(), "1")
        dialog.undo.click()
        self.assertFalse(dialog.export.isEnabled())
        dialog.example()
        self.assertEqual(dialog.events.rowCount(), 4)
        self.assertTrue(dialog.export.isEnabled())
        self.assertEqual(self.original, self.s.document())
        self.s.apply(self.same.id, "mute", True)
        with patch("adamcontroller.roomroutesui.save_text") as export:
            dialog.save()
            export.assert_not_called()
        self.assertIn("changed", dialog.notice.text())
        self.assertFalse(dialog.export.isEnabled())
        self.assertEqual(dialog.states.rowCount(), 0)
