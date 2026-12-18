"""Exercise the installed planner widgets using private, temporary layouts only."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from adamcontroller import bass, bassio, bassopt
from adamcontroller.bassui import BassDialog
from adamcontroller.placement import Plan, save_plan
from tests.qt_helpers import dispose_window


class BassWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.discover",
            "adamcontroller.session.Speaker",
            "adamcontroller.phone.PhoneServer.start",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.present = self.enterContext(patch.object(bassio, "has_recovery", return_value=False))
        self.recover = self.enterContext(patch.object(bassio, "recover", return_value=None))
        self.auto = self.enterContext(patch.object(bassio, "autosave"))
        self.clear = self.enterContext(patch.object(bassio, "clear_recovery"))
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def dialog(self, demo=True):
        owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.demo_enabled = demo
        d = BassDialog(owner)

        def finish():
            d.search.cancel()
            self.wait_search(d)
            d.dirty = False
            dispose_window(d)

        self.addCleanup(finish)
        d.resize(960, 680)
        d.show()
        self.app.processEvents()
        return d

    def wait_search(self, d):
        deadline = time.monotonic() + 30
        while d.search.job and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertIsNone(d.search.job)
        self.app.processEvents()

    def test_start_disconnected_and_demo_examples_are_optional(self):
        d = self.dialog(False)
        self.assertTrue(d.examples.isHidden())
        self.assertEqual(d.tabs.count(), 6)
        self.assertFalse(d.plan.subs)
        self.assertFalse(d.filters.isEnabled())
        self.assertFalse(d.undo.isEnabled())
        self.assertIsNone(d.search.job)
        d._example(2)
        self.assertFalse(d.plan.subs)
        self.recover.assert_not_called()
        self.auto.assert_not_called()

    def test_six_pages_render_and_map_uses_ear_height(self):
        d = self.dialog()
        self.assertTrue(d.examples.isVisible())
        d.topology.setCurrentIndex(2)
        for i in range(6):
            with self.subTest(tab=i):
                d.tabs.setCurrentIndex(i)
                self.app.processEvents()
                self.assertFalse(d.grab().isNull())
        d.tabs.setCurrentIndex(4)
        d.frequency.setValue(112)
        self.assertEqual(d.map_hz.value(), 112)
        self.assertFalse(d.map_view.image.isNull())
        self.assertEqual(d.map_table.rowCount(), 5)
        for i, seat in enumerate(bassopt.points(d.plan)):
            target = bass.response(d.plan, [112], seat=seat).db[0]
            self.assertAlmostEqual(float(d.map_table.item(i, 1).text()), target, delta=0.051)
            self.assertEqual(d.map_table.item(i, 2).text(), "—")
        d.map_hz.setValue(300)
        self.assertEqual(d.frequency.value(), 300)
        self.assertIn("300 Hz", d.map_info.text())

    def test_dual_link_history_and_invalid_geometry(self):
        d = self.dialog()
        d.topology.setCurrentIndex(2)
        d.sub_fields["gain"].setValue(-3)
        d.sub_pick.setCurrentIndex(1)
        d.sub_model.setCurrentText("Sub10 PRO")
        d.polarity.click()
        independent = d.plan
        self.assertEqual(independent.subs[1].model, "Sub10 PRO")
        self.assertEqual(independent.subs[1].gain, 0)
        self.assertTrue(independent.subs[1].invert)
        self.assertFalse(independent.subs[0].invert)
        d.shared.click()
        self.assertEqual(d.plan.subs[1].gain, -3)
        self.assertFalse(d.plan.subs[1].invert)
        d.sub_fields["delay"].setValue(1.75)
        d.sub_fields["x"].setValue(2.93)
        self.assertEqual([s.delay for s in d.plan.subs], [1.75, 1.75])
        self.assertNotEqual(d.plan.subs[0].x, d.plan.subs[1].x)
        saved = d.plan
        d.dimensions["seat_x"].setValue(15)
        self.assertEqual(saved, d.plan)
        self.assertEqual(d.dimensions["seat_x"].value(), saved.room.seat_x)
        self.assertIn("previous", d.status.text())
        d.undo.click()
        self.assertNotEqual(d.plan, saved)
        d.redo.click()
        self.assertEqual(d.plan, saved)
        d.topology.setCurrentIndex(0)
        self.assertFalse(d.plan.shared)
        self.assertEqual(d.plan.subs, ())

    def test_filter_timing_and_masked_plots(self):
        d = self.dialog()
        d.topology.setCurrentIndex(1)
        d.tabs.setCurrentIndex(1)
        hp, low = d.branches["hp"]
        lp, high = d.branches["lp"]
        hp.setCurrentIndex(bass.FILTERS.index("BW2"))
        low.setValue(65)
        high.setValue(95)
        self.assertEqual((d.plan.hp, d.plan.hp_hz, d.plan.lp_hz), ("BW2", 65, 95))
        np.testing.assert_allclose(d.filter_plot.traces[-1][1], bass.response(d.plan).db)
        lp.setCurrentIndex(bass.FILTERS.index("Off"))
        self.assertFalse(high.isEnabled())
        d.tabs.setCurrentIndex(2)
        d.inspect_hz.setValue(91)
        for i, unit in enumerate(("°", "ms", "dB", "dB")):
            d.plot_mode.setCurrentIndex(i)
            self.assertEqual(d.phase_plot.unit, unit)
            self.assertEqual(d.details.rowCount(), 3)
            self.assertFalse(d.phase_plot.grab().isNull())
        self.assertIn("loss", d.inspector.text())

    def test_popups_have_full_height_and_escape_keeps_the_plan(self):
        d = self.dialog()
        d.topology.setCurrentIndex(2)
        d.activateWindow()
        start = d.plan
        for page, choice in (
            (0, d.topology),
            (0, d.sub_model),
            (1, d.branches["lp"][0]),
            (2, d.plot_mode),
            (3, d.search.priority),
        ):
            with self.subTest(page=page, control=choice.accessibleName()):
                d.tabs.setCurrentIndex(page)
                choice.setFocus()
                QTest.qWait(20)
                choice.showPopup()
                try:
                    QTest.qWait(20)
                    view = choice.view()
                    self.assertTrue(view.isVisible())
                    box = view.viewport().rect()
                    for i in range(choice.count()):
                        rect = view.visualRect(view.model().index(i, 0))
                        self.assertGreaterEqual(rect.top(), box.top())
                        self.assertLessEqual(rect.bottom(), box.bottom())
                    self.assertEqual(view.verticalScrollBar().maximum(), 0)
                    QTest.keyClick(view, Qt.Key_End)
                    QTest.keyClick(view, Qt.Key_Escape)
                    self.assertEqual(d.plan, start)
                finally:
                    choice.hidePopup()

    def test_search_cancel_rejects_late_result_and_preview_is_explicit(self):
        d = self.dialog()
        d.tabs.setCurrentIndex(3)
        first = d.plan
        d.search.run_button.click()
        self.assertIsNotNone(d.search.job)
        self.assertFalse(d.open_button.isEnabled())
        self.assertFalse(d.tabs.isTabEnabled(1))
        d.search.cancel_button.click()
        self.wait_search(d)
        self.assertEqual(d.plan, first)
        self.assertFalse(d.search.choices)
        self.assertTrue(d.open_button.isEnabled())
        d.search.run_button.click()
        self.wait_search(d)
        self.assertEqual(d.search.progress.value(), 100)
        self.assertGreater(len(d.search.choices), 1)
        self.assertEqual(d.plan, first)
        index = next(i for i, item in enumerate(d.search.choices) if item.layout != first)
        choice = d.search.choices[index].layout
        d.search.grid.setCurrentCell(index, 0)
        d.search.seat.setCurrentIndex(3)
        self.assertEqual(d.plan, first)
        d.search.use.click()
        self.assertEqual(d.plan, choice)
        self.assertFalse(d.search.choices)
        d.undo.click()
        self.assertEqual(d.plan, first)

    def test_pin_recall_level_match_and_export_comparison(self):
        d = self.dialog()
        d.tabs.setCurrentIndex(5)
        c = d.compare
        c.name.setText("Desk")
        c.add.click()
        self.assertEqual(c.selected()[0], "Desk")
        self.assertEqual(c.grid.rowCount(), 2)
        c.name.setText("desk")
        c.add.click()
        self.assertIn("unique", c.status.text())
        d.tabs.setCurrentIndex(0)
        d.topology.setCurrentIndex(2)
        d.tabs.setCurrentIndex(5)
        self.assertEqual(len(c.plot.traces), 2)
        c.match.click()
        np.testing.assert_allclose(c.plot.traces[0][1], bass.response(d.plan).db)
        self.assertIn("Worst seat", c.readout.text())
        for suffix in ("html", "json", "csv"):
            path = self.folder / ("comparison." + suffix)
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                c.export_button.click()
            self.assertIn("Desk", path.read_text(encoding="utf-8"))
        c.use.click()
        self.assertFalse(d.plan.subs)
        d.undo.click()
        self.assertEqual(len(d.plan.subs), 2)
        c.remove.click()
        self.assertFalse(d.workspace.plans)
        d.undo.click()
        self.assertIn("Desk", d.workspace.plans)

    def test_invalid_lateral_point_blocks_search_but_not_main_seat(self):
        d = self.dialog()
        d.dimensions["seat_x"].setValue(0.14)
        d.tabs.setCurrentIndex(3)
        self.assertFalse(d.search.run_button.isEnabled())
        d.tabs.setCurrentIndex(4)
        self.assertNotEqual(d.map_table.item(0, 1).text(), "—")
        self.assertEqual(d.map_table.item(1, 1).text(), "—")

    def test_recovery_needs_explicit_choice_and_accepts_new_edits(self):
        self.present.return_value = True
        recovery = bassio.Workspace()
        recovery.change(bass.Layout(subs=(bass.Sub(),)))
        self.recover.return_value = recovery
        d = self.dialog()
        self.assertTrue(d.banner.isVisible())
        self.assertFalse(d.tabs.isEnabled())
        self.recover.assert_not_called()
        self.auto.assert_not_called()
        d.recover.click()
        self.assertTrue(d.tabs.isEnabled())
        self.assertEqual(len(d.plan.subs), 1)
        d.dimensions["length"].setValue(6.25)
        d.reject()
        self.auto.assert_called_once_with(d.workspace)
        self.assertEqual(d.workspace.current.room.length, 6.25)

    def test_start_fresh_preserves_recovery_until_edited(self):
        self.present.return_value = True
        d = self.dialog()
        d.fresh.click()
        self.assertTrue(d.tabs.isEnabled())
        draft = self.folder / "draft.json"
        bassio.save(draft, bassio.Workspace())
        with (
            patch.object(bassio, "_draft", return_value=draft),
            patch.object(QFileDialog, "getOpenFileName", return_value=(str(draft), "")),
        ):
            d.open_button.click()
        self.assertIn("Recover", d.status.text())
        d.reject()
        self.auto.assert_not_called()
        self.clear.assert_not_called()

    def test_open_legacy_save_and_refuse_damaged_input(self):
        d = self.dialog()
        old = self.folder / "legacy.json"
        new = self.folder / "new.json"
        plan = Plan(sub=True, delay=3.25)
        save_plan(old, plan)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(old), "")):
            d.open_button.click()
        self.assertEqual(d.plan, bass.from_plan(plan))
        d.workspace.pin("Baseline")
        d.changed()
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(new), "")):
            d.save.click()
        self.assertFalse(d.dirty)
        self.assertEqual(bassio.load(new).plans, d.workspace.plans)
        previous = d.workspace
        new.write_text("{}", encoding="utf-8")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(new), "")):
            d.open_button.click()
        self.assertIs(d.workspace, previous)
