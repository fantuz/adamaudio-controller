"""Exercise the real worker, snapshot, GUI and export paths without fetching LAN data."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from struct import pack
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.diagnostics import Diagnostics
from adamcontroller.explorer import Request, Snapshot, inspect_monitor
from adamcontroller.protocol import StatusError
from adamcontroller.sample import Sample, _class, _text
from adamcontroller.session import Result, Session, VirtualSpeaker
from adamcontroller.window import Controller


class MockDevice(Sample):
    ip = "192.0.2.30"
    port = 49494

    def __init__(self, *args):
        super().__init__(VirtualSpeaker("ID-ONLY", -6))

    def _call(self, ono, level, index, arg=b""):
        if (ono, level, index) == (1, 3, 6):
            return 1, _text("ADAM Audio") + _text("A7V") + _text("Example")
        return super()._call(ono, level, index, arg)

    def close(self):
        pass


class SnapshotTests(unittest.TestCase):
    def test_demo_includes_live_panel_values(self):
        monitor = MockDevice()
        monitor.monitor.panel.update(delay=42, brightness=24, alternate=1, rear_leds=0, bass=-2)
        fields = inspect_monitor(monitor).fields
        self.assertEqual(fields["Bass"], "Step -2")
        self.assertEqual(fields["Delay"], "42 (raw, 0 to 100)")
        self.assertEqual(fields["Front brightness"], "24 (raw, 0 to 255)")
        self.assertEqual(fields["Rear LEDs"], "0 (raw, 0 to 1)")
        self.assertEqual(fields["Alternate colours"], "1 (raw, 0 to 1)")

    def test_confirmed_controls_only_and_raw_limits(self):
        class Controls(MockDevice):
            members = {
                0x03030079: ("1.1.1.4", "  Front LED Brightness"),
                0x0303007A: ("1.1.1.4", "Unrelated switch"),
                0x0303007B: ("1.1.1.1.6", "Front LED alternative colours"),
                0x03010063: ("1.1.1.1.6", "Delay"),
                0x0304006B: ("1.1.1.1.6", "Speaker Group"),
            }
            attempts = 0

            def _call(self, ono, level, index, arg=b""):
                if (ono, level, index) == (1, 3, 4):
                    self.attempts += 1
                    if self.attempts == 1:
                        raise TimeoutError()
                if (ono, level, index) == (100, 3, 6):
                    return 1, pack("!H", len(self.members)) + b"".join(
                        pack("!I", key) + _class(cid) + pack("!I", 100)
                        for key, (cid, _) in self.members.items()
                    )
                if (ono, level, index) == (0x01010002, 5, 1):
                    return 3, pack("!bbb", -6, -120, 24)
                if ono in self.members:
                    if (level, index) == (1, 5):
                        return 1, _text(self.members[ono][1])
                    if (ono, level, index) == (0x03030079, 4, 1):
                        return 3, pack("!HHH", 110, 0, 255)
                    if (ono, level, index) == (0x03010063, 5, 1):
                        return 1, pack("!B", 30)
                    if (ono, level, index) == (0x0304006B, 5, 1):
                        return 3, pack("!BBB", 20, 0, 10)
                    raise AssertionError("Unexpected read")
                return super()._call(ono, level, index, arg)

        report = inspect_monitor(Controls())
        self.assertEqual(report.fields["Name"], "Demo Y")
        self.assertEqual(report.fields["Ext trim"], "-3.0 dB")
        self.assertEqual(report.export()["raw_limits"]["Ext trim"], [-120, 24])
        self.assertEqual(report.fields["Front brightness"], "110 (raw, 0 to 255)")
        self.assertEqual(report.fields["Delay"], "30 (raw)")
        self.assertNotIn("Rear LEDs", report.fields)
        self.assertNotIn("Alternate colours", report.fields)
        self.assertNotIn("Speaker group", report.fields)
        self.assertTrue(
            any(q.getter == "Speaker group" and q.result == "Undecoded" for q in report.requests)
        )

    def test_last_trim_is_channel_specific(self):
        session = Session()
        session.execute("demo")
        session.execute("step", -2)
        a = session.execute("inspect", (0, None)).snapshot
        b = session.execute("inspect", (1, None)).snapshot
        self.assertEqual(a.last_trim["requested_db"], -10.0)
        self.assertEqual(a.last_trim["readback_db"], -10.0)
        self.assertEqual(b.last_trim["requested_db"], -9.5)
        self.assertEqual(b.last_trim["status"], "Matched")
        self.assertTrue(b.simulated)
        self.assertIsNone(b.latency)
        self.assertEqual(a.fields["Ext trim"], "-10.0 dB")

    def test_independent_single_monitor(self):
        session = Session()
        session.execute("demo")
        with patch("adamcontroller.session.Speaker", MockDevice):
            report = session.execute("inspect", ("192.0.2.30", None)).snapshot
        self.assertFalse(report.simulated)
        self.assertIsNotNone(report.latency)
        self.assertEqual(report.fields["Ext trim"], "-3.0 dB")
        self.assertIsNone(report.last_trim)
        self.assertFalse(session.live)

    def test_timeout_and_unknown_wire_format(self):
        class Odd(MockDevice):
            def _call(self, ono, level, index, arg=b""):
                if ono == 0x01010002:
                    return 1, b"\x00\x01"
                if ono == 0x02010015:
                    raise TimeoutError("test")
                return super()._call(ono, level, index, arg)

        data = inspect_monitor(Odd())
        results = {q.getter: q for q in data.requests}
        self.assertEqual(results["Ext trim"].result, "Undecoded")
        self.assertEqual(results["Ext trim"].bytes_received, 2)
        self.assertEqual(results["Mute"].result, "Timeout")
        self.assertEqual(results["Firmware components"].status_code, 8)
        self.assertEqual(results["Firmware components"].result, "Unsupported")
        self.assertNotIn("Ext trim", data.fields)
        self.assertNotIn("Mute", data.fields)
        self.assertEqual(data.fields["Input"], "XLR")

    def test_cancel_and_budget(self):
        stop = Event()
        stop.set()
        device = MockDevice()
        with patch.object(device, "_call") as read:
            report = inspect_monitor(device, stop)
            read.assert_not_called()
            self.assertIn("cancelled", report.notices[0])
        with patch("adamcontroller.explorer.MAX_REQUESTS", 5):
            report = inspect_monitor(device)
            self.assertEqual(len(report.requests), 5)
            self.assertIn("budget", report.notices[0])

    def test_redaction_hides_identifiers_and_trace_data(self):
        report = inspect_monitor(MockDevice())
        public = json.dumps(report.export())
        for value in ("ID-ONLY", "192.0.2.30", "Demo Y", "Example input meter", "response_hex"):
            self.assertNotIn(value, public)
            self.assertIn(value, json.dumps(report.export(private=True)))
        self.assertIn("OCA 8", public)
        self.assertIn("RMS", public)
        self.assertEqual(report.fields["Serial"], "ID-ONLY")

    def test_recursive_fallback_tracks_parent_and_stops_cycles(self):
        def block(ono):
            return pack("!HI", 1, ono) + _class("1.1.3")

        class Blocks(MockDevice):
            def _call(self, ono, level, index, arg=b""):
                if ono == 100 and (level, index) == (3, 6):
                    raise StatusError(14)
                if (level, index) == (3, 5):
                    return 1, block({100: 201, 201: 202, 202: 201}[ono])
                if (level, index) == (1, 5):
                    return 1, _text("Sub")
                return super()._call(ono, level, index, arg)

        report = inspect_monitor(Blocks())
        self.assertEqual(report.enumeration, "By block")
        self.assertEqual([(n.ono, n.parent) for n in report.objects], [(201, 100), (202, 201)])

    def test_no_sensor_queries_for_reserved_object(self):
        class WrongID(MockDevice):
            def _call(self, ono, level, index, arg=b""):
                if (ono, level, index) == (100, 3, 6):
                    return 1, pack("!HI", 1, 2) + _class("1.1.2.2.1") + pack("!I", 100)
                if ono == 2:
                    raise AssertionError("Must not reinterpret a manager as a meter")
                return super()._call(ono, level, index, arg)

        report = inspect_monitor(WrongID())
        self.assertEqual(report.objects[0].ono, 2)
        self.assertFalse(report.objects[0].reading)


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "report.json"
        self.w = Controller(
            smoke=True, settings=QSettings(tmp.name + "/ui.ini", QSettings.IniFormat)
        )
        self.addCleanup(self.w.close)
        self.wait()
        self.d = self.w.explorer = Diagnostics(self.w)
        self.addCleanup(self.d.close)

    def wait(self):
        deadline = time.monotonic() + 4
        while self.w.busy and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.003)
        self.assertFalse(self.w.busy)

    def test_demo_no_lan_and_export(self):
        with patch("socket.socket", side_effect=AssertionError):
            self.d.start()
            self.wait()
        self.assertTrue(self.d.report.simulated)
        self.assertEqual(self.d.sensors.rowCount(), 3)
        self.d.tabs.setCurrentIndex(1)
        self.d.filter.setText("temperature")
        rows = [i for i in range(self.d.objects.rowCount()) if not self.d.objects.isRowHidden(i)]
        self.assertEqual(len(rows), 1)
        self.d.tabs.setCurrentIndex(3)
        self.d.log.setCurrentCell(0, 0)
        self.assertIn("Name", self.d.detail.text())
        with patch(
            "adamcontroller.diagnostics.QFileDialog.getSaveFileName",
            return_value=(str(self.path), ""),
        ):
            self.d.export()
        self.assertTrue(json.loads(self.path.read_text(encoding="utf-8"))["redacted"])
        self.d.target.setCurrentIndex(1)
        self.assertIsNone(self.d.report)
        self.assertFalse(self.d.save.isEnabled())

    def test_controller_cannot_write_while_exploring(self):
        self.assertFalse(self.w.dispatch("set_mute", True))
        self.w.control("set_level", 0)
        self.w.shortcut("sleep")
        self.assertFalse(self.w.busy)
        self.assertIsNone(self.w.pending)
        self.assertFalse(self.w.pair[0].sleep)

    def test_request_detail_byte_counts(self):
        self.d.report = Snapshot("Simulation", simulated=True)
        for size, suffix in ((None, ""), (0, "  ·  0 bytes"), (2, "  ·  2 bytes")):
            with self.subTest(size=size):
                request = Request(501, "4.1", "Setting", "OK", detail="Value", bytes_received=size)
                self.d.report.requests = [request]
                self.d.request_detail(0)
                self.assertEqual(self.d.detail.text(), "501  ·  Setting  ·  Value" + suffix)

    def test_sub8_shape_reply_is_one_byte(self):
        with patch("socket.socket", side_effect=AssertionError("Unexpected LAN access")):
            self.d.target.setCurrentIndex(2)
            self.d.read.click()
            self.wait()
        self.d.tabs.setCurrentWidget(self.d.log)
        row = next(
            i for i, q in enumerate(self.d.report.requests) if q.ono == 506 and q.getter == "Shape"
        )
        self.d.log.setCurrentCell(row, 0)
        self.assertEqual(self.d.detail.text(), "506  ·  Shape  ·  Linkwitz-Riley  ·  1 byte  ·  04")

    def test_sub_demo_and_firmware_tab_never_open_network_automatically(self):
        with (
            patch("socket.socket", side_effect=AssertionError),
            patch(
                "adamcontroller.diagnostics.QDesktopServices.openUrl", return_value=True
            ) as launch,
        ):
            self.d.target.setCurrentIndex(2)
            self.d.read.click()
            self.wait()
            self.assertTrue(self.d.report.simulated)
            self.assertEqual(self.d.metrics[0].text(), "Sub8 PRO")
            self.assertEqual(self.d.controls.rowCount(), 9)
            self.assertEqual(self.d.controls.item(1, 1).text(), "Non-inverted")
            self.d.tabs.setCurrentIndex(4)
            self.assertIn("synthetic", self.d.comparison.text())
            launch.assert_not_called()
            self.d.downloads.click()
            self.d.changes.click()
            self.assertEqual(launch.call_count, 2)
            self.d.target.setCurrentIndex(0)
            self.assertIn("Read a device", self.d.comparison.text())

    def test_subwoofer_inventory_filter_and_reset(self):
        d = self.d
        d.show()
        with patch("socket.socket", side_effect=AssertionError("Unexpected LAN access")) as net:
            for index, model, decoded in ((2, "Sub8 PRO", 16), (3, "Sub10 PRO", 15)):
                d.target.setCurrentIndex(index)
                self.assertFalse(d.tabs.isTabVisible(d.bass_tab))
                self.assertEqual(d.bass.rowCount(), 0)
                d.read.click()
                self.wait()
                self.assertEqual(d.report.fields["Model"], model)
                self.assertTrue(d.tabs.isTabVisible(d.bass_tab))
                d.tabs.setCurrentWidget(d.bass)
                self.assertIn(f"{decoded} of 17", d.hint.text())
                self.assertTrue(d.filter.isVisible())
                self.assertFalse(d.bass.editTriggers())
                d.filter.setText("high-pass")
                shown = [i for i in range(d.bass.rowCount()) if not d.bass.isRowHidden(i)]
                self.assertEqual(len(shown), 1)
                self.assertEqual(d.bass.item(shown[0], 1).text(), "Passband")
                self.assertEqual(d.bass.item(shown[0], 5).text(), "4.3")
                with patch.object(
                    QFileDialog, "getSaveFileName", return_value=(str(self.path), "")
                ):
                    d.export()
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self.assertEqual(data["subwoofer"]["decoded"], decoded)
                self.assertNotIn("Example sub filter", str(data))
            d.target.setCurrentIndex(0)
            d.read.click()
            self.wait()
            self.assertNotIn("subwoofer", d.report.export())
            self.assertFalse(d.tabs.isTabVisible(d.bass_tab))
            net.assert_not_called()

    def test_tcp_discovery_and_explicit_read_uses_only_tcp(self):
        class Device(MockDevice):
            transport = "tcp"

            def _call(self, ono, level, index):
                if (ono, level, index) == (1, 3, 6):
                    return 1, _text("ADAM Audio") + _text("Sub10 PRO") + _text("Example")
                return super()._call(ono, level, index)

        with (
            patch("adamcontroller.session.Speaker", side_effect=AssertionError),
            patch("adamcontroller.session.TcpReader", return_value=Device()) as client,
        ):
            result = Result("discover", found=[("Sub", "tcp://192.0.2.30", 40004)])
            self.d.results(result)
            client.assert_not_called()
            self.d.start()
            self.wait()
            client.assert_called_once_with("192.0.2.30", 40004)
            self.assertIn("TCP", self.d.mode.text())
            self.assertIn("Sub10 PRO", self.d.notice.text())
            self.assertIn("unavailable", self.d.comparison.text())
            self.assertFalse(self.w.live)

    def test_older_package_notice_clears_on_a_matching_read(self):
        class OldDevice(MockDevice):
            build_id = 0x09CC9701

            def _call(self, ono, level, index, arg=b""):
                if ono == 0x03050023:
                    return 4, pack("!IIII", 0x80000000, 1, self.build_id, 4)
                return super()._call(ono, level, index, arg)

        device = OldDevice()
        with patch("adamcontroller.updates._index_path", return_value=None):
            self.d.show_snapshot(inspect_monitor(device))
            self.assertIn("older build", self.d.notice.text())
            self.assertIn("•", self.d.tabs.tabText(4))
            self.assertIn("0x09CC9701", self.d.reported.text())
            self.assertIn("0x12BEC6C0", self.d.package.text())
            device.build_id = 0x12BEC6C0
            self.d.show_snapshot(inspect_monitor(device))
            self.assertEqual(self.d.tabs.tabText(4), "Firmware")
            self.assertIn("matches", self.d.comparison.text())
            self.assertNotIn("0x09CC9701", self.d.reported.text())

    def test_discovered_monitor_is_explicit(self):
        self.d.results(Result("discover", found=[("speaker", "192.0.2.30", 49494)]))
        self.assertIn("192.0.2.30", self.d.target.currentText())
        self.assertIsNone(self.d.report)
        with patch("adamcontroller.session.Speaker", MockDevice):
            self.d.start()
            self.wait()
        self.assertEqual(self.d.report.fields["Serial"], "ID-ONLY")
        self.assertIsNone(self.d.report.last_trim)
        self.assertFalse(self.w.live)

    def test_invalid_target_sends_nothing(self):
        self.d.target.setCurrentText("224.0.0.251")
        self.d.start()
        self.assertFalse(self.w.busy)
        self.assertIn("IPv4", self.d.notice.text())
