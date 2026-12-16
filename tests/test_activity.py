"""Dashboard statistics and replay with synthetic readings or isolated loopback."""

import json
import os
import tempfile
import time
import unittest
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller.dashboard import MonitorLog
from adamcontroller.lab import LabServer
from adamcontroller.protocol import Speaker, StatusError
from adamcontroller.replay import LIMIT, MAX_BYTES, MAX_MS, load_recording, save_recording, validate
from adamcontroller.session import Result
from adamcontroller.stereo import Channel
from adamcontroller.timing import Sample, breakdown, summary
from adamcontroller.window import Controller

LEFT = Channel("A7V", "SECRET-L", -19, False, False, "XLR", "Ext")
RIGHT = Channel("A8H", "SECRET-R", -18, True, True, "RCA", "UNR")


class TimingTests(unittest.TestCase):
    def test_nearest_rank_jitter_groups_and_alert_boundary(self):
        samples = [Sample("step", i * 1_000_000, i == 90) for i in range(1, 101)]
        self.assertEqual(
            summary(samples, 95),
            dict(
                count=100,
                failed=1,
                slow=6,
                last_ms=100,
                median_ms=50.5,
                p95_ms=95,
                p99_ms=99,
                max_ms=100,
                jitter_ms=1,
            ),
        )
        samples.insert(1, Sample("poll", 800_000_000, True))
        report = breakdown(samples, 200)
        self.assertEqual(report["actions"]["step"]["jitter_ms"], 1)
        self.assertEqual(report["overall"]["failed"], 2)
        self.assertEqual(report["overall"]["slow"], 1)
        self.assertIsNone(report["actions"]["poll"]["jitter_ms"])
        self.assertEqual(report["samples"][1], dict(action="poll", ms=800, failed=True))
        self.assertIsNone(summary([], 100)["p99_ms"])

    def test_window_evicts_old_actions_and_scrubs_unrecognized_names(self):
        log = MonitorLog()
        log.record(Result("enable"))
        for _ in range(119):
            log.record(Result("poll"))
        log.record(Result("SECRET-L", error="192.0.2.1"))
        report = log.report("DEMO", "Demo")
        self.assertEqual(report["completed"], 121)
        self.assertEqual(report["timing"]["overall"]["count"], 120)
        self.assertEqual(set(report["timing"]["actions"]), {"poll", "other"})
        self.assertNotIn("SECRET", json.dumps(report))
        self.assertNotIn("192.0.2", json.dumps(report))


