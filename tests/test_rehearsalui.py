"""Virtual controls and bounded replay without setup or device access."""

import os
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtWidgets import QApplication

from adamcontroller.autorehearsal import HA, MAX_EVENTS, MIDI, OSC
from adamcontroller.rehearsalui import RehearsalDialog
from adamcontroller.theme import STYLE
from tests.test_file_dialogs import luminance


class RehearsalUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        for target in (
            "socket.socket",
            "adamcontroller.midi._open_input",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.Speaker",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        self.d = RehearsalDialog()
        self.addCleanup(self.d.deleteLater)
        self.addCleanup(self.d.close)
        self.d.show()
        self.app.processEvents()

    def select(self, source, key):
        self.d.source.setCurrentText(source)
        self.d.control.setCurrentIndex(self.d.control.findData(key))

    def test_controls_and_duplicate_note(self):
        d = self.d
        for source, field in ((MIDI, d.value), (OSC, d.age), (HA, d.after)):
            self.select(source, "mute")
            for color in ("white", "#242426"):
                palette = field.palette()
                palette.setColor(QPalette.Base, QColor(color))
                field.setPalette(palette)
                field.setValue(field.maximum())
                self.app.processEvents()
                image = (
                    field.grab(field.lineEdit().geometry())
                    .toImage()
                    .convertToFormat(QImage.Format_RGBA8888)
                )
                rgb = np.frombuffer(image.constBits(), np.uint8).reshape(-1, 4)[:, :3]
                surface = QColor(*np.median(rgb, axis=0).astype(int).tolist())
                text = QColor(*rgb[rgb.sum(axis=1).argmax()].tolist())
                self.assertGreaterEqual((luminance(text) + 0.05) / (luminance(surface) + 0.05), 4.5)
        self.select(MIDI, "mute")
        d.press.click()
        d.press.click()
        self.assertIn("Held button", d.details.text())
        d.release.click()
        d.press.click()
        self.assertFalse(d.timeline[-1].muted)
        self.select(MIDI, "dial")
        self.assertTrue(d.dial.isVisible())
        d.dial.setValue(1)
        d.append.click()
        self.assertEqual(d.timeline[-1].left, -17)
        self.select(MIDI, "fader")
        self.assertTrue(d.fader.isVisible())
        d.fader.setValue(0)
        d.append.click()
        self.assertEqual(d.timeline[-1].left, -18)
        self.assertEqual(d.value.value(), 0)
        d.undo.click()
        self.assertEqual(d.timeline[-1].left, -17)
        d.reset.click()
        self.assertFalse(d.timeline)
        self.assertFalse(d.play.isEnabled())

    def test_collisions_inspection_and_expiry(self):
        d = self.d
        self.select(OSC, "step_up")
        d.append.click()
        self.assertIn("/adam/step", d.details.text())
        self.select(HA, "mute")
        d.after.setValue(0)
        d.append.click()
        self.assertTrue(d.timeline[0].conflict)
        self.assertIn("rest_command.adam_demo_mute", d.details.text())
        self.assertIn("Conflict", d.table.item(0, 3).text())
        self.assertEqual(d.timeline[-1].left, -18)
        d.age.setValue(500)
        d.append.click()
        self.assertIn("Expired", d.details.text())

    def test_examples_repeat_and_limit(self):
        d = self.d
        d.resize(570, 510)
        for i in range(d.scenarios.count()):
            d.scenarios.setCurrentIndex(i)
            d.sample.click()
            self.app.processEvents()
            original = d.timeline
            self.assertTrue(original)
            d.play.click()
            self.assertEqual(original, d.timeline)
            self.assertEqual(d.table.rowCount(), len(original))
            self.assertTrue(d.rect().contains(d.play.geometry()))
        self.assertIn("Rule Mute", d.timeline[0].outcome)
        d.events = [d.events[0]] * MAX_EVENTS
        d.replay()
        self.assertFalse(d.append.isEnabled())
        d.undo.click()
        self.assertTrue(d.append.isEnabled())
