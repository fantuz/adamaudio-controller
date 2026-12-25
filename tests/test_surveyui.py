"""Desktop, phone and CLI agreement with synthetic audio and guest-only loopback."""

import hashlib
import io
import json
import os
import socket
import tempfile
import time
import unittest
import wave
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from adamcontroller import cli, survey, survey_signal, surveyio
from adamcontroller.phonecert import make_context, qr_matrix
from adamcontroller.surveyui import SurveyDialog
from tests.qt_helpers import dispose_window


class SurveyWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for path in (
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
        ):
            guard = self.enterContext(patch(path, side_effect=AssertionError(path)))
            self.addCleanup(guard.assert_not_called)

    def dialog(self, demo=False):
        owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.demo_enabled = demo
        d = SurveyDialog(owner)

        def finish():
            self.wait_for(d)
            d.dirty = False
            dispose_window(d)

        self.addCleanup(finish)
        d.show()
        self.app.processEvents()
        return d

    def wait_for(self, d):
        limit = time.monotonic() + 18
        while d.job and time.monotonic() < limit:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertIsNone(d.job)
        self.app.processEvents()

    def command(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = cli.main(["survey", "--json", *map(str, args)])
        self.assertEqual(result, expected, err.getvalue())
        return json.loads(out.getvalue()) if expected == 0 else err.getvalue()

    def test_no_implicit_devices_or_demo_and_explicit_step_sequence(self):
        d = self.dialog()
        self.assertTrue(d.example.isHidden())
        self.assertIsNone(d.phone.server)
        self.assertFalse(d.player.active)
        self.assertEqual(d.rows, [])
        self.assertTrue(d.wav.isEnabled())
        for mode, count in (("Check", 2), ("Guided", 10), ("Roaming", 12)):
            d.mode.setCurrentText(mode)
            self.assertEqual(2 * d.zone.count(), count)
            self.assertEqual(d.task()["zone"], survey.LOCATIONS[mode][0])
        d.simulate()
        self.assertIsNone(d.job)

    def test_all_guided_targets_and_undo(self):
        d = self.dialog(True)
        d.mode.setCurrentText("Guided")
        for task in surveyio.sequence("Guided", "Before"):
            self.assertEqual(d.task(), task)
            d.example.click()
            self.wait_for(d)
            self.assertFalse(d.wav.isEnabled())
            self.assertFalse(d.player.isEnabled())
            self.assertFalse(d.tabs.isTabEnabled(1))
            self.assertEqual(d.rows[-1]["origin"], "Demo")
            self.assertFalse(d.rows[-1]["warnings"])
            d.next.click()
        self.assertEqual(len(d.rows), 10)
        self.assertFalse(d.next.isEnabled())
        d.remove.click()
        self.assertEqual(len(d.rows), 9)
        self.assertTrue(d.next.isEnabled())
        d.next.click()
        self.assertEqual(d.side.currentText(), "Right")
        self.assertEqual(d.zone.currentText(), survey.GUIDED[-1])

    def test_file_import_preserves_quality_and_bad_capture_does_not_replace(self):
        d = self.dialog()
        recording = self.root / "mic.wav"
        samples, rate = survey_signal.simulate("Check", "Left")
        with wave.open(str(recording), "wb") as wav:
            wav.setparams((1, 2, rate, 0, "NONE", ""))
            wav.writeframes((samples * 32768).astype("<i2").tobytes())
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(recording), "")):
            d.wav.click()
            self.wait_for(d)
            self.assertEqual(len(d.rows), 1, d.status.text())
            self.assertEqual(d.rows[0]["processing"], "unknown")
            self.assertIn("unknown", d.status.text())
            self.assertFalse(d.example.isEnabled())
            session = self.root / "survey.json"
            result = self.command("--mode", "Check", "--capture", recording, "--output", session)
            self.assertEqual(result, d.review.report)
            self.assertEqual(self.command("--session", session), result)
            recording.write_bytes(b"bad")
            d.wav.click()
            self.wait_for(d)
            self.assertIn("retained", d.status.text())
            self.assertEqual(survey.load(session), d.rows)
        with patch.object(
            QFileDialog, "getSaveFileName", return_value=(str(self.root / "report.html"), "")
        ):
            d.export.click()
            self.assertTrue((self.root / "report.html").exists())
            self.assertTrue(d.dirty)

    def test_phone_busy_port_then_retry_and_progress_reset(self):
        phone = self.dialog(True).phone
        phone.host.setEditText("127.0.0.1")
        with socket.socket() as held:
            held.bind(("127.0.0.1", 0))
            held.listen()
            port = held.getsockname()[1]
            phone.port.setValue(port)
            phone.start.click()
            self.assertIsNone(phone.server)
            self.assertEqual(phone.state.text(), "NOT STARTED")
            self.assertIn(f"Phone HTTPS port {port}", phone.note.text())
            self.assertFalse(phone.tick.isActive())
            self.assertFalse(phone.code.pixmap().width())
            self.assertTrue(phone.start.isEnabled())
        phone.start.click()
        self.assertIsNotNone(phone.server, phone.note.text())
        self.assertTrue(phone.tick.isActive())
        phone.server._observe("/", 200)
        phone.update_session()
        self.assertFalse(phone.progress.isHidden())
        self.assertIn("Pair with desktop", phone.progress.text())
        phone.stop_button.click()
        self.assertTrue(phone.progress.isHidden())
        self.assertEqual(phone.progress.text(), "")
        self.assertTrue(phone.start.isEnabled())

    def test_pairing_end_to_end_and_one_ack_per_take(self):
        # Real HTTPS transport is exercised in test_phone. Exercise the UI,
        # ticket, receive validation and worker together without a phone.
        d = self.dialog(True)
        d.phone.host.setEditText("127.0.0.1")
        d.phone.port.setMinimum(0)
        d.phone.port.setValue(0)
        d.phone.start.click()
        server = d.phone.server
        self.assertIsNotNone(server, d.phone.note.text())
        self.assertTrue(d.phone.code.pixmap().width() > 100)
        self.assertFalse(d.example.isEnabled())
        invite = server.url.split("#")[1]
        status, paired = server._request("/pair", "Bearer " + invite, {})
        self.assertEqual(status, 200)
        token = "Bearer " + paired["session"]
        _, job = server._request("/task", token, {})
        samples, rate = survey_signal.simulate("Check", "Left")
        pcm = (samples * 32768).astype("<i2").tobytes()
        meta = dict(
            ticket=job["ticket"],
            rate=rate,
            processing="off",
            times=[],
            sha256=hashlib.sha256(pcm).hexdigest(),
        )
        for _ in range(2):
            self.assertEqual(server._request("/take", token, meta, pcm)[0], 200)
        d.phone.update_session()
        self.wait_for(d)
        self.assertEqual(len(d.rows), 1, d.status.text())
        self.assertEqual(d.rows[0]["origin"], "Phone")
        self.assertIn("TCP", d.timing.text())
        self.assertNotIn(invite, json.dumps(d.rows))
        self.assertIsNone(server.poll())
        self.assertFalse(d.phone.code.pixmap().width())
        d.phone.stop_button.click()
        self.assertIsNone(d.phone.server)
        self.assertFalse(d.phone.tick.isActive())

    def test_cli_take_count_in_plain_text_and_json(self):
        row = surveyio.example(surveyio.target("Check"))
        for count, label in ((1, "1 take"), (2, "2 takes")):
            with self.subTest(count=count):
                path = self.root / f"survey-{count}.json"
                survey.save(path, [row] * count)
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(cli.main(["survey", "--session", str(path)]), 0)
                self.assertEqual(out.getvalue().splitlines()[0], f"{label}. {survey.SCOPE}")
                self.assertEqual(self.command("--session", path)["count"], count)

    def test_signals_examples_reports_and_overwrite_guard(self):
        for mode in survey.LOCATIONS:
            path = self.root / (mode + ".wav")
            self.command("--signal", path, "--mode", mode, "--side", "Right")
            with wave.open(str(path), "rb") as wav:
                self.assertEqual(wav.getnchannels(), 2)
                self.assertEqual(wav.getnframes(), round(surveyio.DURATION[mode] * 48000))
                audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
                self.assertLessEqual(int(np.max(abs(audio))), int(32768 * 10 ** (-36 / 20)))
            self.command("--capture", path, expected=2)
            self.command("--signal", path, expected=2)
        example = self.root / "example.json"
        report = self.command("--example", "--mode", "Check", "--output", example)
        self.assertEqual(report["count"], 4)
        self.assertEqual(report, survey.summary(survey.load(example)))
        self.assertTrue(report["simulated"])
        self.command("--page", self.root / "recorder.html")
        self.assertIn("getUserMedia", (self.root / "recorder.html").read_text("utf-8"))
        self.command("--page", self.root / "recorder.html", expected=2)
        self.command("--session", example, "--output", self.root / "comparison.csv")
        self.assertTrue((self.root / "comparison.csv").is_file())

    def test_certificate_and_qr(self):
        ctx, fingerprint = make_context("127.0.0.1")
        self.assertEqual(len(fingerprint), 64)
        self.assertGreaterEqual(ctx.minimum_version.value, 771)
        matrix = qr_matrix("https://127.0.0.1:8767/#" + "a" * 48)
        self.assertTrue(all(len(row) == len(matrix) for row in matrix))
        self.assertFalse(any(matrix[0]))
        with self.assertRaises(ValueError):
            make_context("127.0.0.1", cert="missing.pem")
