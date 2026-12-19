"""Scope Studio requests to one target, even across duplicate A7V rooms."""

import json
import os
import re
import socket
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.automation import Gateway
from adamcontroller.homeassistant import home_assistant_yaml
from adamcontroller.midiprofiles import MappingEditor, encode_profile, example
from adamcontroller.studio import Studio
from adamcontroller.studioauto import StudioAutomation, studio_snapshot
from tests.test_automation import http_call

MASTER = "0a" * 24
MUTE = '{"action":"mute","value":true}'


def osc_string(text):
    return text.encode("ascii") + bytes(4 - len(text) % 4)


def packet(target, token, action, value):
    base = f"/adam/{target}" if target else "/adam"
    message = osc_string(base + "/" + action)
    message += osc_string(",si" if value is not None else ",s") + osc_string(token)
    return message + (struct.pack("!i", value) if value is not None else b"")


class StudioClients(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch.dict(os.environ, ADAM_CONTROLLER_TOKEN=MASTER))
        for name in ("adamcontroller.midi._open_input", "adamcontroller.session.Speaker"):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.studio = Studio()
        self.main, self.other = self.studio.rooms[0], self.studio.rooms[3]
        self.group = self.studio.groups[0]
        self.ui = StudioAutomation(self.studio)
        self.addCleanup(self.ui.close)
        self.ui.set_target(self.main.id, self.main.name)
        self.ui.resize(850, 405)
        self.ui.show()
        self.app.processEvents()
        self.primary = self.main.pairs[0]
        self.secondary = self.other.pairs[0]
        self.changes = []
        self.ui.changed.connect(lambda: self.changes.append(self.ui.target))

    def call(self, body=None, *, target=None, token=None):
        w = self.ui
        path = f"/v1/studio/{target or w.target}" + ("/status" if body is None else "/command")
        return http_call(w.http.port, token or w.gateway.token, body, path=path)

    def osc(self, action, value=None, *, target=None, token=None, silence=False):
        w = self.ui
        request = packet(
            target if target is not None else w.target, token or w.gateway.token, action, value
        )
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.settimeout(0.08 if silence else 2)
            client.connect(("127.0.0.1", w.osc.port))
            client.send(request)
            if silence:
                with self.assertRaises(TimeoutError):
                    client.recv(2048)
                return
            reply = client.recv(2048)
        base = f"/adam/{w.target}"
        if action == "status":
            self.assertTrue(reply.startswith(osc_string(base + "/state")))
            return reply
        expected = osc_string(base + "/result") + osc_string(",si") + osc_string(action)
        self.assertEqual(reply[:-4], expected)
        return struct.unpack("!i", reply[-4:])[0]

    def test_invalid_target_rejected_before_generation(self):
        for target in (None, False, 1, "a" * 31, "ABC" * 15, "\nkey: bad", "a" * 31 + "*"):
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    Gateway(target=target)
                with self.assertRaises(ValueError):
                    home_assistant_yaml(8766, target=target)

    def test_start_readonly_without_osc_and_reject_wrong_routes(self):
        w = self.ui
        self.assertFalse(w.allow.isChecked())
        self.assertFalse(w.enable_osc.isChecked())
        self.assertFalse(w.export.isEnabled())
        with socket.socket() as port:
            port.bind(("127.0.0.1", 0))
            w.port.setValue(port.getsockname()[1])
        w.toggle.click()
        self.assertIsNone(w.osc)
        self.assertEqual(w.badge.text(), "READ ONLY")
        code, data = self.call()
        self.assertEqual(code, 200)
        self.assertEqual(data["target_id"], self.main.id)
        self.assertEqual(data["pair_count"], 1)
        self.assertFalse(data["controls"])
        self.assertNotIn(self.main.name, json.dumps(data))
        self.assertEqual(self.call(MUTE)[0], 403)
        self.assertEqual(self.call(MUTE, target=self.other.id)[0], 404)
        self.assertEqual(http_call(w.http.port, w.gateway.token, MUTE)[0], 404)
        self.assertFalse(self.primary.muted)
        w.toggle.click()
        self.assertIsNone(w.gateway)
        self.assertFalse(w.timer.isActive())

    def test_duplicate_models_reject_stale_clients_even_with_static_secret(self):
        w = self.ui
        w.start(0, 0, True)
        first = w.gateway
        self.assertNotEqual(first.token, MASTER)
        self.assertEqual(self.call(MUTE)[0], 202)
        self.assertEqual(self.osc("step", -1), 409)
        w.set_target(self.other.id, self.other.name)
        self.assertIsNone(first.take())
        self.assertIsNone(w.gateway)
        self.assertIsNone(w.http)
        self.assertIsNone(w.osc)
        self.assertFalse(w.allow.isChecked())
        w.start(0, 0, True)
        self.assertNotEqual(w.gateway.token, first.token)
        self.assertEqual(self.call(MUTE, token=first.token)[0], 401)
        self.assertEqual(self.call(MUTE, token=MASTER)[0], 401)
        self.assertEqual(self.call(MUTE, target=self.main.id)[0], 404)
        self.osc("mute", 1, target=self.main.id, silence=True)
        self.osc("mute", 1, target="", silence=True)
        self.osc("mute", 1, token=first.token, silence=True)
        w.tick()
        self.assertFalse(self.primary.muted or self.secondary.muted)
        self.assertEqual(self.osc("mute", 1), 202)
        w.set_target(self.main.id, self.main.name)
        w.start(0, 0, True)
        self.assertEqual(first.token, w.gateway.token)
        self.assertFalse(self.changes)
        self.assertFalse(self.primary.muted or self.secondary.muted)

    def test_osc_to_group_readback_and_unselected_pair_unchanged(self):
        w = self.ui
        w.set_target(self.group.id, self.group.name)
        w.start(0, 0, True)
        desk = self.studio.rooms[1].pairs[0]
        self.studio.configure(desk.id, -16, -17, 0)
        w.tick()
        reply = self.osc("status")
        self.assertIn(osc_string(",sisNfiiif"), reply)
        self.assertIn(osc_string("mixed"), reply)
        self.assertEqual(self.call()[1]["pair_count"], 2)
        self.assertIsNone(self.call()[1]["left_db"])
        for action, value in (
            ("step", -1),
            ("step", 1),
            ("mute", 1),
            ("mute", 0),
            ("dim", 1),
            ("dim", 0),
        ):
            self.assertEqual(self.osc(action, value), 202)
            w.tick()
            data = self.call()[1]
            self.assertEqual(data["right_db"], self.primary.right / 2)
            self.assertEqual(data["muted"], self.primary.muted)
            self.assertEqual(data["dimmed"], self.primary.dimmed)
            self.assertEqual(desk.left - self.primary.left, 2)
            self.assertEqual(self.secondary.history, [])
        self.assertEqual(self.changes, [self.group.id] * 6)
        self.assertEqual(self.primary.left, -18)

    def test_rejected_group_ceiling_has_no_partial_side_effects(self):
        w = self.ui
        desk = self.studio.rooms[1].pairs[0]
        self.studio.configure(desk.id, -18, -17, -17)
        w.set_target(self.group.id, self.group.name)
        w.start(0, 0, True)
        self.assertEqual(self.osc("step", 1), 202)
        w.tick()
        self.assertEqual(self.call()[1]["right_db"], -8.5)
        self.assertFalse(self.changes)
        self.assertFalse(self.primary.history)
        self.assertIn("ceiling", w.notice.text())

    def test_aggregate_partial_status_and_unavailable_side(self):
        self.studio.apply(self.main.id, "mute", True)
        self.studio.configure(self.primary.id, -18, -19, 0)
        pairs = self.studio.targets(self.group.id)
        data = studio_snapshot(self.group.id, pairs)
        self.assertFalse(data["muted"])
        self.assertEqual(data["left_db"], -9.0)
        self.assertIsNone(data["right_db"])
        self.studio.apply(self.main.id, "dim", True)
        self.assertFalse(studio_snapshot(self.group.id, pairs)["dimmed"])

    def test_membership_change_discards_queued_command(self):
        w = self.ui
        w.start(0, controls=True)
        token = w.gateway.token
        self.assertEqual(self.call(MUTE)[0], 202)
        self.main.pairs, self.other.pairs = self.other.pairs, self.main.pairs
        w.tick()
        self.assertFalse(self.changes)
        self.assertIsNone(w.gateway)
        self.assertFalse(w.toggle.isEnabled())
        self.assertFalse(self.secondary.muted)
        with self.assertRaises(ValueError):
            w.start(0)
        w.set_target(self.main.id, self.main.name)
        w.start(0, controls=True)
        self.assertEqual(self.call(MUTE, token=token)[0], 401)

    def test_osc_port_conflict_unwinds_http(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as port:
            port.bind(("127.0.0.1", 0))
            with self.assertRaises(OSError):
                self.ui.start(0, port.getsockname()[1])
        self.assertIsNone(self.ui.gateway)
        self.assertIsNone(self.ui.http)
        self.assertFalse(self.ui.timer.isActive())

    def test_busy_port_feedback_edit_rollback_and_retry_without_target_change(self):
        w = self.ui
        width = w.width()
        w.enable_osc.setChecked(True)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.bind(("127.0.0.1", 0))
            osc_port = udp.getsockname()[1]
            w.osc_port.setValue(osc_port)
            with socket.socket() as tcp:
                tcp.bind(("127.0.0.1", 0))
                tcp.listen()
                port = tcp.getsockname()[1]
                w.port.setValue(port)
                w.toggle.click()
                self.assertEqual(w.badge.text(), "NOT STARTED")
                self.assertIn(f"HTTP port {port} is in use", w.address.text())
                self.assertIsNone(w.gateway)
                self.assertFalse(w.copy.isEnabled() or w.export.isEnabled())
                w.port.setValue(8765 if port != 8765 else 8766)
                self.assertEqual(w.badge.text(), "STOPPED")
                self.assertNotIn("Not started", w.address.text())
                w.port.setValue(port)
            w.toggle.click()
            self.app.processEvents()
            self.assertEqual(w.badge.text(), "NOT STARTED")
            self.assertIn(f"OSC port {osc_port} is in use", w.address.text())
            self.assertIn("HTTP is off", w.address.text())
            self.assertLessEqual(w.width(), width)
            self.assertLessEqual(
                w.address.heightForWidth(w.address.width()), w.address.height() + 1
            )
            self.assertIsNone(w.gateway)
            self.assertIsNone(w.http)
            self.assertIsNone(w.osc)
            self.assertFalse(w.timer.isActive())
            with socket.socket() as released:
                released.bind(("127.0.0.1", port))
        w.toggle.click()
        self.assertEqual(w.badge.text(), "READ ONLY")
        self.assertEqual((w.http.port, w.osc.port), (port, osc_port))
        self.assertIn(f"/v1/studio/{self.main.id}/status", w.address.text())
        self.assertIn("bearer token", w.notice.text())
        self.assertIn("Browser remote", w.notice.text())
        self.assertEqual(self.call(token="wrong")[0], 401)
        self.assertEqual(self.call()[1]["target_id"], self.main.id)
        self.assertFalse(self.changes)

    def test_export_target_scoped_ha_and_execute_commands(self):
        w = self.ui
        w.set_target(self.primary.id, "Pair A")
        w.start(0, controls=True)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "studio.yaml"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                w.export.click()
            package = path.read_text(encoding="utf-8")
        prefix = "adam_studio_" + self.primary.id
        self.assertEqual(package.count(f"unique_id: {prefix}_"), 11)
        for field in ("difference_db", "pair_known", "aging"):
            self.assertIn(f"unique_id: {prefix}_{field}", package)
        self.assertIn(f"value_json.get('target_id') == '{self.primary.id}'", package)
        self.assertEqual(package.count(f"!secret {prefix}_authorization"), 7)
        self.assertNotIn(w.gateway.token, package)
        self.assertNotIn(MASTER, package)
        self.assertNotIn(self.main.name, package)
        self.assertNotIn(prefix, home_assistant_yaml(8766, True, target=self.secondary.id))
        self.assertNotIn("rest_command:", home_assistant_yaml(8766, target=self.primary.id))
        commands = re.findall(
            r'url: "http://127.0.0.1:\d+([^"]+)".*?payload: \'([^\']+)\'', package, re.S
        )
        self.assertEqual(len(commands), 6)
        original = self.primary.current
        for url, request in commands:
            self.assertEqual(url, f"/v1/studio/{self.primary.id}/command")
            self.assertEqual(http_call(w.http.port, w.gateway.token, request, path=url)[0], 202)
            w.tick()
            self.assertFalse(self.secondary.history)
        self.assertEqual(self.changes, [self.primary.id] * 6)
        self.assertEqual(original, self.primary.current)

    def test_midi_import_and_switch_isolate_same_model(self):
        w = self.ui
        profile = example()
        profile.assign("mute", 0xBF, 119)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "profile.json"
            path.write_text(encode_profile(profile), encoding="utf-8")

            def edit(dialog):
                with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                    dialog.load.click()
                dialog.apply.click()
                return dialog.result()

            with patch.object(MappingEditor, "exec", edit):
                w.mapping.click()

        def select(key):
            for index in range(w.message.count()):
                if w.message.itemData(index) == key:
                    w.message.setCurrentIndex(index)
                    return True
            return False

        self.assertTrue(select((0xBF, 119, 127)))
        w.audition.click()
        self.assertTrue(self.primary.muted)
        w.set_target(self.other.id, self.other.name)
        w.audition.click()
        self.assertFalse(select((0xBF, 119, 127)))
        self.assertTrue(select((0xB0, 16, 1)))
        w.audition.click()
        self.assertEqual(self.secondary.left, -17)
        self.assertFalse(self.secondary.muted)
        self.assertEqual(self.primary.left, -18)
        w.set_target(self.main.id, self.main.name)
        self.assertTrue(select((0xBF, 119, 127)))
        self.assertFalse(select((0x90, 40, 127)))  # Sleep not available.
        self.assertEqual(self.changes, [self.main.id, self.other.id])

    def test_idle_frames_and_focus_stable_during_polling(self):
        w = self.ui
        w.start(0, 0)
        w.mapping.setFocus()
        QTest.qWait(100)
        image = w.grab().toImage()
        focus = w.focusWidget()
        for _ in range(10):
            self.assertEqual(self.call()[0], 200)
            self.assertIn(osc_string("demo"), self.osc("status"))
            QTest.qWait(25)
            self.assertEqual(image, w.grab().toImage())
            self.assertIs(focus, w.focusWidget())
