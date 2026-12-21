"""Exercise Studio recovery without opening listeners or reading operator data."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.studio import Studio
from adamcontroller.studiorecoveryui import RecoveryDialog
from adamcontroller.studiorooms import StudioDialog


class RecoveryUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for target in (
            "socket.socket",
            "adamcontroller.midi._open_input",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.Speaker",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "studio.json"
        self.copy = self.root / "new.json"
        self.owner = StudioDialog(path=self.path)
        self.addCleanup(self.owner.shutdown)
        self.addCleanup(self.owner.deleteLater)
        self.before = self.path.read_bytes()
        self.owner.mute.click()
        self.assertFalse(self.owner.dirty)

    def save_copy(self, panel):
        with patch.object(
            QFileDialog, "getSaveFileName", return_value=(str(self.copy), "")
        ) as choose:
            panel.save.click()
            self.assertEqual(choose.call_args.kwargs["options"], QFileDialog.DontConfirmOverwrite)
        self.assertEqual(self.copy.read_bytes(), self.before)
        self.assertTrue(panel.open.isEnabled())

    def test_preview_and_independent_copy_start_stopped(self):
        saved = self.path.read_bytes()
        inspected = []

        def exercise(dialog):
            if isinstance(dialog, RecoveryDialog):
                panel = dialog.panel
                panel.owner.resize(580, 460)
                panel.owner.show()
                self.app.processEvents()
                inspected.append(panel.diff.item(0, 0).text())
                self.save_copy(panel)
                panel.open.click()
                dialog.close()
            elif isinstance(dialog, StudioDialog):
                inspected.append(dialog.recovered)
                self.assertIsNone(dialog.automation.gateway)
                self.assertIsNone(dialog.lab.lab)
                self.assertFalse(dialog.automation.allow.isChecked())
                dialog.reduce.click()
            return 0

        with (
            patch.object(RecoveryDialog, "exec", exercise),
            patch.object(StudioDialog, "exec", exercise),
        ):
            self.owner.open_backups()
        self.assertEqual(inspected, ["Changed", True])
        self.assertEqual(self.path.read_bytes(), saved)
        self.assertEqual(Studio.load(self.copy).rooms[0].pairs[0].left, -19)
        panel = RecoveryDialog(self.owner).panel
        self.addCleanup(panel.owner.deleteLater)
        self.copy = self.root / "other.json"
        self.save_copy(panel)
        Studio().save(self.copy)
        with patch.object(StudioDialog, "exec") as unexpected:
            panel.launch()
        unexpected.assert_not_called()
        self.assertIn("Copy changed", panel.info.text())

    def test_damaged_or_missing_main_only_offers_recovery(self):
        self.owner.shutdown()
        for raw in (b"broken", None):
            if raw:
                self.path.write_bytes(raw)
            else:
                self.path.unlink()
            view = StudioDialog(path=self.path)
            try:
                self.assertIsNone(view.studio)
                self.assertFalse(hasattr(view, "automation"))
                self.assertTrue(view.recovery.save.isEnabled())
                if raw:
                    self.save_copy(view.recovery)
                    self.assertEqual(self.path.read_bytes(), raw)
                else:
                    with patch.object(
                        QFileDialog, "getSaveFileName", return_value=(str(self.path), "")
                    ):
                        view.recovery.save.click()
                    self.assertFalse(self.path.exists())
            finally:
                view.shutdown()
                view.close()
                view.deleteLater()

    def test_corrupt_selection_clears_preview_and_prevents_restore(self):
        dialog = RecoveryDialog(self.owner)
        self.addCleanup(dialog.deleteLater)
        panel = dialog.panel
        invalid = self.root / "bad.json"
        invalid.write_bytes(b"damaged")
        self.assertTrue(panel.save.isEnabled())
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(invalid), "")):
            panel.browse.click()
        self.assertEqual(panel.diff.rowCount(), 0)
        self.assertFalse(panel.save.isEnabled() or panel.open.isEnabled())
        self.assertIn("damaged", panel.info.text())

    def test_impossible_date_cannot_hide_an_older_backup(self):
        folder = self.root / "studio.json.backups"
        backup = next(folder.glob("*.json"))
        invalid = folder / ("99999999T999999999999Z-" + backup.name.split("-")[1])
        invalid.write_bytes(backup.read_bytes())
        dialog = RecoveryDialog(self.owner)
        self.addCleanup(dialog.deleteLater)
        panel = dialog.panel
        self.assertEqual(panel.history.count(), 2)
        self.assertEqual(panel.history.currentData(), str(backup))
        self.assertTrue(panel.save.isEnabled())
        self.assertTrue(invalid.is_file())
