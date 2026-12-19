"""Exercise device information without hardware, browser, user settings or system clipboard."""

import os
import sys
import tempfile
import unittest
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QWidget

from adamcontroller import __version__
from adamcontroller.deviceinfo import (
    CHANGE_LOG,
    DOWNLOADS,
    DeviceInfo,
    adam_control_version,
    redacted_text,
)
from adamcontroller.explorer import Snapshot
from adamcontroller.session import Result, Session


def reading(serial="EXAMPLE-0088"):
    return Snapshot(
        "192.0.2.4:49494",
        fields={
            "Model": "A7V",
            "Model version": "HW v1.5",
            "Name": "Studio monitor",
            "Serial": serial,
            "OCA version": "1",
            "Firmware components": "#20  2.3.4, #0  0.1.9999",
            "Voicing": "UNR",
            "Ext trim": "-3.0 dB",
            "Input": "XLR",
            "Sleep": "Awake",
            "Mute": "Off",
        },
    )


class Owner(QWidget):
    def __init__(self, path):
        super().__init__()
        self.settings = QSettings(str(path), QSettings.IniFormat)
        self.live = True
        self.addresses = ("192.0.2.4", "192.0.2.5")
        self.pair = tuple(SimpleNamespace(serial="EXAMPLE-" + n) for n in ("0088", "0099"))
        self.calls = []
        self.accepting = True

    def dispatch(self, action, index):
        self.calls.append((action, index))
        return self.accepting


class VendorVersionTests(unittest.TestCase):
    def test_windows_reads_exact_vendor_name_from_both_registry_views(self):
        entries = {
            "Controller": ("ADAM Controller", "9.9.9"),
            "Previous": ("ADAM Control Beta", "2.0.0"),
            "Vendor": ("ADAM Control", "1.0.2"),
            "Invalid": ("ADAM Control", "Unavailable"),
        }
        roots = set()

        def open_key(root, name, reserved, access):
            if root in ("user", "machine"):
                self.assertTrue(name.endswith("\\Uninstall"))
                roots.add((root, access))
                if root == "user":
                    raise PermissionError()
                return nullcontext("apps")
            if name == "denied":
                raise PermissionError()
            return nullcontext(entries[name])

        def value(app, key):
            self.assertIn(key, ("DisplayName", "DisplayVersion"))
            if key == "DisplayVersion":
                self.assertEqual(app[0], "ADAM Control")
            return app[int(key == "DisplayVersion")], 1

        registry = SimpleNamespace(
            HKEY_CURRENT_USER="user",
            HKEY_LOCAL_MACHINE="machine",
            KEY_WOW64_64KEY=2,
            KEY_WOW64_32KEY=4,
            KEY_READ=1,
            OpenKey=open_key,
            QueryInfoKey=lambda _: (len(entries) + 1, 0, 0),
            EnumKey=lambda _, i: ["denied", *entries][i],
            QueryValueEx=value,
        )
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, winreg=registry):
            self.assertEqual(adam_control_version(), "1.0.2")
            self.assertEqual(roots, {("user", 3), ("user", 5), ("machine", 3), ("machine", 5)})
            entries.pop("Vendor")
            self.assertEqual(adam_control_version(), "Not detected")

    def test_unsupported_platform_does_not_guess_the_vendor_version(self):
        for platform in ("darwin", "linux"):
            with patch.object(sys, "platform", platform):
                self.assertEqual(adam_control_version(), "Not checked")


class DeviceInfoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        vendor = patch("adamcontroller.deviceinfo.adam_control_version", return_value="1.0.2")
        vendor.start()
        self.addCleanup(vendor.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.owner = Owner(Path(self.temp.name) / "settings.ini")
        self.addCleanup(self.owner.deleteLater)

    def read(self):
        panel = DeviceInfo(self.owner)
        self.assertFalse(self.owner.calls)
        panel.start()
        panel.start()
        self.assertEqual(self.owner.calls, [("device_info", 0)])
        self.assertFalse(panel.target.isEnabled())
        panel.results(Result("device_info", inspect_token=panel.cancel, snapshot=reading()))
        return panel

    def test_bootloader_hardware_revision_and_build_are_separate(self):
        panel = self.read()
        values = {k: w.text() for k, w in panel.fields.items()}
        self.assertEqual(values["Model version"], "HW v1.5")
        self.assertEqual(values["Device revision"], "Not reported")
        self.assertEqual(values["Bootloader #0"], "0.1.9999")
        self.assertEqual(values["Other components"], "#20 2.3.4")
        self.assertEqual(values["Controller build"], __version__)
        self.assertEqual(values["ADAM Control app"], "1.0.2")
        self.assertEqual(values["Ext trim"], "-3.0 dB (stored)")
        self.assertEqual(values["Power"], "Awake")
        self.assertFalse(panel.entry.text())
        self.assertFalse(panel.save.isEnabled())
        self.assertFalse(self.owner.settings.allKeys())
        for raw in ("", "Empty list", "#10  1.0.0", "#0  invalid"):
            report = reading()
            report.fields["Firmware components"] = raw
            self.assertIn("Bootloader #0  Not reported", redacted_text(report))

    def test_reveal_never_changes_redacted_clipboard(self):
        panel = self.read()
        self.assertEqual(panel.fields["Serial"].text(), "••••0088")
        self.assertEqual(panel.fields["Endpoint"].text(), "Hidden")
        panel.reveal.click()
        self.assertEqual(panel.fields["Serial"].text(), "EXAMPLE-0088")
        self.assertEqual(panel.fields["Endpoint"].text(), "192.0.2.4:49494")
        panel.entry.setText("M4R2")
        panel.save.click()
        panel.report.fields["Device revision"] = "Studio monitor 192.0.2.4 EXAMPLE-0088"
        panel.report.notices.append("Private error")
        with patch("adamcontroller.deviceinfo.QApplication") as app:
            panel.copy.click()
            text = app.clipboard.return_value.setText.call_args.args[0]
        for private in ("0088", "192.0.2", "Studio monitor", "Private error", "M4R2"):
            self.assertNotIn(private, text)
        self.assertIn("Installed speaker firmware is unconfirmed.", text)
        self.assertIn("Bootloader #0  0.1.9999", text)
        self.assertIn("ADAM Control app  1.0.2", text)

    def test_application_lan_reading_is_separate_from_note_and_clears_on_refresh(self):
        self.owner.pair = self.owner.pair[:1]
        self.owner.sides = ("Right",)
        panel = self.read()
        self.assertEqual(panel.target.currentText(), "Right")
        self.assertIn("unavailable", panel.firmware_status.text())
        report = reading()
        report.fields["Application firmware"] = "2024-10-31 12:27:00"
        report.fields["Firmware ID"] = "0x12BEC6C0"
        panel.refresh.click()
        panel.results(Result("device_info", inspect_token=panel.cancel, snapshot=report))
        panel.entry.setText("Personal note")
        panel.save.click()
        self.assertIn("LAN", panel.firmware_status.text())
        self.assertEqual(panel.fields["Application firmware"].text(), "2024-10-31 12:27:00")
        self.assertEqual(panel.fields["Firmware ID"].text(), "0x12BEC6C0")
        text = redacted_text(report)
        self.assertIn("Application firmware  2024-10-31 12:27:00", text)
        self.assertIn("Firmware ID  0x12BEC6C0", text)
        self.assertIn("Bootloader #0  0.1.9999", text)
        for value in ("unconfirmed", "Personal note", "0088", "192.0.2"):
            self.assertNotIn(value, text)
        panel.refresh.click()
        self.assertEqual(panel.fields["Application firmware"].text(), "—")
        panel.results(Result("device_info", inspect_token=panel.cancel, snapshot=reading()))
        self.assertEqual(panel.fields["Firmware ID"].text(), "Not reported")
        self.assertIn("Personal note", panel.note.text())

    def test_note_is_local_dated_and_bound_to_verified_serial(self):
        panel = self.read()
        panel.entry.setText(" M4R2 ")
        panel.save.click()
        self.assertIn("User recorded", panel.note.text())
        self.assertIn(date.today().isoformat(), panel.note.text())
        self.assertIn("M4R2", panel.note.text())
        self.assertNotIn("EXAMPLE", str(self.owner.settings.allKeys()))
        self.assertEqual(self.owner.calls, [("device_info", 0)])
        panel.reveal.click()
        panel.target.setCurrentIndex(1)
        self.assertFalse(panel.reveal.isChecked())
        self.assertFalse(panel.copy.isEnabled())
        self.assertFalse(panel.entry.isEnabled())
        self.assertEqual(self.owner.calls[-1], ("device_info", 1))
        panel.results(
            Result("device_info", inspect_token=panel.cancel, snapshot=reading("EXAMPLE-0099"))
        )
        self.assertNotIn("M4R2", panel.note.text())
        panel.target.setCurrentIndex(0)
        panel.results(Result("device_info", inspect_token=panel.cancel, snapshot=reading()))
        self.assertIn("M4R2", panel.note.text())
        panel.remove.click()
        self.assertFalse(self.owner.settings.allKeys())

    def test_missing_or_changed_serial_cannot_receive_a_note(self):
        for serial in ("", "DIFFERENT", "123"):
            panel = DeviceInfo(self.owner)
            panel.start()
            panel.results(
                Result("device_info", inspect_token=panel.cancel, snapshot=reading(serial))
            )
            self.assertFalse(panel.entry.isEnabled())
            self.assertFalse(panel.remove.isEnabled())
            if serial:
                self.assertNotIn(serial, panel.fields["Serial"].text())

    def test_demo_snapshot_and_links_require_explicit_clicks(self):
        session = Session()
        self.addCleanup(session.close)
        self.owner.pair = session.execute("demo").channels
        self.owner.live = False
        self.owner.addresses = None
        with patch(
            "adamcontroller.deviceinfo.QDesktopServices.openUrl", return_value=True
        ) as launch:
            panel = DeviceInfo(self.owner)
            panel.start()
            panel.results(session.execute("device_info", (0, panel.cancel)))
            self.assertIn("Synthetic demo", panel.status.text())
            self.assertIn("simulated", panel.firmware_status.text())
            self.assertEqual(panel.fields["Application firmware"].text(), "2025-06-18 09:30:00")
            self.assertEqual(panel.fields["Firmware ID"].text(), "0x15A49780")
            self.assertFalse(panel.entry.isEnabled())
            self.assertEqual(panel.fields["Bootloader #0"].text(), "Not reported")
            launch.assert_not_called()
            panel.downloads.click()
            panel.changes.click()
            self.assertEqual(
                [c.args[0].toString() for c in launch.call_args_list], [DOWNLOADS, CHANGE_LOG]
            )

    def test_failure_busy_and_close_cannot_reuse_a_previous_snapshot(self):
        self.owner.pair = self.owner.pair[:1]
        panel = self.read()
        self.assertEqual(panel.target.count(), 1)
        panel.refresh.click()
        panel.results(
            Result("device_info", inspect_token=panel.cancel, error="Disconnected from 192.0.2.4")
        )
        self.assertFalse(panel.copy.isEnabled())
        self.assertNotIn("192.0.2", panel.status.text())
        self.owner.accepting = False
        panel.refresh.click()
        self.assertTrue(panel.refresh.isEnabled())
        self.assertIn("busy", panel.status.text())
        self.owner.accepting = True
        panel.refresh.click()
        panel.reject()
        self.assertTrue(panel.cancel.is_set())
        panel.results(Result("device_info", inspect_token=panel.cancel, snapshot=reading()))
        self.assertIsNone(panel.report)
