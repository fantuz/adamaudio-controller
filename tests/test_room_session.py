"""Session persistence, quality and recovery. No audio or network devices."""

import json
import os
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.acoustics import analyze, simulate
from adamcontroller.calibration import Calibration
from adamcontroller.roominsights import difference, html_report, repeatability, variation
from adamcontroller.roomreport import Take, json_report
from adamcontroller.roomsession import Session, pack_take, read_session, session_bytes


def take(side="Left", rate=48000):
    m = analyze(simulate(rate, side), rate, side)
    return Take("Seat", "Ext", -36, False, m, "2026-01-02T03:04:05+00:00")


class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a, cls.b = take(), take("Right")

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "saved.adamroom"

    def test_native_and_legacy_full_fidelity(self):
        for rate in (44100, 48000):
            a = take(rate=rate)
            b = take("Both", rate)
            self.path.write_bytes(session_bytes([pack_take(t) for t in (a, b, a)], True, 1))
            session = read_session(self.path)
            self.assertTrue(session.simulated)
            self.assertEqual(len(session.history), 3)
            self.assertEqual(len(session.latest), 2)
            self.assertEqual(session.selected, 1)
            self.assertEqual(session.history[0].captured_at, a.captured_at)
            self.assertIsNone(session.history[1].reading.delay_ms)
            for name in (
                "impulse",
                "impulse_ms",
                "response_db",
                "phase_deg",
                "waterfall_db",
                "decay_db",
                "waterfall_ms",
                "decay_ms",
            ):
                np.testing.assert_array_equal(
                    getattr(a.reading, name), getattr(session.history[0].reading, name)
                )
            self.assertEqual(session.history[0].reading.reflections, a.reading.reflections)
            self.path.write_text(json_report([a, b], False), encoding="utf8")
            old = read_session(self.path)
            self.assertFalse(old.simulated)
            np.testing.assert_array_equal(b.reading.impulse, old.history[1].reading.impulse)

    def test_corrupt_sessions_rejected(self):
        payload = session_bytes([pack_take(self.a)], True, 0)
        for key, value in (
            ("side", "Both"),
            ("delay_ms", None),
            ("polarity", True),
            ("corrected", "yes"),
            ("reflections", [[1, -20, 2]]),
            ("tag", "Bad"),
            ("rate", 12345),
            ("impulse", [1]),
            ("waterfall_ms", [0, 1]),
            ("response_db", [float("nan")] * 241),
            ("level_dbfs", "-3"),
            ("warnings", ["line\nbreak"]),
            ("warnings", "bad"),
            ("captured_at", "yesterday"),
            ("raw", [0]),
        ):
            with self.subTest(key=key):
                data = json.loads(payload)
                data["measurements"][0][key] = value
                self.path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    read_session(self.path)
        for data in (
            b"{",
            b'{"schema":1,"schema":1}',
            payload.replace(b'"simulated": true', b'"simulated": 1'),
            payload.replace(b'"simulated": true', b'"simulated": false'),
            session_bytes(
                [pack_take(self.a), pack_take(replace(self.b, corrected=True))], False, 0
            ),
        ):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError):
                read_session(self.path)

    def test_spread_alignment_and_quality(self):
        a = self.a
        b = replace(
            a,
            reading=replace(
                a.reading,
                level_dbfs=a.reading.level_dbfs - 0.2,
                delay_ms=0.2,
                response_db=a.reading.response_db + 1,
            ),
        )
        check = repeatability([a, b])
        self.assertAlmostEqual(check.response_span, 1)
        self.assertEqual(check.status, "Consistent")
        c = replace(a, reading=replace(a.reading, delay_ms=0.21))
        self.assertEqual(repeatability([a, c]).status, "Unstable")
        self.assertEqual(repeatability([a]).status, "Repeat needed")
        flagged = replace(a, reading=replace(a.reading, warnings=("Clipping",)))
        self.assertEqual(repeatability([a, b, flagged]).status, "Check latest")
        with self.assertRaises(ValueError):
            repeatability([a, self.b])
        with self.assertRaises(ValueError):
            list(difference(flagged, self.b))
        right = replace(b, reading=replace(b.reading, side="Right"))
        for _, _, mean, rms, peak in difference(a, right):
            np.testing.assert_allclose([mean, rms, peak], [1, 1, 1])
        for _, _, spread in variation([a, replace(b, position="20 cm left")]):
            self.assertAlmostEqual(spread, 1)

    def test_printable_report_escapes_text_and_gates_advice(self):
        a, b = self.a, self.b
        flagged = replace(a, reading=replace(a.reading, warnings=("<script>bad</script>",)))
        raw = html_report([a, b, flagged], True)
        self.assertIn("SIMULATION", raw)
        self.assertNotIn("<script>", raw)
        self.assertIn("&lt;script&gt;", raw)
        self.assertNotIn("Estimated extra delay", raw)
        clean = html_report([a, b, a, b], False)
        self.assertIn("Estimated extra delay on Left", clean)
        self.assertIn("Right minus Left", clean)
        self.assertIn("<polyline", clean)
        self.assertNotIn("http:", clean)
        self.assertNotIn("https:", clean)
        bass = np.where((a.reading.frequency_hz >= 45) & (a.reading.frequency_hz < 100), 6.0, 0.0)
        first = replace(a, tag="Pure", corrected=True, reading=replace(a.reading, response_db=bass))
        second = replace(first, position="20 cm back")
        self.assertNotIn("Bass step", html_report([first, second], False))
        self.assertIn("Bass step", html_report([first, second, first, second], False))

    def test_rear_eq_ranking_uses_only_consistent_bands_and_no_boosts(self):
        m = self.a.reading
        hz = m.frequency_hz
        db = np.zeros_like(hz)
        for lo, hi, gain in ((45, 100, 6), (100, 250, 5), (2000, 5000, 4), (5000, 12000, 3.5)):
            db[(hz >= lo) & (hz < hi)] = gain
        seat = replace(self.a, tag="UNR", corrected=True, reading=replace(m, response_db=db))
        back = replace(seat, position="20 cm back")
        html = html_report([seat, seat, back, back], False)
        best = "Bass step −2 dB + Desk step −2 dB + Presence step −1 dB + Treble step −1.5 dB"
        self.assertIn(best + "</td><td>4.72</td><td>3.08</td><td>1.64</td>", html)
        self.assertIn("<td>Bass step −2 dB</td>", html)
        changed = np.where(hz < 100, -9, db)
        back = replace(back, reading=replace(m, response_db=changed))
        html = html_report([seat, seat, back, back], False)
        self.assertNotIn("Bass step", html)
        self.assertIn("Desk step", html)
        self.assertNotIn(
            "Desk step",
            html_report([replace(t, corrected=False) for t in (seat, seat, back, back)], False),
        )
        np.testing.assert_array_equal(seat.reading.response_db, db)


class SessionUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for module in ("audioio", "audioui"):
            self.enterContext(
                patch(
                    f"adamcontroller.{module}.audio_api",
                    side_effect=AssertionError("device access"),
                )
            )
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.w = Calibration()
        self.addCleanup(self.w.close)
        self.w.tabs.setCurrentIndex(1)
        self.r = self.w.room
        self.r.files.root = self.root
        self.r.files.auto.setChecked(True)

    def measure(self):
        self.r.measure.click()
        deadline = time.monotonic() + 5
        while self.r.job is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.002)
        self.assertIsNone(self.r.job)

    def test_repeat_snapshot_review_and_return(self):
        r = self.r
        self.measure()
        self.measure()
        self.assertEqual(len(r.history), 2)
        self.assertEqual(len(r.takes), 1)
        self.assertEqual(r.repeat.count(), 2)
        r.overlay.setCurrentText("Previous take")
        self.assertEqual(len(r.plot.traces), 2)
        r.repeat.setCurrentIndex(1)
        self.assertEqual(r.selection(), 0)
        self.assertEqual(len(r.plot.traces), 1)
        path = self.root / "full.adamroom"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            r.files.save_session()
        self.assertEqual(read_session(path).selected, 0)
        before = r.history[0]
        before_source = r.source
        r.files.open(path)
        self.assertTrue(r.reviewing)
        self.assertEqual(r.selection(), 0)
        self.assertFalse(self.w.audio.start.isEnabled())
        self.assertFalse(self.w.audio.stream.running)
        r.accept_capture(np.ones(12), "Left", -36)
        self.assertIsNone(r.job)
        self.assertEqual(len(r.history), 2)
        r.measure.click()
        self.assertFalse(r.reviewing)
        self.assertEqual(r.source, before_source)
        self.assertIs(r.history[0], before)

    def test_recovery_survives_route_reset_and_malformed_files(self):
        r = self.r
        self.measure()
        saved = r.files._path(True)
        self.assertTrue(saved.exists())
        self.assertFalse(r.files._path(False).exists())
        r.reset_source(48000, "private-identity", False)
        self.assertFalse(r.takes)
        r.files.open(saved)
        self.assertTrue(r.source[2])
        self.assertTrue(r.reviewing)
        old = r.history[0]
        bad = self.root / "bad.json"
        bad.write_text('{"schema":true}')
        r.files.open(bad)
        self.assertIs(r.history[0], old)
        self.assertIn("Could not open", r.status.text())
        r.measure.click()
        self.assertFalse(r.reviewing)
        self.assertFalse(r.source[2])
        self.assertFalse(r.takes)
        self.assertNotIn("private-identity", saved.read_text(encoding="utf8"))

    def test_failed_recovery_does_not_discard_a_valid_take(self):
        self.measure()
        saved = self.r.files._path(True)
        before = saved.read_bytes()
        with patch("adamcontroller.roomfiles.write_file", side_effect=OSError("disk full")):
            self.measure()
        self.assertIn("disk full", self.r.status.text())
        self.assertEqual(saved.read_bytes(), before)
        self.assertEqual(len(self.r.history), 2)

    def test_mic_archive_cannot_join_active_simulation(self):
        r = self.r
        self.measure()
        r.review(Session((take("Right"),), False, 0))
        self.assertFalse(r.source[2])
        self.assertFalse(self.w.audio.stream.running)
        self.w.tabs.setCurrentIndex(2)
        self.w.studio.use_room.click()
        self.assertFalse(self.w.studio.curves[0].simulated)
        self.w.tabs.setCurrentIndex(1)
        r.measure.click()
        self.assertTrue(r.source[2])
        self.assertTrue(self.w.audio.simulated)

    def test_mic_file_actions_use_same_calibration_without_opening_devices(self):
        class Input:
            def id(self):
                return b"private-device"

            def description(self):
                return "Mock channel"

        self.w.audio._load_devices([Input()], [])
        self.w.audio.mic.setCurrentIndex(1)
        self.r.files._update()
        self.assertTrue(self.r.files.mic.isEnabled())
        path = self.root / "mic.txt"
        path.write_text("20 -2\n20000 3\n", encoding="utf8")
        for action, expected in zip(self.r.files.mic.actions(), ([2, -3], [-2, 3]), strict=True):
            source = self.r.source
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                action.trigger()
            np.testing.assert_array_equal(self.w.meter.correction[1], expected)
            self.assertNotEqual(source, self.r.source)
            self.assertFalse(self.w.audio.stream.running)
