"""Simulate OCA announcements without opening network sockets."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from adamcontroller.discovery import discover

SERVICE = "_oca._udp.local."


def info(*addresses, port=49494):
    return SimpleNamespace(port=port, parsed_addresses=Mock(return_value=addresses))


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.zc = self.api.Zeroconf.return_value
        self.browser = self.api.ServiceBrowser.return_value
        self.enterContext(patch.dict(sys.modules, {"zeroconf": self.api}))
        self.sleep = self.enterContext(patch("adamcontroller.discovery.sleep"))

    def emit(self, label, record, event="Added", service=SERVICE):
        callback = self.api.ServiceBrowser.call_args.kwargs["handlers"][0]
        self.zc.get_service_info.return_value = record
        callback(
            zeroconf=self.zc,
            service_type=service,
            name=f"{label}.{service}",
            state_change=getattr(self.api.ServiceStateChange, event),
        )

    def test_discover_reconciles_updates_aliases_and_removals(self):
        left = info("169.254.1.2", "169.254.1.2")

        def announcements(seconds):
            self.emit("Right", info("192.168.1.10"))
            self.emit("Left A7V", left)
            self.emit("Right", info("192.168.1.11", port=40001), "Updated")
            self.emit("XYZ Alias", info("192.168.1.11", port=40001))
            self.emit("Other", info("192.168.1.20"))
            self.emit("Other", None, "Removed")

        self.sleep.side_effect = announcements
        self.assertEqual(
            discover(),
            [
                ("Left A7V", "169.254.1.2", 49494),
                ("Right", "192.168.1.11", 40001),
            ],
        )
        self.sleep.assert_called_once_with(3.0)
        self.api.Zeroconf.assert_called_once_with(ip_version=self.api.IPVersion.V4Only)
        self.assertEqual(self.api.ServiceBrowser.call_args.args, (self.zc, SERVICE))
        left.parsed_addresses.assert_called_once_with(self.api.IPVersion.V4Only)
        self.browser.cancel.assert_called_once()
        self.zc.close.assert_called_once()

    def test_skip_unresolved_and_non_unicast_records(self):
        def announcements(seconds):
            self.emit("Unknown", None)
            self.emit("No port", info("192.168.1.2", port=0))
            self.emit("No address", info())
            self.emit("Invalid", info("224.0.0.251", "0.0.0.0", "255.255.255.255"))

        self.sleep.side_effect = announcements
        self.assertEqual(discover(0.25), [])
        self.sleep.assert_called_once_with(0.25)

    def test_tcp_and_udp_can_share_address_and_port_without_crossing_into_controls(self):
        tcp = "_oca._tcp.local."

        def announce(seconds):
            for service in (SERVICE, tcp):
                self.emit("Device", info("192.0.2.7", port=12345), service=service)
            self.emit("Alias", info("192.0.2.7", port=12345), service=tcp)

        self.sleep.side_effect = announce
        self.assertEqual(discover(), [("Device", "192.0.2.7", 12345)])
        self.assertEqual(
            discover(include_tcp=True),
            [("Alias", "tcp://192.0.2.7", 12345), ("Device", "192.0.2.7", 12345)],
        )
        self.assertEqual(self.api.ServiceBrowser.call_args.args, (self.zc, [SERVICE, tcp]))

    def test_timeout_on_one_service_does_not_abort_discovery(self):
        def announcements(seconds):
            self.zc.get_service_info.side_effect = TimeoutError
            self.emit("Busy", None)
            self.zc.get_service_info.side_effect = None
            self.emit("A7V\nLeft", info("192.168.1.11"))

        self.sleep.side_effect = announcements
        self.assertEqual(discover(), [("A7VLeft", "192.168.1.11", 49494)])

    def test_queued_resolutions_stop_at_deadline(self):
        self.sleep.side_effect = lambda seconds: self.emit("Late", None)
        with patch("adamcontroller.discovery.monotonic", side_effect=[10, 14]):
            self.assertEqual(discover(), [])
        self.zc.get_service_info.assert_not_called()

    def test_close_on_interrupted_browse(self):
        self.sleep.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            discover()
        self.browser.cancel.assert_called_once()
        self.zc.close.assert_called_once()

    def test_close_on_browser_failure(self):
        self.api.ServiceBrowser.side_effect = OSError("no network")
        with self.assertRaises(OSError):
            discover()
        self.zc.close.assert_called_once()

    def test_missing_dependency(self):
        with patch.dict(sys.modules, {"zeroconf": None}):
            with self.assertRaisesRegex(RuntimeError, "zeroconf"):
                discover()

    def test_invalid_duration_does_not_start_discovery(self):
        for duration in (0, -1, float("nan"), float("inf")):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                discover(duration)
        self.api.Zeroconf.assert_not_called()
