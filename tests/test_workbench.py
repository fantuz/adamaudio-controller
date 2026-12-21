"""Exercise the offline workbench as one desktop workflow."""

import json
import math
import os
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller import presets, recovery, rehearsal
from adamcontroller.miclab import Profile, reference_pair
from adamcontroller.response import rew_text
from adamcontroller.stereoreview import Pair, assessment, file_pair, room_example
from adamcontroller.workbench import Workbench
from tests.qt_helpers import dispose_window


class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "PySide6.QtWidgets.QApplication.beep",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.w = Workbench()
        self.w.resize(960, 600)
        self.w.show()
        self.addCleanup(dispose_window, self.w)
        self.addCleanup(setattr, self.w.mic, "dirty", False)
        self.s = self.w.stereo
        self.w.tabs.setCurrentIndex(1)
        self.wait(lambda: self.w.isVisible())

    def wait(self, condition):
        end = time.monotonic() + 8
        while not condition() and time.monotonic() < end:
            QTest.qWait(10)
            time.sleep(0.005)
        self.assertTrue(condition(), "Missed 8s deadline")

    def files(self, delta=0):
        a, b = reference_pair()
        paths = self.root / "PRIVATE-L.txt", self.root / "PRIVATE-R.txt"
        for path, c in zip(paths, (replace(a, db=a.db + delta), b)):
            path.write_text(rew_text(replace(c, name="PRIVATE")), encoding="utf8")
        return paths

    def load(self, paths, answer=QMessageBox.Yes):
        with (
            patch.object(QFileDialog, "getOpenFileName", side_effect=[(str(p), "") for p in paths]),
            patch.object(QMessageBox, "question", return_value=answer),
        ):
            self.s.load_pair.click()
            self.wait(lambda: self.s.job is None)
            self.assertTrue(self.s.isEnabled())

    def test_tabs_and_exercises(self):
        self.assertEqual(self.w.tabs.count(), 4)
        self.w.tabs.setCurrentIndex(0)
        self.w.mic.noise.setCurrentIndex(4)
        self.w.mic.review.click()
        self.assertEqual(self.w.tabs.currentIndex(), 0)
        self.w.mic.reset()
        self.w.mic.review.click()
        self.assertEqual(self.w.tabs.currentIndex(), 1)
        self.assertTrue(self.s.pair.left.corrected)
        self.assertEqual(self.s.trim.text(), "Reduce Left by 1.5 dB")
        self.assertNotIn("-0.00", self.s.stats.text())
        self.s.band.setCurrentIndex(1)
        self.s.room.click()
        self.assertEqual(self.s.report, assessment(room_example(), (200, 2000)))
        self.assertTrue(self.s.report["current"]["arrivals"]["left"])
        self.w.tabs.setCurrentIndex(2)
        self.assertEqual(len(self.w.sub.result.choices), 16)
        self.w.tabs.setCurrentIndex(3)
        self.rehearse_a8h()

    def test_slow_journal_failed_wait_drains_and_restores(self):
        self.w.tabs.setCurrentIndex(3)
        with self.assertRaisesRegex(
            AssertionError, "Missed 20 ms deadline.*draining.*delivered.*restored"
        ):
            self.rehearse_a8h(stall="journal")

    def test_slow_backup_failed_wait_drains_and_restores(self):
        self.w.tabs.setCurrentIndex(3)
        with self.assertRaisesRegex(
            AssertionError, "Missed 20 ms deadline.*draining.*delivered.*restored"
        ):
            self.rehearse_a8h(stall="backup")

    def test_slow_history_failed_wait_drains_and_restores(self):
        self.w.tabs.setCurrentIndex(3)
        with self.assertRaisesRegex(
            AssertionError,
            "Missed 20 ms deadline.*history transaction.*draining.*delivered.*restored",
        ):
            self.rehearse_a8h(stall="history transaction")

    def rehearse_a8h(self, *, stall=None):
        """Trace the real worker. Never let a missed deadline race fixture teardown."""
        r = self.w.rehearsal
        r.model.setCurrentText("A8H")
        entered, release = threading.Event(), threading.Event()
        started = time.perf_counter()
        trace, locks = [], []
        work = rehearsal.rehearse
        writer_lock, save = recovery.writer_lock, recovery.save_journal
        database = rehearsal.History._database

        def mark(stage):
            trace.append((stage, round(1000 * (time.perf_counter() - started))))

        def gate(stage):
            if stall == stage and not entered.is_set():
                entered.set()
                if not release.wait(8):
                    raise TimeoutError("Rehearsal test gate was not released")

        def timed(fn, stage):
            def call(*args, **kwargs):
                mark(stage)
                cpu = time.thread_time()
                try:
                    gate(stage)
                    return fn(*args, **kwargs)
                finally:
                    ms = round(1000 * (time.thread_time() - cpu))
                    mark(f"{stage} returned (CPU {ms} ms)")

            return call

        loop = QEventLoop()
        timer = QTimer(loop)
        timer.setSingleShot(True)
        timer.setTimerType(Qt.PreciseTimer)
        timer.timeout.connect(loop.quit)

        class TracedRun(rehearsal._Run):
            def __init__(self, *args):
                super().__init__(*args)
                self.signals.done.connect(lambda _: mark("signal"), Qt.DirectConnection)

            def run(self):
                # The real GUI slot is connected before submission. Queue our exit
                # after it, but before even a very fast rehearsal can emit done.
                self.signals.done.connect(loop.quit, Qt.QueuedConnection)
                super().run()

        def wait_for_delivery(ms, *, requested=None):
            # Let Qt dispatch events without repeatedly blocking the Python worker in qWait.
            deadline = (time.perf_counter() if requested is None else requested) + ms / 1000
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                return False
            timer.start(math.ceil(remaining * 1000))
            try:
                loop.exec()
                return timer.isActive() and r.job is None and time.perf_counter() <= deadline
            finally:
                timer.stop()

        def worker(*args):
            mark("worker started")
            try:
                return work(*args)
            finally:
                mark("worker returned")

        @contextmanager
        def traced_database(history, **options):
            # Measure the real open/schema, statement and commit/close phases
            # separately. Never record SQL, values, paths or monitor identifiers.
            mark("history open")
            with database(history, **options) as db:
                mark("history transaction")
                gate("history transaction")
                yield db
                mark("history commit")
            mark("history closed")

        @contextmanager
        def journal(path):
            lock = Path(str(path) + ".lock")
            locks.append(lock)
            with writer_lock(path):
                mark("locked")
                yield
            mark("still locked" if lock.exists() else "unlocked")

        def slow_save(path, entry):
            mark(f"saving {entry.phase}")
            gate("journal")
            save(path, entry)
            mark(f"saved {entry.phase}")

        with (
            patch.object(rehearsal, "_Run", TracedRun),
            patch.object(rehearsal, "rehearse", worker),
            patch.object(rehearsal.History, "_database", traced_database),
            patch.object(recovery, "writer_lock", journal),
            patch.object(recovery, "save_journal", slow_save),
            ExitStack() as probes,
        ):
            # Preserve the real work. A long wall interval with little thread CPU
            # is compatible with either blocking I/O or a descheduled worker.
            for owner, name, label in (
                (presets, "_read", "read"),
                (presets, "_capture", "capture"),
                (rehearsal.Session, "_record_pair", "pair history"),
                (rehearsal.Session, "_record", "history"),
                (presets, "save_preset", "backup"),
                (presets, "load_preset", "verify"),
            ):
                probes.enter_context(patch.object(owner, name, timed(getattr(owner, name), label)))
            try:
                requested = time.perf_counter()
                mark("requested")
                r.run_button.click()
                limit = 20 if stall else 8000
                if stall:
                    self.assertTrue(entered.wait(8), trace)
                    self.assertTrue(locks[0].exists())
                on_time = wait_for_delivery(limit, requested=requested)
                if not on_time:
                    mark("deadline")
            finally:
                release.set()
                if r.job is not None:
                    mark("draining")
                    self.assertTrue(
                        wait_for_delivery(8000), f"Worker did not drain. Elapsed ms {trace}"
                    )
                mark("delivered")

        stages = [stage for stage, _ in trace]
        first = stages[stages.index("locked") : stages.index("verify") + 1]
        history = [
            "pair history",
            "history open",
            "history transaction",
            "history commit",
            "history closed",
        ]
        self.assertEqual(
            [s for s in first if "returned" not in s and s not in ("deadline", "draining")],
            ["locked", "read", "capture", *history, "backup", "verify"],
            trace,
        )
        # One pair baseline and two individual panel records per pass.
        # Keep the backup, verification and interruption journal outside SQL.
        self.assertEqual(stages.count("pair history"), 2, trace)
        self.assertEqual(stages.count("history"), 4, trace)
        self.assertEqual(stages.count("history closed"), 6, trace)
        if stall == "history transaction":
            self.assertLess(stages.index(stall), stages.index("deadline"), trace)
            self.assertLess(stages.index("deadline"), stages.index("history commit"), trace)
        if stall == "backup":
            self.assertLess(stages.index("backup"), stages.index("deadline"), trace)
            self.assertLess(stages.index("deadline"), stages.index("verify"), trace)
        self.assertEqual(stages.count("unlocked"), 2, trace)
        self.assertEqual(stages.count("signal"), 1, trace)
        self.assertFalse(any(lock.parent.parent.exists() for lock in locks), trace)
        self.assertIsNotNone(r.result, trace)
        self.assertTrue(r.result.outcome.startswith("Restored"), trace)
        self.assertEqual(r.result.checks[-1].actual.sides, r.result.before.sides, trace)
        self.assertFalse(r.progress.timer.isActive())
        self.assertIn("Delivery", r.progress.text())
        mark("restored")
        if os.environ.get("ADAM_TEST_DIAGNOSTICS"):
            print("A8H rehearsal elapsed ms", trace)
            print(r.progress.text())
        # A late success is still a failure. Include recovery and both lock releases.
        self.assertTrue(on_time, f"Missed {limit} ms deadline. Elapsed ms {trace}")

    def test_file_comparison_and_report(self):
        paths = self.files()
        self.load(paths)
        before = file_pair(*paths)
        self.s.pin.click()
        self.load(self.files(-1))
        self.assertEqual(self.s.report, assessment(file_pair(*paths), before=before))
        self.assertIn("+1.00 dB", self.s.comparison.text())
        for button, ext in [(self.s.json, "json"), (self.s.html, "html")]:
            path = self.root / ("report." + ext)
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                button.click()
                text = path.read_text(encoding="utf8")
                self.assertNotIn("PRIVATE", text)
                if ext == "json":
                    self.assertEqual(json.loads(text), self.s.report)
                else:
                    self.assertIn("+1.00 dB", text)
                path.write_text("keep")
                button.click()
                self.assertEqual(path.read_text(), "keep")
        self.s.clear.click()
        self.assertIsNone(self.s.report["before"])

    def test_cancel_and_failure_keep_last_report(self):
        paths = self.files()
        keep = self.s.report
        self.load(paths, QMessageBox.No)
        self.load((paths[0], ""))
        self.load((paths[0], paths[0]))
        self.assertIn("independent", self.s.notice.text())
        self.assertIs(keep, self.s.report)
        self.s.pin.click()
        self.w.mic.review.click()
        self.assertIn("correction status", self.s.notice.text())
        self.assertFalse(self.s.pair.left.corrected)

    def test_correction_before_followup(self):
        paths = self.files()
        self.load(paths)
        self.s.mic.click()
        self.assertIn("imported", self.s.notice.text())
        p = Profile("Desk", "0°", "Correction", [20, 20000], [1, 1])
        self.w.mic._set_profiles([p], p.alias, False)
        keep = self.s.pair.left.db[0]
        self.s.mic.click()
        self.assertFalse(self.s.mic.isEnabled())
        self.assertAlmostEqual(self.s.pair.left.db[0], keep + 1)
        self.s.pin.click()
        self.w.mic.profile.setCurrentIndex(0)
        self.load(paths)
        self.assertTrue(self.s.report["current"]["corrected"])
        self.assertAlmostEqual(self.s.pair.left.db[0], keep + 1)
        self.assertEqual(self.s.report["comparison"]["absolute_gap_reduction_db"], 0)

    def test_unavailable_band_does_not_change_report(self):
        curves = []
        for c in reference_pair():
            ix = (c.hz >= 400) & (c.hz <= 2200)
            curves.append(replace(c, hz=c.hz[ix], db=c.db[ix], phase=None))
        self.assertTrue(self.s.show_pair(Pair(*curves)))
        keep = self.s.report
        self.s.band.setCurrentIndex(2)
        self.assertIs(keep, self.s.report)
        self.assertEqual(self.s.band.currentIndex(), 0)

    def test_confirm_unsaved_profiles(self):
        p = Profile("Desk", "0°", "Correction", [20, 20000], [1, 1])
        self.w.mic._set_profiles([p], p.alias)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
            self.w.reject()
            self.assertTrue(self.w.isVisible())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Discard):
            self.w.accept()
            self.assertFalse(self.w.isVisible())

    def test_tools_entry_never_receives_speaker_handles(self):
        from adamcontroller.window import Controller

        main = Controller(smoke=True)
        self.addCleanup(main.close)
        self.wait(lambda: main.pair and not main.busy)
        opened = []
        with patch.object(Workbench, "exec", lambda dialog: opened.append(dialog)):
            main.workbench_action.trigger()
            self.wait(lambda: bool(opened))
            self.assertEqual(len(opened), 1)
            self.assertIsInstance(opened[0], Workbench)
        self.assertFalse(main.layout_open or main.live)
