"""Modeless operator workflow with synthetic controller results. No device traffic."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from adamcontroller.history import History
from adamcontroller.qualificationui import show_qualification
from adamcontroller.session import Result, Session
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_qualification import PAIR, PANELS


class Events(QObject):
    finished = Signal(object)
    changed = Signal(object, object)


class QualificationUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for method in (
            "socket.socket",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.Speaker",
        ):
            guard = self.enterContext(patch(method, side_effect=AssertionError(method)))
            self.addCleanup(guard.assert_not_called)
        self.owner = QWidget()
        self.addCleanup(dispose_window, self.owner)
        self.owner.session = Events(self.owner)
        self.owner.setStyleSheet(STYLE)
        self.owner.pair = PAIR
        self.owner.live = False
        self.owner.loopback = False
        self.owner.enabled = False

    def open(self):
        self.d = show_qualification(self.owner)
        self.d.resize(500, 460)
        self.app.processEvents()
        self.assertFalse(self.d.isModal())
        self.assertTrue(self.d.isVisible())
        self.assertLessEqual(self.d.width(), 500)
        self.assertLessEqual(self.d.height(), 460)
        self.assertEqual(self.d.scroll.horizontalScrollBar().maximum(), 0)

    def press(self, button):
        self.assertTrue(button.isEnabled())
        button.setFocus()
        QTest.keyClick(button, Qt.Key_Space)
        self.app.processEvents()

    def record(self, result="PASS", confirm=True):
        self.d.observed.setCurrentText("Observed as expected")
        self.d.outcome.setCurrentText(result)
        self.d.confirm.setChecked(confirm)
        self.press(self.d.record)

    def sample(self, action="poll", error="", panels=None):
        result = Result(action, self.owner.pair, error=error, live=self.owner.live)
        if panels:
            result.review = SimpleNamespace(readings=panels)
        self.owner.session.finished.emit(result)
        self.app.processEvents()

    def test_browse_only_and_new_duplicate_reuse_and_navigation(self):
        self.owner.pair = None
        self.open()
        self.assertFalse(self.d.record.isEnabled())
        self.assertFalse(self.d.export.isEnabled())
        self.owner.pair = PAIR
        self.press(self.d.new)
        self.assertIn("Hardware NOT RUN", self.d.mode.text())
        self.assertFalse(self.d.prev.isEnabled())
        for index in range(2, 27):
            self.press(self.d.next)
            self.assertEqual(self.d.code, f"H{index:02d}")
            self.assertEqual(self.d.scroll.horizontalScrollBar().maximum(), 0, self.d.code)
        self.assertFalse(self.d.next.isEnabled())
        self.press(self.d.prev)
        self.assertEqual(self.d.code, "H25")
        self.d.close_button.click()
        self.assertFalse(self.d.isVisible())
        self.assertIs(show_qualification(self.owner), self.d)
        self.assertTrue(self.d.isVisible())

    def test_choose_outstanding_by_monitor_and_record_separate_discovery(self):
        self.open()
        d = self.d
        d.discovery.setCurrentText("Not found")
        self.record()
        self.assertEqual(d.book.history("H01", "Left")[-1].discovery, "Not found")
        self.press(d.next)
        self.assertTrue(d.discovery.isHidden())
        d.side.setCurrentText("Right")
        self.record("INCONCLUSIVE")
        d.side.setCurrentText("Left")

        def choose():
            dialog = self.app.activeModalWidget()
            dialog.retests.click()
            dialog.select.click()

        QTimer.singleShot(0, choose)
        self.press(d.todo)
        self.assertEqual((d.code, d.side.currentText()), ("H02", "Right"))
        self.assertIn("INCONCLUSIVE", d.current.text())

    def test_led_timer_is_passive_repeatable_and_needs_fresh_restored_snapshot(self):
        self.owner.live = True
        self.open()
        d = self.d
        self.sample()
        for side in ("Left", "Right"):
            d.side.setCurrentText(side)
            self.record()
        d.step.setCurrentIndex(2)
        self.sample("pair_review", panels=PANELS)
        for side in ("Right", "Left"):
            d.side.setCurrentText(side)
            self.record()
        d.phase.setCurrentIndex(1)
        self.assertEqual(d.code, "H09")
        self.sample("pair_review", panels=PANELS)
        d.interval.setValue(12)
        with patch("adamcontroller.qualificationui.monotonic", return_value=40.0) as clock:
            self.press(d.ready)
            self.assertIn("5 s", d.cue.text())
            self.assertFalse(d.record.isEnabled())
            clock.return_value += 5
            d.tick()
            self.assertIn("12 s", d.cue.text())
            self.assertFalse(d.interval.isEnabled())
            clock.return_value += 12
            d.tick()
            self.assertIn("Time up", d.cue.text())
            self.assertFalse(d.cue_timer.isActive())
            self.assertIsNone(d._panels)
        self.assertEqual(d.book.count, 4)
        self.press(d.ready)
        self.press(d.ready)
        self.assertFalse(d.cue_timer.isActive())
        self.sample("pair_review", panels=(dict(PANELS[0], brightness=32), PANELS[1]))
        self.assertIn("Front brightness", d.comparison.text())
        self.assertIn("Right · Match", d.comparison.text())
        self.record()
        self.assertIn("differ", d.message.text())
        self.sample("pair_review", panels=PANELS)
        self.record()
        self.assertIn("intermediate", d.message.text())
        d.readback.setCurrentText("Matched")
        self.record()
        self.assertEqual(d.book.status("H09", "Left"), "PASS")
        self.press(d.ready)
        self.press(d.next)
        self.assertFalse(d.cue_timer.isActive())
        self.press(d.ready)
        self.sample(error="timeout")
        self.assertFalse(d.cue_timer.isActive())
        self.press(d.ready)
        d.hide()
        self.assertFalse(d.cue_timer.isActive())

    def test_simulated_lan_gates_stale_loss_replacement_and_reconnect(self):
        self.owner.live = True
        self.open()
        self.record()
        self.assertEqual(self.d.book.count, 0)
        self.sample()
        self.owner.enabled = True
        self.record()
        self.assertIn("Lock", self.d.message.text())
        self.owner.enabled = False
        self.record(confirm=False)
        self.assertEqual(self.d.book.count, 0)
        self.d._expires = 0
        self.record()
        self.assertEqual(self.d.book.count, 0)
        self.sample()
        self.owner.session.changed.emit((), ("mute",))
        self.record()
        self.assertEqual(self.d.book.count, 0)
        self.sample()
        self.sample(error="timeout")
        self.record()
        self.assertEqual(self.d.book.count, 0)
        self.owner.pair = PAIR[::-1]
        self.sample()
        self.record()
        self.assertEqual(self.d.book.count, 0)
        self.owner.pair = PAIR
        self.sample("connect")
        self.record()
        self.assertEqual(self.d.book.count, 1)
        self.owner.pair = None
        self.sample("disconnect")
        self.record("INCONCLUSIVE")
        self.assertEqual(self.d.book.count, 2)
        self.assertIsNone(self.d.book.history("H01", "Left")[-1].reading)

    def test_lab_preserves_operator_attempts_and_both_sides(self):
        self.owner.live = self.owner.loopback = True
        self.open()
        self.assertIn("Hardware NOT RUN", self.d.mode.text())
        self.sample()
        self.record()
        self.d.side.setCurrentText("Right")
        self.record()
        self.d.step.setCurrentIndex(2)
        self.assertEqual(self.d.code, "H03")
        self.record()
        self.assertIn("Snapshot", self.d.message.text())
        self.sample("pair_review", panels=PANELS)
        self.record()
        self.d.side.setCurrentText("Left")
        self.record()
        self.assertEqual(self.d.book.passed, 4)
        self.d.phase.setCurrentIndex(2)
        self.d.step.setCurrentIndex(self.d.step.findData("H26"))
        self.record()
        self.assertIn("Snapshot", self.d.message.text())
        self.sample("pair_review", panels=(dict(PANELS[0], brightness=32), PANELS[1]))
        self.record()
        self.assertIn("differ", self.d.message.text())
        self.record("FAIL")
        self.sample("pair_review", panels=PANELS)
        self.record()
        self.assertEqual(self.d.book.passed, 5)
        self.press(self.d.log_toggle)
        self.assertIn("FAIL", self.d.log.toPlainText())
        self.assertIn("PASS", self.d.log.toPlainText())
        self.d.side.setCurrentText("Right")
        self.assertEqual(self.d.book.status("H26", "Right"), "NOT RUN")
        self.record()
        self.assertEqual(self.d.book.passed, 6)

    def test_demo_session_snapshot_is_copied_and_expires_after_changes(self):
        session = Session(history=History(self.root / "history.db"))
        self.addCleanup(session.close)
        self.owner.session = session
        self.owner.pair = session.execute("demo", "A7V").channels
        self.open()
        for side in ("Left", "Right"):
            self.d.side.setCurrentText(side)
            self.record()
        self.d.step.setCurrentIndex(2)
        session.finished.emit(session.execute("pair_review"))
        self.record()
        self.assertEqual(self.d.book.status("H03", "Right"), "PASS")
        self.d.side.setCurrentIndex(0)
        session.finished.emit(session.execute("identify", 0))
        self.record()
        self.assertIn("Snapshot", self.d.message.text())
        session.finished.emit(session.execute("pair_review"))
        self.record()
        self.assertEqual(self.d.bar.value(), 2)
        self.assertIn("Front brightness 128", self.d.reading.text())

    def test_resume_export_overwrite_and_cancel(self):
        self.open()
        self.d.note.setText("private observations")
        self.record()
        self.press(self.d.new)
        self.assertEqual(self.d.book.count, 1)
        self.assertTrue(self.d.dirty)
        self.press(self.d.log_toggle)
        self.assertIn("private observations", self.d.log.toPlainText())
        private = self.root / "session.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(private), "")):
            self.press(self.d.save)
            self.assertFalse(self.d.dirty)
            self.press(self.d.export)
            self.assertIn("protected", self.d.message.text())
        self.press(self.d.new)
        self.assertEqual(self.d.book.count, 0)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(private), "")):
            self.press(self.d.resume)
        self.assertEqual(self.d.book.count, 1)
        for kind in ("CSV", "HTML", "JSON"):
            report = self.root / f"log.{kind}"
            self.d.format.setCurrentText(kind)
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(report), "")):
                self.press(self.d.export)
            self.assertNotIn("private observations", report.read_text(encoding="utf8"))
            self.assertFalse(self.d.dirty)
        old = self.d.book
        for path in ("", str(report)):
            with patch.object(QFileDialog, "getOpenFileName", return_value=(path, "")):
                self.press(self.d.resume)
            self.assertIs(self.d.book, old)
