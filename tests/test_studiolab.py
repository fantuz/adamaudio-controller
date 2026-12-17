"""The Studio lab only targets real OCP.1 clients at disposable loopback peers."""

import json
import os
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from adamcontroller import cli
from adamcontroller.lab import HOST, MAX_STUDIO_DEVICES
from adamcontroller.stereo import Stereo
from adamcontroller.studio import Studio
from adamcontroller.studiolab import NetworkLab, StudioLab


class MultiRoom(unittest.TestCase):
    def setUp(self):
        self.studio = Studio()
        self.lab = NetworkLab(self.studio.rooms)
        self.addCleanup(self.lab.close)
        self.targets = self.studio.groups[0].members

    def writes(self):
        return [d.peer.snapshot()["writes"] for d in self.lab.devices]

    def test_real_clients_across_five_models_and_same_model_elsewhere(self):
        lab = self.lab
        self.assertEqual(len(lab.devices), 15)
        self.assertEqual(len({d.peer.address for d in lab.devices}), 15)
        self.assertEqual(len({d.serial for d in lab.devices}), 15)
        self.assertTrue(all(d.peer._sock.getsockname()[0] == HOST for d in lab.devices))
        self.assertIn("Verified 4 monitors", lab.apply(self.targets, "down"))
        self.assertEqual(self.writes(), [1, 1, 0, 1, 1] + [0] * 10)
        for i, level in enumerate((-19, -18)):
            self.assertEqual(lab.devices[i].peer.snapshot()["values"]["level"], level)
        self.assertEqual(self.studio.rooms[0].pairs[0].left, -18)
        self.assertIn("0 outside selection", lab.apply(self.targets, "up"))
        for command in ("mute", "unmute"):
            self.assertIn("Verified 12 monitors", lab.apply(tuple(lab.pairs), command))
            for device in lab.devices:
                data = device.peer.snapshot()
                if not device.peer.tcp:
                    self.assertEqual(data["values"]["mute"], 5 if command == "mute" else 1)
                else:
                    self.assertEqual(data["writes"], 0)
                    self.assertEqual(data["requests"], 0)

    def test_inspect_sub_props_via_tcp_without_group_commands(self):
        self.assertIn("objects", self.lab.inspect(0))
        self.assertIn("Low-pass 80 Hz (Enabled)", self.lab.inspect(7))
        self.assertIn("High-pass 100 Hz (Disabled)", self.lab.inspect(2))
        self.assertEqual(sum(self.writes()), 0)
        self.assertGreater(self.lab.devices[2].peer.snapshot()["requests"], 10)

    def test_all_members_checked_before_writes(self):
        lab = self.lab
        last = lab.pairs[self.targets[-1]][-1].peer
        for config in (dict(offline=True), dict(unsupported="level"), dict(unsupported="mute")):
            last.configure(**config)
            with self.assertRaisesRegex(ValueError, "Blocked"):
                lab.apply(self.targets, "down")
            last.configure(offline=False, unsupported="")
        lab.ceilings[self.targets[-1]] = -17
        with self.assertRaisesRegex(ValueError, "limit"):
            lab.apply(self.targets, "up")
        last.replace_identity()
        with self.assertRaisesRegex(ValueError, "Identity changed"):
            lab.apply(self.targets, "mute")
        self.assertEqual(sum(self.writes()), 0)
        self.assertEqual(lab.status()[self.targets[-1]], ("Online", "Replaced"))

    def test_drop_ack_uses_one_write_and_reconnect_reports_partial(self):
        last = self.lab.pairs[self.targets[-1]][-1].peer
        last.configure(lose_ack=True)
        with self.assertRaisesRegex(ValueError, "Incomplete · 4 writes · 0 outside"):
            self.lab.apply(self.targets, "down")
        self.assertEqual(last.snapshot()["writes"], 1)
        self.assertEqual(last.snapshot()["dropped"], 1)
        last.configure(disconnect_on_write=True)
        with self.assertRaisesRegex(ValueError, "Incomplete · 3 writes · 0 outside"):
            self.lab.apply(self.targets, "down")
        self.assertEqual(self.lab.status()[self.targets[-1]], ("Online", "Offline"))
        last.reboot()
        self.assertIn("objects", self.lab.inspect(4))
        self.assertEqual(self.writes(), [2, 2, 0, 2, 1] + [0] * 10)

    def test_detect_out_of_scope_writes_even_during_fault(self):
        other = self.lab.devices[-1].peer

        def simulate_interference(_pair, _state):
            from contextlib import closing

            from adamcontroller.protocol import Speaker

            with closing(Speaker(HOST, other.port)) as client:
                client.set_mute(True)
            raise ValueError("Concurrent change")

        with patch.object(Stereo, "set_mute", simulate_interference):
            with self.assertRaisesRegex(ValueError, "Isolation failed"):
                self.lab.apply(self.targets, "mute")

    def test_invalid_ids_and_unknown_models_excluded(self):
        for ids in ((), self.targets * 2, ("unknown",), (self.studio.rooms[0].id,)):
            with self.assertRaises(ValueError):
                self.lab.apply(ids, "mute")
        self.assertFalse(sum(self.writes()))
        self.studio.rooms[0].pairs[0].model = "Unknown"
        with patch("socket.socket", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                NetworkLab(self.studio.rooms)
            with self.assertRaisesRegex(ValueError, str(MAX_STUDIO_DEVICES)):
                NetworkLab(self.studio.rooms * 3)

    def test_stop_closes_all_sockets_and_blocks_later_commands(self):
        self.lab.close()
        for d in self.lab.devices:
            self.assertFalse(d.peer._worker.is_alive())
            self.assertEqual(d.peer._sock.fileno(), -1)
        with self.assertRaises(ValueError):
            self.lab.apply(self.targets, "mute")

    def test_explicit_cli_studio_mode(self):
        out = StringIO()
        with redirect_stdout(out):
            models = ["A7V", "A7V", "Sub8 PRO"] * 4
            self.assertEqual(cli.main(["lab", "--studio", *models, "--seconds", "1", "--json"]), 0)
        rows = json.loads(out.getvalue())
        self.assertEqual([r["model"] for r in rows], models)
        with redirect_stderr(StringIO()), patch("socket.socket", side_effect=AssertionError):
            self.assertEqual(cli.main(["lab", "--studio", *(["A4V"] * 33)]), 2)


class LabWidget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.studio = Studio()
        self.w = StudioLab(self.studio)
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.close)
        self.w.show()
        self.w.set_target(self.studio.groups[0].id, "Test group")
        self.w.start_button.click()
        self.app.processEvents()
        self.assertEqual(self.w.table.rowCount(), 15)

    def wait(self, predicate):
        until = time.monotonic() + 7
        while not predicate() and time.monotonic() < until:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(predicate())

    def test_selected_row_is_independent_from_write_target(self):
        w = self.w
        w.table.setCurrentCell(2, 0)
        self.assertFalse(w.fault.model().item(3).isEnabled())
        w.inspect_button.click()
        self.wait(lambda: w.job is None)
        self.assertIn("High-pass 100 Hz (Disabled)", w.note.text())
        w.buttons["down"].click()
        self.wait(lambda: w.job is None)
        self.assertIn("Verified 4 monitors", w.note.text())
        self.assertEqual(w.table.currentRow(), 2)
        self.assertEqual(w.table.item(2, 8).text(), "0")
        self.assertEqual(w.table.item(3, 8).text(), "1")
        self.assertEqual(w.table.item(1, 5).text(), "-9.0")
        w.inject.click()
        self.assertEqual(w.status()[self.studio.rooms[0].id], ("Offline",))
        w.reset.click()
        self.wait(lambda: w.job is None)
        self.assertEqual(w.status()[self.studio.rooms[0].id], ("Online",))
        w.set_target(None, "")
        self.assertFalse(w.buttons["down"].isEnabled())
        w.stop_button.click()
        self.assertEqual(w.status(), {})

    def test_switch_during_latency_stops_lab_and_never_redirects(self):
        w = self.w
        old = w.lab
        w.fault.setCurrentText("Delay replies 10 ms")
        w.inject.click()
        w.buttons["down"].click()
        self.assertFalse(w.buttons["up"].isEnabled())
        w.set_target(self.studio.rooms[3].id, "Other A7V")
        self.assertIsNone(w.job)
        self.assertEqual(w.status(), {})
        w.start_button.click()
        self.wait(lambda: all(d.peer._sock.fileno() == -1 for d in old.devices))
        self.assertTrue(all(d.peer.snapshot()["writes"] == 0 for d in old.devices[5:]))
        self.assertTrue(all(d.peer.snapshot()["writes"] == 0 for d in w.lab.devices))
        self.assertEqual(w.table.item(0, 3).text(), "—")
        self.assertEqual(w.table.item(9, 3).text(), "Yes")
