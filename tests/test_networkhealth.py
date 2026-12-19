"""Read-only diagnostics on synthetic frames and isolated UDP loopback peers."""

import json
import os
import select
import tempfile
import time
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QWidget

from adamcontroller.backplate import demo_defaults
from adamcontroller.lab import LabServer
from adamcontroller.networkhealth import STALE_AFTER, Frame, NetworkHealth, frames, timings
from adamcontroller.networkhealthui import WATCH_LIMIT, NetworkHealthDialog
from adamcontroller.panelui import PanelEditor
from adamcontroller.protocol import Speaker
from adamcontroller.session import Result, Session
from adamcontroller.stereo import Channel
from adamcontroller.window import Controller


def initial():
    channel = Channel("A7V", "PRIVATE-L", -8, False, False, "XLR", "Ext")
    peer = Frame(1.0, 3, 0, 0, 0, (2.0, 4.0, 3.0), 7, 0, (), None, False)
    return Result(
        "connect",
        (channel, replace(channel, serial="PRIVATE-R")),
        live=True,
        network=(peer, peer),
    )


class NetworkHealthTests(unittest.TestCase):
    def test_short_reply_is_visible_between_coarse_windows_clock_ticks(self):
        with (
            closing(Speaker("127.0.0.1")) as speaker,
            patch.object(speaker, "_exchange", return_value=(0, b"")),
            patch("adamcontroller.protocol.monotonic", return_value=3.0),
            patch("adamcontroller.networkhealth.monotonic", return_value=3.0),
            patch("adamcontroller.protocol.perf_counter", return_value=17.0),
            patch("adamcontroller.networkhealth.perf_counter", return_value=17.006875),
        ):
            speaker._call(3, 3, 1)
            self.assertEqual(frames([speaker])[0].latencies, (6.875,))

    def test_distribution_is_per_slot_and_ages_without_mutation(self):
        self.assertEqual(timings(()), (None, None, None))
        self.assertEqual(timings((0, 1)), (0.5, 1, 1))
        self.assertEqual(timings(range(100, 0, -1)), (50.5, 95, 100))
        clock = Mock(return_value=10.0)
        watch = NetworkHealth(clock)
        connected = initial()
        watch.observe(connected)
        watch.hint({"level", "PRIVATE-R"})
        left, right = connected.channels
        a, b = connected.network
        watch.observe(
            replace(
                connected,
                action="poll",
                channels=(left, replace(right, level=-9)),
                network=(
                    a,
                    replace(b, latencies=(7,), batches=1, fields=("level",), last_hint=9.81),
                ),
            )
        )
        data = watch.report()
        self.assertFalse(data["stale"])
        a, b = data["slots"]
        self.assertEqual(a["median_ms"], 3)
        self.assertEqual(a["polls_without_hint"], 1)
        self.assertIsNone(a["latest_hint_to_read_ms"])
        self.assertEqual(b["maximum_ms"], 7)
        self.assertEqual(b["after_hint"], 1)
        self.assertEqual(b["latest_hint_to_read_ms"], 190)
        self.assertEqual(b["observed_changes"], ["level"])
        self.assertNotIn("PRIVATE", json.dumps(data))
        clock.return_value += STALE_AFTER
        self.assertTrue(watch.report()["stale"])
        self.assertEqual(watch.reads, 1)

    def test_loopback_silence_counts_once_recovery_and_window_bound(self):
        with LabServer() as lab, closing(Speaker("127.0.0.1", lab.port, timeout=0.15)) as client:
            lab.configure(offline=True)
            with self.assertRaises(TimeoutError):
                client.mute()
            lab.configure(offline=False)
            (old,) = frames([client])
            for _ in range(257):
                self.assertFalse(client.mute())
            (now,) = frames([client])
            self.assertEqual(old.replies, 0)
            self.assertEqual((now.replies, now.failures, now.timeouts), (257, 1, 1))
            self.assertEqual(len(now.latencies), 256)
            self.assertEqual(lab.snapshot()["writes"], 0)

    def test_reconnect_timeline_is_bounded_and_replacement_starts_clean(self):
        watch = NetworkHealth()
        connected = initial()
        watch.observe(connected)
        watch.observe(Result("poll", live=True, error="PRIVATE-L at 192.0.2.12"))
        self.assertTrue(watch.report()["stale"])
        self.assertEqual(watch.errors, 1)
        watch.observe(Result("disconnect"))
        watch.observe(connected)
        self.assertEqual(watch.reconnects, 1)
        self.assertEqual(
            [e["observation"] for e in watch.timeline],
            ["Connected", "Operation failed", "Disconnected", "Reconnected"],
        )
        self.assertNotIn("192.0.2.12", json.dumps(watch.report()))
        for _ in range(257):
            watch.hint({"delay"})
        self.assertEqual(len(watch.timeline), 256)
        other = replace(connected, channels=connected.channels[::-1])
        watch.observe(other)
        self.assertEqual(len(watch.timeline), 1)
        self.assertEqual(watch.reconnects, 0)
        watch.observe(replace(connected, action="poll"))
        self.assertEqual(watch.reads, 0)
        watch.observe(Result("demo"))
        self.assertEqual(watch.report()["slots"], [])
        self.assertEqual(watch.report()["timeline"], [])


class HealthWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def owner(self):
        owner = QWidget()
        self.addCleanup(owner.close)
        owner.enabled = owner.closing = False
        owner.live = True
        owner.busy = ""
        owner.pending = None
        owner.dispatch = Mock(return_value=True)
        owner.network_health = NetworkHealth()
        connected = initial()
        owner.pair = connected.channels
        owner.network_health.observe(connected)
        return owner

    def test_opt_in_monitor_stops_on_timeout_lock_loss_and_close(self):
        w = self.owner()
        d = NetworkHealthDialog(w)
        self.addCleanup(d.close)
        d.resize(540, 420)
        d.show()
        self.app.processEvents()
        self.assertLessEqual(d.width(), 540)
        self.assertTrue(d.watch.isVisible())
        d.watch.setFocus()
        d.refresh()
        self.assertIs(d.focusWidget(), d.watch)
        w.dispatch.assert_not_called()
        d.watch.click()
        w.dispatch.assert_called_once_with("poll")
        self.assertTrue(d.poll_timer.isActive())
        w.busy = "poll"
        d.poll()
        w.busy = ""
        d.started -= WATCH_LIMIT
        d.poll()
        self.assertFalse(d.poll_timer.isActive())
        d.watch.click()
        w.enabled = True
        d.poll()
        d.refresh()
        self.assertFalse(d.watch.isEnabled())
        self.assertFalse(d.poll_timer.isActive())
        w.enabled = False
        d.refresh()
        d.watch.click()
        w.network_health.observe(Result("poll", error="No reply", live=True))
        d.refresh()
        self.assertFalse(d.poll_timer.isActive())
        self.assertIn("STALE", d.badge.text())
        self.assertEqual(w.dispatch.call_count, 3)
        self.assertTrue(all(c.args == ("poll",) for c in w.dispatch.call_args_list))
        d.reject()
        self.assertFalse(d.update_timer.isActive())

    def test_export_protects_existing_file_and_contains_no_identifiers(self):
        w = self.owner()
        d = NetworkHealthDialog(w)
        self.addCleanup(d.close)
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "status.json"
            with patch(
                "adamcontroller.networkhealthui.QFileDialog.getSaveFileName",
                return_value=(str(file), ""),
            ):
                d.export.click()
                original = file.read_bytes()
                self.assertNotIn(b"PRIVATE", original)
                self.assertEqual(len(json.loads(original)["slots"]), 2)
                d.export.click()
                self.assertIn("exists", d.export.text())
                self.assertEqual(original, file.read_bytes())
        w.dispatch.assert_not_called()

    def test_example_requires_opted_in_demo_and_never_changes_real_report(self):
        w = self.owner()
        w.demo_enabled = True
        d = NetworkHealthDialog(w)
        self.addCleanup(d.close)
        d.show()
        d.example()
        self.assertIs(d.health, w.network_health)
        w.live = w.demo_enabled = False
        w.network_health.observe(Result("demo"))
        d.refresh()
        self.assertFalse(d.sample.isVisible())
        w.demo_enabled = True
        d.refresh()
        self.assertTrue(d.sample.isVisible())
        d.sample.click()
        self.assertEqual(d.health.report()["mode"], "Demo example")
        self.assertEqual(d.metrics.rowCount(), 11)
        self.assertEqual(d.log.rowCount(), 4)
        self.assertEqual(w.network_health.report()["slots"], [])
        d.sample.click()
        self.assertEqual(d.metrics.rowCount(), 0)
        self.assertIs(d.health, w.network_health)
        w.dispatch.assert_not_called()

    def test_conflicting_changes_preserve_preview_until_revert(self):
        w = self.owner()
        w.enabled = True
        d = PanelEditor(w)
        self.addCleanup(d.hide)
        d.show()
        self.app.processEvents()
        d.timer.stop()
        base = Result("panel_read", live=True, enabled=True, channels=w.pair, panel=demo_defaults())
        d.results(base)
        d.edit("brightness", 87)
        d.verified_at -= STALE_AFTER
        with patch("adamcontroller.panelui.QMessageBox.question") as prompt:
            d.confirm()
            prompt.assert_not_called()
        w.dispatch.assert_called_with("panel_read", 0)
        d.results(replace(base, panel=base.panel | {"brightness": 87}))
        self.assertFalse(d.apply.isEnabled())
        self.assertIn("Front brightness", d.notice.text())
        d.poll()
        d.results(replace(base, channels=(replace(w.pair[0], mute=True), w.pair[1])))
        self.assertTrue(d.conflict)
        self.assertIn("Mute", d.notice.text())
        self.assertEqual(d.draft["brightness"], 87)
        self.assertFalse(d.apply.isEnabled())
        d.reset()
        self.assertFalse(d.conflict)
        self.assertEqual(d.draft, d.reported)
        d.poll()
        d.results(replace(base, panel=base.panel | {"delay": 9}))
        self.assertIn("Delay", d.notice.text())
        self.assertTrue(d.values["delay"].toolTip())
        self.assertTrue(all(c.args[0] == "panel_read" for c in w.dispatch.call_args_list))

    def test_real_worker_with_loopback_peer_reports_hints_and_poll_only_changes(self):
        lab = self.enterContext(LabServer())
        session = Session()
        self.addCleanup(session.close)
        watch = NetworkHealth()
        session.finished.connect(watch.observe)
        session.changed.connect(lambda serials, fields: watch.hint(fields))
        session.run("connect_single", [lab.address], 0)
        self.assertEqual(watch.mode, "Loopback")
        self.assertEqual(watch.peers[0].subscriptions, 7)
        lab.external("voicing", 1)
        self.assertTrue(select.select([session.clients[0]._sock], [], [], 2)[0])
        session.drain_events()
        self.assertEqual(watch.hints, 1)
        session.run("panel_read", 0, 0)
        self.assertEqual(watch.last_source, ["After hint"])
        self.assertEqual(watch.changes, [("voicing",), ()])
        lab.external("brightness", 90)
        session.run("panel_read", 0, 0)
        self.assertEqual(watch.last_source, ["Poll"])
        self.assertEqual(watch.changes, [("brightness",), ()])
        self.assertNotIn("127.0.0.1", json.dumps(watch.report()))
        self.assertEqual(lab.snapshot()["writes"], 0)

    def test_controller_keeps_observations_when_idle_poll_does_not_redraw(self):
        lab = self.enterContext(LabServer())
        directory = self.enterContext(tempfile.TemporaryDirectory())
        owner = Controller(
            smoke=True, settings=QSettings(directory + "/test.ini", QSettings.IniFormat)
        )
        self.addCleanup(owner.close)
        owner.show()
        owner.timer.stop()

        def wait():
            deadline = time.monotonic() + 5
            while owner.busy and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.002)
            self.assertFalse(owner.busy)

        wait()
        self.assertTrue(owner.connect_pair([lab.address], use_positions=False))
        wait()
        self.assertEqual(owner.network_health.mode, "Loopback")
        with patch.object(owner, "paint_controls", wraps=owner.paint_controls) as redraw:
            owner.poll()
            wait()
            redraw.assert_not_called()
        self.assertEqual(owner.network_health.reads, 1)
        self.assertFalse(owner.enabled)
        self.assertEqual(lab.snapshot()["writes"], 0)
