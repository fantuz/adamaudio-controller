"""Silent survey checks against isolated Demo and synthetic monitor replies."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from adamcontroller import survey, surveyio, surveyreadiness
from adamcontroller.history import History
from adamcontroller.session import Session
from adamcontroller.surveyui import SurveyDialog
from adamcontroller.window import Controller
from tests.qt_helpers import dispose_window
from tests.test_pairreview import Monitor


class ReadinessChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(self.tmp) / "before.json"
        for target in (
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
            "adamcontroller.phone.PhoneServer.start",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)

    def wait(self, pending):
        deadline = time.monotonic() + 12
        while pending() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertFalse(pending())
        self.app.processEvents()

    def open_dialog(self, owner):
        self.addCleanup(dispose_window, owner)
        dialog = SurveyDialog(owner)
        self.addCleanup(dispose_window, dialog)
        dialog.resize(575, 510)
        dialog.tabs.setCurrentIndex(3)
        dialog.show()
        self.app.processEvents()
        return dialog

    def test_offline_and_explicit_generated_faults_keep_survey_empty(self):
        offline = self.open_dialog(QWidget())
        self.assertFalse(offline.readiness.first.isEnabled())
        self.assertFalse(hasattr(offline.readiness, "try_faults"))
        self.assertIn("No takes", offline.readiness.measurements.text())
        self.assertIn("Phone off", offline.readiness.link.text())
        demo = QWidget()
        demo.demo_enabled = True
        dialog = self.open_dialog(demo)
        panel = dialog.readiness
        panel.try_faults.click()
        self.wait(lambda: dialog.job)
        for signal in (
            "Reference clean",
            "Clock drift",
            "dB SNR",
            "Clipping",
            "Interruption rejected",
        ):
            self.assertIn(signal, panel.synthetic.text())
        self.assertEqual(dialog.rows, [])
        self.assertFalse(dialog.player.active)
        self.assertFalse(dialog.dirty)
        self.assertIsNone(dialog.phone.server)

    def test_target_specific_missing_duplicate_and_incompatible_takes(self):
        task = surveyio.target()
        row = surveyio.example(task)
        summary = survey.summary([row])
        self.assertIn("Missing After", surveyreadiness.measurement_hint(summary, task))
        self.assertIn(
            "No takes", surveyreadiness.measurement_hint(summary, task | {"side": "Right"})
        )
        duplicate = survey.summary([row, row | {"stage": "After"}])
        self.assertIn("Withheld", surveyreadiness.measurement_hint(duplicate, task))
        other = survey.summary([row, row | {"stage": "After", "rate": 44100}])
        self.assertIn("separately", surveyreadiness.measurement_hint(other, task))

    def test_latest_receipt_only_and_stale_display(self):
        steps = {"/pair": 1, "/task": 2}
        service = SimpleNamespace(connection_steps=lambda: steps)
        self.assertIn("unconfirmed", surveyreadiness.phone_hint(service))
        steps["/display"] = 2.123
        with patch.object(surveyreadiness, "monotonic", return_value=10):
            self.assertIn("123 ms", surveyreadiness.phone_hint(service))
        steps["/display"] = 4.002
        with patch.object(surveyreadiness, "monotonic", return_value=64.001):
            self.assertNotIn("Refresh", surveyreadiness.phone_hint(service))
        with patch.object(surveyreadiness, "monotonic", return_value=64.002):
            self.assertIn("Refresh", surveyreadiness.phone_hint(service))

    def test_session_only_per_monitor_differences_and_invalid_baseline(self):
        session = Session(history=History(Path(self.tmp) / "history.sqlite3"))
        self.addCleanup(session.close)
        session.execute("demo")
        review = session.execute("pair_review").review
        binding = review.store.binding
        doc = binding.snapshot(review.readings, review.created, ["", ""])
        after = binding.snapshot(review.readings, review.created, ["", ""])
        after["readings"][1].update(
            level=-6,
            delay=1,
            input="RCA",
            voicing="Pure",
            presence=1,
            bass=-1,
            desk=-1,
            treble=-1,
            application=None,
        )
        rows, note = surveyreadiness.compare(binding, doc, after)
        changed = [row for row in rows if row[0] == "Changed"]
        self.assertEqual({r[1] for r in changed}, {"Right"})
        self.assertEqual(
            {r[2] for r in changed},
            {"Ext trim", "Delay", "Input", "Voicing", "Presence", "Bass", "Desk", "Treble"},
        )
        self.assertIn("changed", note)
        self.assertIn("Unknown", {r[0] for r in rows})
        self.assertNotIn("identities", repr(rows))
        for malformed in (
            dict(doc, scope="Live"),
            dict(doc, identities=list(reversed(doc["identities"]))),
            dict(doc, created="2099-01-01T00:00:00+00:00"),
            dict(doc, readings=[doc["readings"][0]]),
        ):
            with self.assertRaises(ValueError):
                surveyreadiness.compare(binding, malformed, after)

    def test_locked_fixture_changes_one_side_and_rejects_identity_swap(self):
        owner = QWidget()
        owner.demo_enabled = owner.enabled = False
        owner.live = True
        owner.busy = ""
        owner.pending = owner.pair_review = None
        owner.sides = ("Left", "Right")
        left = Monitor("fixture-left")
        right = Monitor("fixture-right")
        session = Session(history=History(Path(self.tmp) / "history.sqlite3"))
        self.addCleanup(session.close)
        with (
            patch("socket.socket", side_effect=AssertionError),
            patch("adamcontroller.session.Speaker", side_effect=[left, right]),
        ):
            result = session.execute("connect", ["192.0.2.1", "192.0.2.2"])
        self.assertFalse(result.error)
        owner.pair = result.channels
        actions = []

        def dispatch(action):
            actions.append(action)
            owner.pair_review.results(session.execute(action))
            return True

        owner.dispatch = dispatch
        dialog = self.open_dialog(owner)
        view = dialog.readiness
        owner.enabled = True
        view.first.click()
        self.assertIn("lock editing", view.status.text())
        self.assertFalse(actions)
        owner.enabled = False
        view.first.click()
        right.values["delay"] = 2
        # A fractional start crossing 64 s makes (start + 60) - start round down.
        start = 4.002
        clock = "adamcontroller.surveyreadinessui.monotonic"
        with patch(clock, return_value=start):
            view.second.click()
        self.assertTrue(dialog.condition_warning.isVisible())
        self.assertEqual(
            [view.grid.item(0, i).text() for i in range(5)],
            ["Changed", "Right", "Delay", "0.0 ms", "0.2 ms"],
        )
        with patch(clock, return_value=start + 59.999):
            view.refresh_link()
            self.assertFalse(view.age.isVisible())
        with patch(clock, return_value=start + 60):
            view.refresh_link()
            self.assertTrue(view.age.isVisible())
        with patch(clock, side_effect=[start, start + 60]):
            view.second.click()
        self.assertIsNone(view.after)
        self.assertIn("Late reading discarded", view.status.text())
        self.assertIsNone(owner.pair_review)
        with patch.object(right, "identity", return_value=("A7V", "other")):
            view.second.click()
        self.assertIsNone(view.after)
        self.assertIn("Incomplete", view.status.text())
        self.assertIsNone(owner.pair_review)
        self.assertFalse(left.writes or right.writes)
        self.assertEqual(actions, ["pair_review"] * 4)

    def test_demo_worker_does_not_write_and_rejects_damaged_snapshots(self):
        owner = Controller(
            smoke=True, settings=QSettings(self.tmp + "/ui.ini", QSettings.IniFormat)
        )
        owner.timer.stop()
        self.wait(lambda: owner.busy)
        actions = []
        owner.request.connect(lambda action, *_: actions.append(action))
        dialog = self.open_dialog(owner)
        view = dialog.readiness
        view.first.click()
        self.assertIs(view, owner.pair_review)
        dialog.reject()
        self.assertTrue(dialog.isVisible())
        self.wait(lambda: owner.busy)
        self.assertIn("Demo", view.origin.text())
        self.assertIsNone(owner.pair_review)
        self.assertIsNotNone(view.before)
        self.assertFalse(view.first.isEnabled())
        view.binding.export(self.path, view.before)
        view.second.click()
        self.wait(lambda: owner.busy)
        self.assertIsNotNone(view.after)
        self.assertEqual(view.grid.rowCount(), 26)
        self.assertFalse(dialog.condition_warning.isVisible())
        view.reset()
        view.second.click()
        self.wait(lambda: owner.busy)
        self.assertTrue(view.load.isEnabled())
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")):
            view.load.click()
            self.assertIsNotNone(view.before)
            view.reset()
            view.second.click()
            self.wait(lambda: owner.busy)
            self.path.write_bytes(b"invalid")
            view.load.click()
            self.assertIsNone(view.before)
            self.assertIn("Cannot compare", view.status.text())
        self.assertEqual(actions, ["pair_review"] * 4)
        self.assertFalse(owner.live)
        self.assertFalse(dialog.dirty)
        self.assertFalse(dialog.player.active)
