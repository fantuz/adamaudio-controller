"""v1.0.0 D1 and D2. Exercise the Demo UI, its worker and temporary history together."""

import json
import os
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QPoint, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller.backplate import EQ_KEYS, SPECS, demo_defaults
from adamcontroller.backup import load_backup
from adamcontroller.dialogs import Setup
from adamcontroller.history import history_serial
from adamcontroller.historyui import HistoryDialog
from adamcontroller.panelui import PanelEditor
from adamcontroller.session import VirtualSpeaker
from adamcontroller.window import Controller
from tests.qt_helpers import dispose_window


class DemoSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        settings = QSettings(str(self.root / "settings.ini"), QSettings.IniFormat)
        self.enterContext(
            patch("adamcontroller.history._default_path", return_value=self.root / "unused.sqlite")
        )
        for target in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
            "PySide6.QtWidgets.QApplication.beep",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        self.w = Controller(smoke=True, settings=settings)
        self.addCleanup(dispose_window, self.w)
        self.w.timer.stop()
        self.w.show()
        self.wait()
        self.assertFalse(self.w.live)
        self.assertEqual(self.w.badge.text(), "DEMO")
        self.assertEqual([c.serial for c in self.w.pair], ["DEMO-L", "DEMO-R"])
        self.assertTrue(all(isinstance(c, VirtualSpeaker) for c in self.w.session.clients))
        self.writes = []
        self.w.request.connect(self.record)

    def record(self, action, value, ceiling, options):
        if action in self.w.session.writes:
            self.writes.append((action, value))

    def wait(self):
        deadline = time.monotonic() + 5
        while self.w.busy and time.monotonic() < deadline:
            QTest.qWait(5)
        self.assertFalse(self.w.busy, self.w.note.text())
        self.assertIsNone(self.w.pending)
        self.app.processEvents()

    def click(self, button):
        self.assertTrue(button.isEnabled(), button.text())
        QTest.mouseClick(button, Qt.LeftButton)
        self.wait()

    def dialog(self, button, kind, exercise):
        """Show the real widgets without blocking on nested offscreen Qt event loops."""
        outcomes = []

        def interact(window):
            window.show()
            try:
                if isinstance(window, PanelEditor):
                    window.timer.stop()  # Issue explicit polls after each write.
                self.wait()
                exercise(window)
                self.assertFalse(window.isVisible())
                outcomes.append(None)
            except Exception as exc:
                # PySide routes uncaught slot exceptions to sys.excepthook.
                outcomes.append(exc)
                window.done(0)

        with patch.object(kind, "exec", interact):
            self.click(button)
        self.assertEqual(len(outcomes), 1)
        if outcomes[0]:
            raise outcomes[0]

    def levels(self, left, right):
        # The controller stores integer half-dB steps.
        self.assertEqual(tuple(c.level / 2 for c in self.w.pair), (left, right))
        self.assertEqual(self.w.fader.value() / 2, max(left, right))

    def brightness(self, value, *, delay_backup=False):
        """Run one real Demo edit. Keep the worker free to finish its four commits."""
        session = self.w.session
        execute, save = session.execute, session.history.record
        started = time.perf_counter()
        trace = []
        entered, release = Event(), Event()
        if not delay_backup:
            release.set()

        def mark(phase):
            trace.append((phase, round(1000 * (time.perf_counter() - started), 1)))

        def worker(*args):
            mark("worker received")
            result = execute(*args)
            mark("worker finished")
            return result

        def record(key, mode, settings, reason):
            mark(reason)
            entered.set()
            if not release.wait(5):
                raise AssertionError("Test backup gate was not released")
            entry = save(key, mode, settings, reason)
            mark("committed")
            return entry

        loop = QEventLoop()
        timer = QTimer(loop)
        timer.setSingleShot(True)
        timer.setTimerType(Qt.PreciseTimer)
        timer.timeout.connect(loop.quit)

        def drain():
            # A missed deadline still fails. Do not let the next model start
            # while this worker is finishing the previous model's write.
            if self.w.busy:
                timer.start(5000)
                loop.exec()
                timer.stop()
                mark("drained" if not self.w.busy else "still busy")

        def wait_for_result(ms):
            timer.start(ms)
            loop.exec()
            delivered = timer.isActive()
            timer.stop()
            mark("GUI received" if delivered else "deadline")
            if not delivered and not delay_backup:
                drain()
            self.assertTrue(delivered, f"Missed {ms} ms deadline. Elapsed ms {trace}")
            self.assertFalse(self.w.busy, trace)
            self.assertIsNone(self.w.pending, trace)

        with (
            patch.object(session, "execute", worker),
            patch.object(session.history, "record", record),
        ):
            # Connect before dispatch. The controller's queued result handler runs
            # first, even when the worker completes before the loop starts.
            session.finished.connect(loop.quit, Qt.QueuedConnection)
            try:
                mark("dispatch")
                self.assertTrue(self.w.dispatch("set_brightness", value))
                if delay_backup:
                    try:
                        self.assertTrue(entered.wait(5), trace)
                        with self.assertRaisesRegex(AssertionError, "Missed 20 ms"):
                            wait_for_result(20)
                        self.assertEqual(self.w.busy, "set_brightness")
                        self.assertNotIn("committed", dict(trace))
                    finally:
                        release.set()
                wait_for_result(5000)
            finally:
                session.finished.disconnect(loop.quit)

        self.assertEqual(sum(phase == "committed" for phase, _ in trace), 4, trace)
        self.assertEqual(len(session.clients), 2, trace)
        expected = [32, 128] if value == 32 else [128, 32, 32, 128]
        for channel, device in zip(self.w.pair, session.clients, strict=True):
            self.assertEqual(device.panel["brightness"], value, trace)
            entries = session.history.list(history_serial(channel.model, channel.serial))
            self.assertEqual([entry.values["brightness"] for entry in entries], expected, trace)
        print(f"Demo {self.w.pair[0].model} brightness {value}, elapsed ms", trace)

    def test_brightness_timeout_drains_once_and_restores_both_channels(self):
        database = self.w.session.history.path
        focus = self.w.focusWidget()
        self.brightness(32, delay_backup=True)
        self.brightness(128)
        self.assertIs(self.w.focusWidget(), focus)
        self.assertEqual(self.writes, [("set_brightness", 32), ("set_brightness", 128)])
        self.w.shutdown()
        self.assertFalse(self.w.worker_thread.isRunning())
        self.assertFalse(database.parent.exists())

    def test_each_demo_model_controls_and_verifies_history_without_lan(self):
        models = ["A4V", "A44H", "A7V", "A77H", "A8H"]
        for model in models:
            with self.subTest(model=model):

                def select(d):
                    picker = d.demo_model
                    self.assertGreaterEqual(
                        d.intro.height(), d.intro.heightForWidth(d.intro.width())
                    )
                    self.assertEqual([picker.itemText(i) for i in range(picker.count())], models)
                    picker.setCurrentText(model)
                    self.click(d.demo_button)

                self.dialog(self.w.open_setup, Setup, select)
                self.assertEqual([ch.model for ch in self.w.pair], [model] * 2)
                self.assertIn(model, self.w.model_heading.text())
                self.assertFalse(self.w.live)
                self.click(self.w.down)
                self.levels(-9.5, -9)
                self.click(self.w.mute)
                self.assertTrue(all(ch.mute for ch in self.w.pair))
                self.click(self.w.mute)
                self.click(self.w.up)
                self.levels(-9, -8.5)
                self.brightness(32)
                self.brightness(128)

    def test_channel_window_adjusts_one_side_and_explains_solo(self):
        w = self.w
        initial = w.pair
        self.click(w.monitors[0].more)
        d = w.channel_window
        self.assertIs(d, self.app.activeModalWidget())
        self.assertEqual(d.level.text(), "−9.0 dB")
        self.assertIn("Right", d.solo.accessibleDescription())
        w.shortcut("up")
        self.assertEqual(self.writes, [])
        self.click(d.down)
        self.assertEqual(d.level.text(), "−9.5 dB")
        self.levels(-9.5, -8.5)
        self.click(d.up)
        self.levels(-9, -8.5)
        self.click(d.mute)
        self.assertFalse(d.solo.isEnabled())
        self.assertEqual(d.mute.text(), "Unmute channel")
        self.click(d.mute)
        self.click(d.solo)
        self.assertFalse(d.solo.isEnabled())
        self.assertIn("Muted", d.partner.text())
        self.assertEqual([c.mute for c in w.pair], [False, True])
        QTest.keyClick(d, Qt.Key_Escape)
        self.wait()
        self.assertIsNone(w.channel_window)
        self.assertIs(self.app.focusWidget(), w.monitors[0].more)
        self.click(w.monitors[1].more)
        self.assertEqual(w.channel_window.level.text(), "−8.5 dB")
        self.click(w.channel_window.mute)
        self.click(w.channel_window.done_button)
        self.assertEqual(w.pair, initial)
        self.assertEqual(
            self.writes,
            [
                ("trim_channel", (0, -1)),
                ("trim_channel", (0, 1)),
                ("channel_mute", (0, True)),
                ("channel_mute", (0, False)),
                ("solo", 0),
                ("channel_mute", (1, False)),
            ],
        )

    def test_channel_window_limits_and_stale_pair(self):
        w = self.w
        self.click(w.monitors[1].more)
        d = w.channel_window
        w.ceiling = w.pair[1].level
        w.paint_controls()
        self.assertFalse(d.up.isEnabled())
        self.assertTrue(d.down.isEnabled())
        w.dimmed = True
        w.paint_controls()
        self.assertFalse(d.down.isEnabled())
        self.assertIn("Dim", d.limit.text())
        w.dimmed = False
        a, b = w.pair
        w.pair = (replace(a, voicing="Pure"), b)
        w.paint_controls()
        self.assertFalse(d.down.isEnabled())
        self.assertIn("Ext", d.limit.text())
        w.pair = (a, replace(b, level=-40))
        w.paint_controls()
        self.assertFalse(d.down.isEnabled())
        self.assertTrue(d.up.isEnabled())
        w.pair = (b, a)
        d.up.click()
        self.assertIsNone(w.channel_window)
        self.assertEqual(self.writes, [])

    def test_channel_window_locks_and_single_monitor(self):
        w = self.w
        self.click(w.monitors[0].more)
        w.enabled = False
        w.paint_controls()
        self.assertIsNone(w.channel_window)
        w.open_channel(0)
        self.assertIsNone(w.channel_window)
        w.enabled = True
        w.pair = w.pair[:1]
        w.open_channel(0)
        self.assertIsNone(w.channel_window)
        self.assertEqual(self.writes, [])

    def test_d1_linked_steps_drag_limit_dim_and_mute(self):
        w = self.w
        self.levels(-9, -8.5)
        w.monitors[0].lower.trigger()
        self.wait()
        self.levels(-9.5, -8.5)
        self.click(w.down)
        self.levels(-10, -9)
        self.click(w.up)
        self.levels(-9.5, -8.5)

        fader = w.fader
        start = QPoint(round(fader.position(fader.value())), 18)
        end = QPoint(round(fader.position(fader.maximum())), 18)
        QTest.mousePress(fader, Qt.LeftButton, pos=start)
        QTest.mouseMove(fader, end)
        self.assertTrue(fader.isSliderDown())
        self.assertEqual(fader.value(), 0)
        self.assertEqual(tuple(c.level for c in w.pair), (-19, -17))
        self.assertEqual(self.writes, [("trim_channel", (0, -1)), ("step", -1), ("step", 1)])
        QTest.mouseRelease(fader, Qt.LeftButton, pos=end)
        self.wait()
        self.levels(-1, 0)
        self.assertFalse(w.up.isEnabled())
        w.up.click()
        self.assertEqual(self.writes[3:], [("set_level", 0)])

        self.click(w.dim)
        self.assertTrue(w.dimmed)
        self.levels(-13, -12)
        self.click(w.dim)
        self.assertFalse(w.dimmed)
        self.levels(-1, 0)
        for muted in (True, False):
            self.click(w.mute)
            self.assertEqual([c.mute for c in w.pair], [muted, muted])
            self.levels(-1, 0)
        self.assertEqual(
            self.writes[4:],
            [("set_dim", True), ("set_dim", False), ("set_mute", True), ("set_mute", False)],
        )

    def test_d1_voicing_interlocks(self):
        w = self.w
        for mode in ("Pure", "UNR", "Ext"):
            with self.subTest(mode=mode):
                self.writes.clear()
                self.click(w.groups["voicing"][mode])
                self.assertEqual([c.voicing for c in w.pair], [mode, mode])
                ext = mode == "Ext"
                for control in (w.fader, w.down, w.up, w.dim, w.monitors[1].lower):
                    self.assertEqual(control.isEnabled(), ext)

                def check_fields(panel):
                    self.assertEqual(panel.fields["delay"].isEnabled(), ext)
                    for key in EQ_KEYS:
                        self.assertEqual(panel.fields[key].isEnabled(), not ext)
                    self.click(panel.done_button)

                self.dialog(w.rear, PanelEditor, check_fields)
                self.assertEqual(self.writes, [("set_voicing", mode)])

    def backup(self, panel, name, expected):
        self.assertEqual(
            {key: value.text() for key, value in panel.values.items()},
            {key: SPECS[key].display(raw) for key, raw in expected.items()},
        )
        path = self.root / name
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            self.click(panel.save)
        saved = load_backup(path)
        self.assertEqual(saved, expected)
        self.assertEqual(saved.mode, "Ext")
        return path

    def restore_preview(self, panel, path):
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            self.click(panel.load)

    def test_d2_three_leds_cancel_damage_and_history_restore(self):
        original_pair = self.w.pair
        self.dialog(self.w.rear, PanelEditor, self.exercise_restore)
        self.assertEqual(self.w.pair, original_pair)
        self.assertEqual([action for action, _ in self.writes], ["panel_apply", "panel_restore"])
        self.assertEqual([args[0] for _, args in self.writes], [1, 1])

    def exercise_restore(self, panel):
        original = demo_defaults()
        changes = dict(brightness=32, rear_leds=0, alternate=1)
        temporary = original | changes
        self.assertEqual(panel.reported, original)
        self.click(panel.target)
        QTest.keyClick(panel.target.dialog.options, Qt.Key_End)
        self.assertEqual(panel.channel.serial, "DEMO-L")
        self.click(panel.target.dialog.confirm)
        self.assertEqual(panel.channel.serial, "DEMO-R")
        first = self.backup(panel, "original.json", original)
        panel.fields["brightness"].slider.setValue(32)
        self.click(panel.fields["rear_leds"].choices[0])
        self.click(panel.fields["alternate"].choices[1])
        self.assertEqual(panel.changes(), changes)
        self.assertEqual(panel.apply.text(), "Apply 3…")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes) as confirm:
            self.click(panel.apply)
            confirm.assert_called_once()
            prompt = confirm.call_args.args[2]
            self.assertIn("Right A7V", prompt)
            self.assertEqual(
                {k for k, spec in SPECS.items() if spec.label in prompt}, changes.keys()
            )
        self.assertIn("Applied settings verified", panel.notice.text())
        panel.poll()
        self.wait()
        self.assertEqual(panel.reported, temporary)
        self.backup(panel, "temporary.json", temporary)

        self.restore_preview(panel, first)
        self.assertEqual(panel.preview.text(), "RESTORE PREVIEW")
        self.assertEqual(panel.reported, temporary)
        self.assertEqual(panel.draft, original)
        self.assertEqual(panel.changes().keys(), changes.keys())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel) as confirm:
            self.click(panel.apply)
            confirm.assert_called_once()
        self.assertEqual(panel.reported, temporary)
        self.click(panel.revert)

        damaged = self.root / "damaged.json"
        payload = json.loads(first.read_bytes())
        payload["settings"]["brightness"] = 64  # Valid value, invalid original checksum.
        damaged.write_text(json.dumps(payload), encoding="utf-8")
        self.restore_preview(panel, damaged)
        self.assertIn("checksum mismatch", panel.notice.text())
        self.assertFalse(panel.apply.isEnabled())
        panel.poll()
        self.wait()
        self.assertEqual(panel.reported, temporary)
        self.assertEqual(panel.draft, temporary)
        self.assertEqual(self.writes, [("panel_apply", (1, original, changes))])

        def restore(dialog):
            self.assertEqual([e.reason for e in dialog.entries], ["Verified edit", "Before edit"])
            self.assertEqual(dialog.timeline.currentRow(), 1)
            self.assertEqual(dialog.entries[1].values, original)
            self.assertEqual(
                {k for k, arrow in dialog.arrows.items() if arrow.text()}, changes.keys()
            )
            self.click(dialog.restore)

        self.dialog(panel.history_button, HistoryDialog, restore)
        self.assertIn("Restored settings verified", panel.notice.text())
        panel.poll()
        self.wait()
        self.assertEqual(panel.reported, original)
        restored = self.backup(panel, "restored.json", original)
        self.assertEqual(restored.read_bytes(), first.read_bytes())
        history = self.w.session.history
        self.assertEqual(
            [(e.reason, e.values) for e in reversed(history.list("DEMO-R"))],
            [
                ("Before edit", original),
                ("Verified edit", temporary),
                ("Before restore", temporary),
                ("Verified restore", original),
            ],
        )
        self.click(panel.target)
        QTest.keyClick(panel.target.dialog.options, Qt.Key_Home)
        self.assertEqual(panel.channel.serial, "DEMO-R")
        self.click(panel.target.dialog.confirm)
        self.assertEqual(panel.channel.serial, "DEMO-L")
        self.assertEqual(panel.reported, original)
        self.assertEqual(history.list("DEMO-L"), [])
        self.click(panel.done_button)
