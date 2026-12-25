"""The controller's command window should be usable with only a keyboard."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAccessible, QAction, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from adamcontroller.theme import STYLE
from adamcontroller.toolswindow import ToolsWindow
from tests.qt_helpers import dispose_window, press_focused


class ToolsWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        owner = self.owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.setStyleSheet(STYLE)
        owner.tools = QPushButton("Tools", owner)
        owner.show()
        self.calls = []
        self.actions = []
        for title in (
            "Studio • rooms and groups…",
            "Virtual speaker lab…",
            "Appearance && keys…",
            "Remember current level",
            "Recall reference",
        ):
            action = QAction(title, owner)
            action.triggered.connect(
                lambda _, name=title: self.calls.append((name, self.app.activeModalWidget()))
            )
            self.actions.append(action)
        self.actions[1].setVisible(False)
        self.actions[-1].setEnabled(False)
        groups = (("Studio", self.actions[:2]), ("Controller", self.actions[2:]))
        self.dialog = ToolsWindow(owner, groups)
        self.dialog.open()
        self.app.processEvents()

    def tearDown(self):
        if self.app.activeModalWidget() is self.dialog:
            self.dialog.reject()
        self.app.processEvents()

    def key(self, key, modifier=Qt.NoModifier):
        press_focused(key, modifier)
        self.app.processEvents()

    def test_lost_focus_fails_before_native_key_delivery(self):
        with patch("tests.qt_helpers.QApplication") as app, patch("tests.qt_helpers.QTest") as qt:
            app.focusWidget.return_value = None
            with self.assertRaisesRegex(AssertionError, "keyboard target"):
                self.key(Qt.Key_Return)
            qt.keyClick.assert_not_called()

    def test_escape_restores_focus_without_running_commands(self):
        d = self.dialog
        self.assertIs(self.app.focusWidget(), d.search)
        self.key(Qt.Key_Return)
        self.assertIs(self.app.activeModalWidget(), d)
        self.key(Qt.Key_Down)
        self.assertIs(self.app.focusWidget(), d.buttons[self.actions[0]])
        self.key(Qt.Key_Down)
        self.assertIs(self.app.focusWidget(), d.buttons[self.actions[2]])
        self.key(Qt.Key_Up)
        self.key(Qt.Key_Up)
        self.assertIs(self.app.focusWidget(), d.buttons[self.actions[3]])
        self.key(Qt.Key_Escape)
        self.assertIsNone(self.app.activeModalWidget())
        self.assertIs(self.app.focusWidget(), self.owner.tools)
        self.assertEqual(self.calls, [])

    def test_search_enter_selects_then_requires_a_fresh_press(self):
        d = self.dialog
        d.search.setText("current level")
        entry = d.buttons[self.actions[3]]
        self.key(Qt.Key_Return)
        self.assertIs(self.app.focusWidget(), entry)
        held = QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier, "\r", True)
        self.app.sendEvent(entry, held)
        self.assertEqual(self.calls, [])
        self.key(Qt.Key_Return)
        self.assertEqual(self.calls, [(self.actions[3].text(), None)])

    def test_search_keypad_enter_skips_disabled_and_handles_changed_results(self):
        d = self.dialog
        d.resize(355, 300)
        self.actions[2].setEnabled(False)
        d.search.setText("controller")
        self.key(Qt.Key_Enter, Qt.KeypadModifier)
        self.assertIs(self.app.focusWidget(), d.buttons[self.actions[3]])
        self.actions[3].setEnabled(False)
        self.key(Qt.Key_Enter, Qt.KeypadModifier)
        self.assertIs(self.app.focusWidget(), d.search)
        self.assertFalse(self.calls)
        self.actions[2].setEnabled(True)
        self.key(Qt.Key_Enter, Qt.KeypadModifier)
        self.assertIs(self.app.focusWidget(), d.buttons[self.actions[2]])
        self.assertFalse(self.calls)
        self.key(Qt.Key_Enter, Qt.KeypadModifier)
        self.assertEqual(self.calls, [(self.actions[2].text(), None)])

    def test_search_enter_leaves_empty_or_unavailable_search_alone(self):
        d = self.dialog
        for text in ("", "   ", "no matches", "recall"):
            d.search.setText(text)
            self.key(Qt.Key_Return)
            self.assertIs(self.app.focusWidget(), d.search)
        d.search.setText("studio")
        held = QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier, "\r", True)
        self.app.sendEvent(d.search, held)
        self.assertIs(self.app.focusWidget(), d.search)
        self.assertEqual(self.calls, [])

    def test_page_and_edge_keys_keep_filter_and_skip_unavailable_actions(self):
        d = self.dialog
        d.search.setText("controller")
        self.key(Qt.Key_Home)
        self.assertIs(self.app.focusWidget(), d.search)
        self.assertEqual(d.search.cursorPosition(), 0)
        self.key(Qt.Key_PageDown)
        self.key(Qt.Key_End)
        self.assertIs(self.app.focusWidget(), d.buttons[self.actions[3]])
        self.key(Qt.Key_Home)
        self.assertIs(self.app.focusWidget(), d.buttons[self.actions[2]])
        self.key(Qt.Key_PageDown)
        self.assertIs(self.app.focusWidget(), d.buttons[self.actions[3]])
        self.key(Qt.Key_PageUp)
        self.assertIs(self.app.focusWidget(), d.buttons[self.actions[2]])
        self.assertEqual(d.count.accessibleName(), "3 tools matching")
        self.assertEqual(self.calls, [])

    def test_keyboard_sections_and_announced_positions(self):
        d = self.dialog
        d.resize(850, 500)
        self.app.processEvents()
        self.key(Qt.Key_F6)
        self.assertIs(self.app.focusWidget(), d.categories)
        self.key(Qt.Key_Down)
        self.key(Qt.Key_Down)
        self.assertEqual(d.categories.currentRow(), 2)
        self.key(Qt.Key_F6)
        first = d.buttons[self.actions[2]]
        self.assertIs(self.app.focusWidget(), first)
        detail = QAccessible.queryAccessibleInterface(first).text(QAccessible.Description)
        self.assertIn("controller. 1 of 2 available", detail.casefold())
        self.assertIn("2 available", d.count.accessibleDescription())
        self.assertIn("Unavailable", d.buttons[self.actions[-1]].accessibleDescription())
        self.key(Qt.Key_Down)
        self.key(Qt.Key_F6, Qt.ShiftModifier)
        self.assertIs(self.app.focusWidget(), d.categories)
        self.key(Qt.Key_F6, Qt.ShiftModifier)
        self.assertIs(self.app.focusWidget(), d.search)
        self.assertEqual(d.categories.currentRow(), 2)
        self.assertFalse(self.calls)

    def test_sections_skip_hidden_rail_and_unavailable_matches(self):
        d = self.dialog
        d.resize(355, 300)
        self.app.processEvents()
        self.assertFalse(d.categories.isVisible())
        d.search.setText("recall")
        self.key(Qt.Key_F6)
        self.assertIs(self.app.focusWidget(), d.search)
        self.assertIn("0 available", d.count.accessibleDescription())
        self.actions[-1].setEnabled(True)
        self.key(Qt.Key_F6)
        self.assertIs(self.app.focusWidget(), d.buttons[self.actions[-1]])
        self.key(Qt.Key_F6)
        self.assertIs(self.app.focusWidget(), d.search)
        self.assertEqual(d.search.text(), "recall")
        self.assertFalse(self.calls)

    def test_global_search_ignores_case_and_order_and_clears_category(self):
        d = self.dialog
        d.resize(800, 500)
        self.app.processEvents()
        self.assertTrue(d.categories.isVisible())
        d.categories.setCurrentRow(1)
        self.assertFalse(d.buttons[self.actions[2]].isVisible())
        d.search.setText("KEYS  controller")
        self.assertEqual(d.categories.currentRow(), 0)
        selected = d.buttons[self.actions[2]]
        self.assertEqual(selected.accessibleName(), "Appearance & keys")
        self.assertEqual([b for b in d.buttons.values() if b.isVisible()], [selected])
        self.key(Qt.Key_Down)
        self.assertIs(self.app.focusWidget(), selected)
        self.key(Qt.Key_Return)
        self.assertEqual(self.calls, [(self.actions[2].text(), None)])

    def test_reload_current_results_when_action_changes(self):
        d = self.dialog
        recall = self.actions[-1]
        entry = d.buttons[recall]
        d.search.setText("recall")
        self.assertTrue(entry.isVisible())
        self.assertFalse(entry.isEnabled())
        self.key(Qt.Key_Down)
        self.assertIs(self.app.focusWidget(), d.search)
        recall.setText("Go to saved level")
        self.assertTrue(d.empty.isVisible())
        self.assertFalse(entry.isVisible())
        recall.setText("Recall −5.0 dB")
        recall.setEnabled(True)
        self.assertTrue(entry.isEnabled())
        self.assertEqual(entry.text(), "Recall −5.0 dB")
        self.assertFalse(d.empty.isVisible())
        recall.setVisible(False)
        self.assertTrue(d.empty.isVisible())
        self.key(Qt.Key_Return)
        self.assertEqual(self.calls, [])

    def test_disabled_launch_button_blocks_click_and_double_dispatch(self):
        d = self.dialog
        self.owner.tools.setEnabled(False)
        entry = d.buttons[self.actions[0]]
        entry.click()
        self.assertEqual(self.calls, [])
        self.owner.tools.setEnabled(True)
        QTest.mouseClick(entry, Qt.LeftButton)
        entry.click()
        self.assertEqual(self.calls, [(self.actions[0].text(), None)])

    def test_focus_follows_navigation_on_short_display(self):
        d = self.dialog
        self.actions[-1].setEnabled(True)
        d.resize(368, 300)
        self.app.processEvents()
        self.key(Qt.Key_Up)
        target = d.buttons[self.actions[-1]]
        self.assertIs(self.app.focusWidget(), target)
        viewport = d.scroll.viewport()
        for width, height in ((368, 300), (590, 330), (368, 275)):
            d.resize(width, height)
            # Check after the native scrollbar and the category rail have settled.
            QTest.qWait(40)
            self.assertIs(self.app.focusWidget(), target)
            rect = target.rect().translated(target.mapTo(viewport, target.rect().topLeft()))
            bar = d.scroll.verticalScrollBar()
            self.assertTrue(
                viewport.rect().contains(rect),
                (viewport.rect(), rect, bar.value(), bar.maximum(), d.size()),
            )
            self.assertEqual(d.scroll.horizontalScrollBar().maximum(), 0)
        self.key(Qt.Key_F, Qt.ControlModifier)
        self.assertIs(self.app.focusWidget(), d.search)
        self.key(Qt.Key_Up)
        self.key(Qt.Key_Space)
        self.assertEqual(self.calls, [(self.actions[-1].text(), None)])
