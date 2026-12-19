"""Private recovery isolation and failure cases with no hardware or audio I/O."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from struct import pack
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from adamcontroller import pairreview as pr
from adamcontroller.history import History
from adamcontroller.pairreviewui import PairReviewDialog
from adamcontroller.session import Session
from tests.test_backplate import FixtureMonitor


class Monitor(FixtureMonitor):
    def __init__(self, identity):
        super().__init__(identity)
        self.mode = "Ext"
        self.values["brightness"] = 255
        self.responses[(pr.APPLICATION_OBJECT, *pr.APPLICATION_METHOD)] = (
            4,
            pack("!IIII", 0x80000000, 1, 0x12BEC6C0, 4),
        )
        self.responses[(3, 3, 1)] = (1, pack("!HIIIH", 1, 0, 1, 9999, 0))
        self.set_level = Mock(wraps=self.set_level)


class PairReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "private.json"
        self.history = History(self.root / "history.sqlite3")
        self.left, self.right = Monitor("PRIVATE-A"), Monitor("PRIVATE-B")
        no_network = patch("socket.socket", side_effect=AssertionError)
        no_network.start()
        self.addCleanup(no_network.stop)
        self.connect()

    def connect(self, devices=None):
        if hasattr(self, "session"):
            self.session.close()
        self.session = Session(history=self.history)
        self.addCleanup(self.session.close)
        devices = devices or [self.left, self.right]
        with patch("adamcontroller.session.Speaker", side_effect=devices):
            result = self.session.execute(
                "connect" if len(devices) == 2 else "connect_single",
                ["192.0.2.1", "192.0.2.2"][: len(devices)],
            )
        self.store = self.session.review_store
        self.binding = self.store.binding
        return result

    def capture(self):
        result = self.session.execute("pair_review")
        self.assertFalse(result.error)
        self.assertFalse(result.enabled)
        return self.binding.snapshot(
            result.review.readings,
            result.review.created,
            ["12 o'clock", ""][: len(result.channels)],
        )

    def test_private_roundtrip_firmware_and_independent_recovery(self):
        self.session.execute("enable")
        original = self.capture()
        self.assertFalse(self.session.enabled)
        side = original["readings"][0]
        self.assertEqual(side["application"], "0x12BEC6C0")
        self.assertEqual(side["bootloader"], "0.1.9999")
        self.assertEqual(side["knob"], "12 o'clock")
        self.assertEqual(side["brightness"], 255)
        self.assertEqual(set(side), set(pr.FIELDS))
        self.store.set_baseline(original)
        self.binding.export(self.path, original)
        with self.assertRaises(FileExistsError):
            self.binding.export(self.path, original)
        self.assertNotIn("PRIVATE", self.path.read_text())
        self.assertNotIn("192.0.2", self.path.read_text())
        self.assertEqual(self.binding.load(self.path), original)
        self.connect()
        self.assertEqual(self.store.baseline(), original)
        self.right.values["brightness"] = 128
        self.right._mute = True
        now = self.capture()["readings"]
        self.assertEqual(now[0], side)
        self.assertEqual(
            {k for k in pr.FIELDS if now[1][k] != original["readings"][1][k]},
            {"brightness", "mute"},
        )
        self.assertFalse(self.left.writes or self.right.writes)
        self.assertFalse(self.store.actions())

    def test_replaced_identical_model_reordered_pair_single_and_demo_rejected(self):
        doc = self.capture()
        self.store.set_baseline(doc)
        self.binding.export(self.path, doc)
        for assignment in ([Monitor("OTHER"), self.right], [self.right, self.left], [self.right]):
            self.connect(assignment)
            self.assertIsNone(self.store.baseline())
            with self.assertRaises(ValueError):
                self.binding.load(self.path)
        self.session.execute("demo")
        demo = self.session.execute("pair_review").review
        self.assertEqual(demo.store.binding.scope, "Demo")
        with self.assertRaises(ValueError):
            demo.store.binding.load(self.path)
        self.assertEqual(pr.difference("bootloader", None, None), "Unknown")
        self.assertEqual(pr.difference("knob", "", ""), "Manual")

    def test_validation_and_size_cap(self):
        doc = self.capture()
        for key, value in (
            ("brightness", 256),
            ("brightness", False),
            ("model", "A4V"),
            ("knob", "x" * 33),
            ("sleep", 0),
            ("application", "wrong"),
            ("bootloader", "one"),
        ):
            invalid = json.loads(json.dumps(doc))
            invalid["readings"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.binding.validate(invalid)
        self.binding.export(self.path, doc)
        original = self.path.read_bytes()
        for raw in (original.replace(b"255", b"244"), b'{"data":1,"data":2}', b"[" * 9000):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.binding.load(self.path)
        limited = original.ljust(16384, b" ")
        self.path.write_bytes(limited)
        self.assertEqual(doc, self.binding.load(self.path))
        self.path.write_bytes(limited + b" ")
        with self.assertRaises(ValueError):
            self.binding.load(self.path)

    def test_partial_read_cannot_replace_baseline(self):
        doc = self.capture()
        self.store.set_baseline(doc)
        self.left.serial = "replacement"
        result = self.session.execute("pair_review")
        self.assertTrue(result.error)
        self.assertIsNone(result.channels)
        self.assertIsNone(result.review.readings[0])
        self.assertEqual(result.review.readings[1], doc["readings"][1])
        with self.assertRaises(ValueError):
            self.binding.snapshot(result.review.readings, result.review.created, ["", ""])
        self.assertEqual(self.store.baseline(), doc)

    def test_missing_firmware_and_stale_panel(self):
        self.right.responses[(3, 3, 1)] = TimeoutError()
        self.right.responses[(pr.APPLICATION_OBJECT, *pr.APPLICATION_METHOD)] = (1, b"")
        side = self.capture()["readings"][1]
        self.assertIsNone(side["bootloader"])
        self.assertIsNone(side["application"])
        with patch(
            "adamcontroller.pairreview.backplate.read",
            side_effect=[
                self.left.values,
                dict(self.left.values, brightness=2),
                self.right.values,
                self.right.values,
            ],
        ):
            result = self.session.execute("pair_review")
        self.assertEqual(result.review.errors, ("Left",))
        self.assertIsNone(result.review.readings[0])
        self.assertFalse(self.left.writes or self.right.writes)

    def test_changed_channel_blocks_panel_write_before_dispatch(self):
        self.session.execute("enable")
        for key, val in [("_input", "RCA"), ("_mute", True), ("_level", -7), ("_sleep", True)]:
            panel = self.session.execute("panel_read", 1).panel
            with patch.object(self.right, key, val), self.assertRaises(ValueError):
                self.session.execute("panel_apply", (1, panel, {"brightness": 1}))
        self.assertEqual(self.right.writes, [])
        self.assertFalse(self.store.actions())

    def test_journal_persists_partial_action_without_replay(self):
        self.session.execute("enable")
        self.right.set_level.side_effect = TimeoutError("lost acknowledgement")
        with self.assertRaises(RuntimeError):
            self.session.execute("step", -1)
        self.assertIn("Unconfirmed", self.connect().history_warning)
        (action,) = self.store.actions()
        self.assertFalse(action["finished"])
        self.assertIn("Verified", action["sides"][0])
        self.assertIn("Requested", action["sides"][1])
        self.capture()
        self.store.mark_reviewed(action)
        with self.assertRaises(ValueError):
            self.store.mark_reviewed(action)
        self.assertFalse(self.connect().history_warning)
        self.assertTrue(self.store.actions()[0]["reviewed"])
        self.assertFalse(self.store.actions()[0]["finished"])
        self.left.set_level.assert_called_once()
        self.right.set_level.assert_called_once()

    def test_lost_confirmation_after_ack_remains_uncertain(self):
        self.session.execute("enable")
        with patch.object(self.right, "level", side_effect=[-6, -6, TimeoutError()]):
            with self.assertRaises(RuntimeError):
                self.session.execute("step", -1)
        (action,) = self.store.actions()
        self.assertIn("Acknowledged", action["sides"][1])
        self.assertFalse(action["finished"])
        self.assertEqual(self.capture()["readings"][1]["level"], -7)
        self.right.set_level.assert_called_once()

    def test_interrupted_after_left_keeps_both_original_trims_on_restart(self):
        class StopWorker(BaseException):
            pass

        original = pr.Operation.mark

        def interrupt(operation, side, name, value, stage):
            original(operation, side, name, value, stage)
            if side == 0 and stage == "Verified":
                raise StopWorker

        self.session.execute("enable")
        with patch.object(pr.Operation, "mark", interrupt), self.assertRaises(StopWorker):
            self.session.execute("step", -1)
        self.assertIn("Unconfirmed", self.connect().history_warning)
        snap = self.capture()
        self.assertEqual([r["level"] for r in snap["readings"]], [-7, -6])
        (record,) = self.store.actions()
        self.assertIn("-3.0 dB → -3.5 dB", record["sides"][0])
        self.assertIn("No request · -3.0 dB", record["sides"][1])
        self.right.set_level.assert_not_called()
        self.left.set_level.assert_called_once()

    def test_identity_verified_after_journal_before_actual_write(self):
        original = pr.Operation.mark

        def replace(operation, side, name, value, stage):
            original(operation, side, name, value, stage)
            if side == 0 and stage == "Requested":
                self.left.serial = "REPLACEMENT"

        self.session.execute("enable")
        with patch.object(pr.Operation, "mark", replace), self.assertRaises(RuntimeError):
            self.session.execute("step", 1)
        self.left.set_level.assert_not_called()
        self.right.set_level.assert_not_called()

    def test_journal_bounded_and_unfinished_work_retained(self):
        lost = pr.Operation(self.store, "step")
        lost.mark(0, "level", -7, "Requested")
        for _ in range(33):
            other = pr.Operation(self.store, "trim_channel")
            other.mark(1, "level", -6, "Verified")
            other.finish()
        log = self.store.actions()
        self.assertEqual(len(log), 33)
        self.assertEqual(log[0], lost.doc)
        self.assertEqual(log[1], other.doc)

    def test_mid_journal_adjustment_never_turns_attenuation_into_boost(self):
        original = pr.Operation.mark
        for action, value in (("step", -1), ("trim_channel", (0, -1)), ("set_dim", True)):
            with self.subTest(action=action):
                self.left._level = -6
                self.session.execute("enable")

                def intervene(operation, side, name, target, stage):
                    original(operation, side, name, target, stage)
                    if side == 0 and stage == "Requested":
                        self.left._level = -35

                with patch.object(pr.Operation, "mark", intervene), self.assertRaises(RuntimeError):
                    self.session.execute(action, value)
                self.assertEqual(self.left.level(), -35)
                self.left.set_level.assert_not_called()
                self.right.set_level.assert_not_called()

    def test_rollback_rechecks_after_journal_and_leaves_external_trim_alone(self):
        self.session.execute("enable")
        original = pr.Operation.mark
        self.right.set_level.side_effect = TimeoutError("no ACK")

        def intervene(operation, side, name, target, stage):
            original(operation, side, name, target, stage)
            if side == 0 and stage == "Requested" and target == -6:
                self.left._level = -18

        with patch.object(pr.Operation, "mark", intervene), self.assertRaises(RuntimeError):
            self.session.execute("step", 1)
        self.assertEqual(self.left.level(), -18)
        self.left.set_level.assert_called_once_with(-5)
        self.right.set_level.assert_called_once_with(-5)

    def test_new_voicing_or_sleep_invalidates_trim_after_journal(self):
        original = pr.Operation.mark
        self.session.execute("enable")
        for field, value in (("mode", "Pure"), ("_sleep", True)):
            with (
                self.subTest(field=field),
                patch.object(self.left, field, getattr(self.left, field)),
            ):

                def intervene(operation, side, name, target, stage):
                    original(operation, side, name, target, stage)
                    if side == 0 and stage == "Requested":
                        setattr(self.left, field, value)

                with patch.object(pr.Operation, "mark", intervene), self.assertRaises(RuntimeError):
                    self.session.execute("trim_channel", (0, -1))
                self.left.set_level.assert_not_called()

    def test_unresolved_capacity_does_not_evict_unreviewed_operations(self):
        for _ in range(32):
            pr.Operation(self.store, "step").mark(0, "level", -7, "Requested")
        original = self.store.actions()
        self.assertEqual(len(original), 32)
        self.session.execute("enable")
        result = self.session.execute("set_mute", True)
        self.assertIn("full", result.history_warning)
        self.assertTrue(self.left.mute() and self.right.mute())
        self.assertEqual(self.store.actions(), original)
        self.store.mark_reviewed(original[0])
        self.assertFalse(self.session.execute("set_mute", False).history_warning)

    def test_unsupported_trim_and_missing_components_never_match(self):
        self.left._level = -110
        self.left.responses[(3, 3, 1)] = (1, pack("!H", 0))
        self.left.responses[(pr.APPLICATION_OBJECT, *pr.APPLICATION_METHOD)] = TimeoutError()
        saved = self.capture()["readings"][0]
        for key in ("level", "application", "bootloader"):
            self.assertIsNone(saved[key])
            self.assertEqual(pr.difference(key, saved[key], saved[key]), "Unknown")

    def test_verified_edit_and_recovery_and_damage(self):
        self.session.execute("enable")
        self.session.execute("set_brightness", 128)
        (action,) = self.store.actions()
        self.assertTrue(action["finished"])
        self.assertTrue(all("Verified" in s and "128" in s for s in action["sides"]))
        self.session.execute("set_brightness", 255)
        self.assertEqual(len(self.store.actions()), 2)
        with self.store.database() as db:
            db.execute("UPDATE operations SET data='{}'")
        self.assertIn("journal", self.store.notice())
        self.assertEqual(self.capture()["readings"][0]["brightness"], 255)

    def test_journal_disk_failure_does_not_suppress_muting_or_duplicate(self):
        self.session.execute("enable")
        with patch.object(self.store, "database", side_effect=OSError):
            result = self.session.execute("set_mute", True)
        self.assertTrue(self.left.mute() and self.right.mute())
        self.assertIn("Journal unavailable", result.history_warning)

    def dialog(self):
        owner = QDialog()
        self.addCleanup(owner.close)
        owner.live = True
        owner.pair = self.session.stereo.read()
        owner.sides = self.session.stereo.sides

        def respond(action):
            self.assertEqual(action, "pair_review")
            widget.results(self.session.execute(action))
            return True

        owner.dispatch = respond
        widget = PairReviewDialog(owner)
        self.addCleanup(widget.close)
        widget.resize(680, 490)
        widget.show()
        widget.start()
        self.app.processEvents()
        return widget

    def test_dialog_comparison_and_incomplete_recovery(self):
        widget = self.dialog()
        self.assertLessEqual(widget.minimumSizeHint().width(), 680)
        # Reproduce the wide button metrics of the Windows offline font fallback.
        actions = (widget.adopt, widget.save, widget.open_file, widget.reset)
        for action in actions:
            action.setMinimumWidth(max(200, action.sizeHint().width()))
        self.app.processEvents()
        self.assertEqual(widget.width(), 680)
        for index, action in enumerate(actions):
            self.assertTrue(action.parentWidget().rect().contains(action.geometry()))
            self.assertGreaterEqual(action.width(), action.sizeHint().width())
            for other in actions[:index]:
                self.assertFalse(action.geometry().intersects(other.geometry()))
        widget.knobs[0].setText("noon")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            widget.adopt.click()
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.path), "")):
            widget.save.click()
        self.assertTrue(self.path.is_file())
        self.right.values["brightness"] = 1
        widget.refresh.click()
        widget.targets.button(1).click()
        widget.changed.setChecked(True)
        self.assertEqual(widget.grid.item(0, 0).text(), "Front brightness")
        self.assertEqual(widget.grid.item(0, 3).text(), "Changed")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")):
            widget.open_file.click()
            self.assertIsNotNone(widget.external)
            widget.reset.click()
            self.assertIsNone(widget.external)
        self.left.serial = "new"
        widget.refresh.click()
        self.assertFalse(widget.save.isEnabled())
        self.assertFalse(widget.adopt.isEnabled())
        self.assertIn("Unavailable", widget.status.text())
        self.assertFalse(self.left.writes or self.right.writes)

    def test_dialog_single_target_and_review_reminder(self):
        self.connect([self.right])
        self.session.execute("enable")
        self.right.set_level.side_effect = TimeoutError()
        with self.assertRaises(RuntimeError):
            self.session.execute("step", -1)
        widget = self.dialog()
        widget.tabs.setCurrentIndex(1)
        self.assertTrue(widget.review.isEnabled())
        self.assertFalse(widget.adopt.isEnabled())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            widget.review.click()
        self.assertTrue(self.store.actions()[0]["reviewed"])
        self.assertFalse(widget.review.isEnabled())
        self.assertTrue(widget.adopt.isEnabled())
        self.assertEqual(widget.log.columnCount(), 4)

    def test_unreadable_journal_blocks_setting_a_new_baseline(self):
        with patch.object(pr.Store, "actions", side_effect=ValueError("Corrupt journal")):
            widget = self.dialog()
        self.assertFalse(widget.adopt.isEnabled())
        self.assertTrue(widget.save.isEnabled())
        widget.start()
        self.assertTrue(widget.adopt.isEnabled())