class RecordingTests(unittest.TestCase):
    def setUp(self):
        self.log = MonitorLog()
        self.rec = self.log.recorder
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "take.json"
        self.clock = self.enterContext(
            patch("adamcontroller.replay.perf_counter_ns", return_value=0)
        )

    def start(self):
        self.log.record(Result("connect", (LEFT, RIGHT)))
        self.rec.start(self.log)

    def test_record_readbacks_panel_failure_recovery_and_reset(self):
        with self.assertRaises(ValueError):
            self.rec.start(self.log)
        self.start()
        self.clock.return_value = 5_800_000
        self.log.record(Result("poll", (LEFT, RIGHT)))
        self.log.record(Result("discover", error="private"))
        self.log.record(Result("inspect"))
        self.log.begin("panel_read", 1)
        self.log.record(
            Result("panel_read", (LEFT, RIGHT), panel={"bass": -1, "secret": "private"})
        )
        self.log.record(Result("step", error="192.0.2.1 SECRET-L"))
        self.log.record(Result("poll", (LEFT, RIGHT)))
        self.clock.return_value = 9_000_000
        self.log.record(Result("step", (replace(LEFT, level=-20), RIGHT)))
        self.log.reset()
        self.assertFalse(self.rec.active)
        save_recording(self.path, self.rec.data)
        data = load_recording(self.path)
        self.assertEqual(data, self.rec.data)
        self.assertEqual(data["models"], ["A7V", "A8H"])
        frames = data["frames"]
        self.assertEqual(
            [f["action"] for f in frames], ["start", "panel_read", "step", "poll", "step"]
        )
        self.assertEqual([f["ms"] for f in frames], [0, 5, 5, 5, 9])
        self.assertNotIn("level", frames[0]["values"][1])
        self.assertEqual(frames[1]["values"][1]["bass"], -1)
        self.assertTrue(frames[2]["failed"])
        self.assertEqual(frames[1]["values"], frames[2]["values"])
        self.assertEqual(frames[-1]["values"][0]["level"], -20)
        for term in ("192.0.2", "secret", "private", "serial", "address"):
            self.assertNotIn(term, json.dumps(data).lower())

    def test_identity_stale_and_time_limit(self):
        self.start()
        self.log.record(Result("poll", (replace(LEFT, serial="different"), RIGHT)))
        self.assertFalse(self.rec.active)
        self.assertEqual(len(self.rec.data["frames"]), 1)
        self.log.record(Result("poll", error="hidden"))
        with self.assertRaises(ValueError):
            self.rec.start(self.log)
        self.start()
        self.clock.return_value = MAX_MS * 1_000_000
        self.log.record(Result("step", (LEFT, RIGHT)))
        self.assertFalse(self.rec.active)
        self.assertIn("30 minutes", self.rec.reason)

    def test_bounded_recording_stops_without_losing_first_state(self):
        self.start()
        for _ in range(LIMIT + 1):
            self.log.record(Result("step", (LEFT, RIGHT)))
        self.assertEqual(len(self.rec.data["frames"]), LIMIT)
        self.assertFalse(self.rec.active)
        save_recording(self.path, self.rec.data)
        self.assertEqual(load_recording(self.path)["frames"][0]["action"], "start")

    def test_reject_untrusted_files_before_any_network_use(self):
        self.start()
        self.log.record(Result("step", (LEFT, RIGHT)))
        for key, value in (
            ("mute", True),
            ("level", 13),
            ("mute", 2),
            ("input", -1),
            ("identify", 1),
            ("brightness", 256),
            ("address", "192.0.2.1"),
        ):
            data = deepcopy(self.rec.data)
            data["frames"][1]["values"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(data)
        for delta in (
            {"ms": True},
            {"ms": -1},
            {"ms": MAX_MS + 1},
            {"action": "set_unknown"},
            {"values": []},
            {"failed": 1},
            {"extra": 1},
        ):
            data = deepcopy(self.rec.data)
            data["frames"][1].update(delta)
            with self.assertRaises(ValueError):
                validate(data)
        for key, value in (
            ("models", ["A7V", "Sub8 PRO"]),
            ("frames", []),
            ("format", "unknown"),
            ("address", "127.0.0.1"),
        ):
            with self.assertRaises(ValueError):
                validate(self.rec.data | {key: value})
        data = deepcopy(self.rec.data)
        data["frames"][1]["failed"] = True
        data["frames"][1]["values"][0]["level"] = -1
        with self.assertRaises(ValueError):
            validate(data)
        original = json.dumps(self.rec.data)
        with patch("socket.socket", side_effect=AssertionError):
            for text in (
                original.replace('{"format":', '{"format":0,"format":'),
                "[" * 2000,
                "!" * (MAX_BYTES + 1),
            ):
                self.path.write_text(text)
                with self.assertRaises(ValueError):
                    load_recording(self.path)

    def test_replay_wire_access_is_read_only_and_missing_values_stay_unknown(self):
        self.start()
        values = self.rec.data["frames"][0]["values"][0]
        with LabServer("A7V", replay_values=values) as peer:
            with closing(Speaker("127.0.0.1", peer.port)) as client:
                self.assertEqual(client.level(), -19)
                with self.assertRaises(StatusError) as e:
                    client.set_level(-15)
                self.assertEqual(e.exception.status, 15)
                with self.assertRaises(StatusError):
                    client.brightness()
                with self.assertRaises(ValueError):
                    peer.external("level", -18)
                peer.load_frame(values | {"level": -17, "brightness": 64})
                self.assertEqual(client.level(), -17)
                self.assertEqual(client.brightness(), 64)
                self.assertEqual(peer.snapshot()["writes"], 0)
        self.assertFalse(peer._worker.is_alive())


class ActivityUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for target in (
            "adamcontroller.session.discover",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.vendor.load",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError))
            self.addCleanup(guard.assert_not_called)
        self.w = Controller(
            smoke=True, settings=QSettings(str(self.directory / "demo.ini"), QSettings.IniFormat)
        )
        self.addCleanup(self.w.close)
        self.w.timer.stop()
        self.wait()

    def wait(self):
        deadline = time.monotonic() + 5
        while self.w.busy and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertFalse(self.w.busy)
        self.app.processEvents()

    def test_trace_filter_threshold_and_idle_frames(self):
        w = self.w
        w.health.click()
        dash = w.dashboard
        w.monitor_log.recent.extend(
            [Sample("step", 250_000_000, False), Sample("poll", 5_000_000, True)]
        )
        dash.timing_button.click()
        dlg = dash.timing_dialog
        dlg.filter.setCurrentIndex(dlg.filter.findData("step"))
        dlg.threshold.setValue(250)
        dash.refresh()
        self.wait()
        self.assertIn("1 slow", dash.warning.text())
        self.assertTrue(dlg.warning.isVisible())
        self.assertEqual(dlg.metrics[2].text(), "250.0 ms")
        frame = dlg.trace.grab().toImage()
        dlg.refresh()
        self.assertEqual(frame, dlg.trace.grab().toImage())
        dlg.threshold.setValue(500)
        self.assertFalse(dlg.warning.isVisible())
        self.assertEqual(dash.snapshot()["timing"]["threshold_ms"], 500)
        w.monitor_log.reset()
        dlg.refresh()
        self.assertEqual(dlg.filter.count(), 1)
        self.assertEqual(dlg.metrics[0].text(), "—")
        dash.close()
        self.assertFalse(dlg.isVisible())

    def test_record_save_open_seek_and_replay_do_not_dispatch_to_controller(self):
        w = self.w
        w.record_action.trigger()
        d = w.recorder_dialog
        d.record.click()
        self.assertTrue(d.rec.active)
        self.assertTrue(w.dispatch("step", -1))
        self.wait()
        self.assertTrue(w.dispatch("set_mute", True))
        self.wait()
        d.record.click()
        self.assertEqual(d.length, 3)
        self.assertFalse(d.rec.active)
        path = self.directory / "test.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            d.save.click()
        self.assertTrue(path.is_file())
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            d.load.click()
        self.assertEqual(d.index, 0)
        baseline = w.monitor_log.completed
        with patch.object(w, "dispatch", side_effect=AssertionError):
            d.play.click()
            servers = list(d.peers)
            self.assertEqual(len(servers), 2)
            self.assertTrue(d.timer.isActive())
            d.play.click()
            self.assertFalse(d.timer.isActive())
            d.next.click()
            self.assertEqual(servers[0].snapshot()["values"]["level"], -19)
            d.play.click()
            end = time.monotonic() + 3
            while d.timer.isActive() and time.monotonic() < end:
                self.app.processEvents()
                time.sleep(0.005)
            self.assertEqual(d.index, 2)
            self.assertEqual(servers[0].snapshot()["values"]["mute"], 5)
            self.assertEqual(w.monitor_log.completed, baseline)
            self.assertFalse(w.live)
            d.close()
            self.assertFalse(any(s._worker.is_alive() for s in servers))

    def test_cancel_replacement_and_partial_lab_failure(self):
        self.w.open_recorder()
        d = self.w.recorder_dialog
        d.record.click()
        d.record.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            d.record.click()
            self.assertFalse(d.rec.active)
        with (
            LabServer() as first,
            patch("adamcontroller.replayui.LabServer", side_effect=[first, OSError()]),
        ):
            d.play.click()
            self.assertFalse(d.peers)
            self.assertFalse(first._worker.is_alive())

    def test_preset_and_brightness_readbacks_in_replay(self):
        w = self.w
        rec = w.monitor_log.recorder
        rec.start(w.monitor_log)
        self.assertTrue(w.dispatch("preset_read"))
        self.wait()
        self.assertTrue(w.dispatch("set_brightness", 48))
        self.wait()
        rec.stop()
        frames = rec.data["frames"]
        self.assertEqual([v["brightness"] for v in frames[1]["values"]], [128, 128])
        self.assertEqual([v["brightness"] for v in frames[2]["values"]], [48, 48])
        self.assertEqual([v["rear_leds"] for v in frames[2]["values"]], [1, 1])
