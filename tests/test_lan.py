"""No multicast or system policy access. All browser callbacks are simulated."""

import json
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

from adamcontroller.cli import main
from adamcontroller.discovery import MAX_SERVICES, Scan, adapters, describe_scan, discover
from adamcontroller.session import Session

LOCAL = "192.0.2.45"
MONITOR = "192.0.2.46"


class LanTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.enterContext(patch.dict(sys.modules, {"zeroconf": self.api, "ifaddr": Mock()}))
        sys.modules["ifaddr"].get_adapters.return_value = [
            SimpleNamespace(
                nice_name="Private adapter",
                ips=[SimpleNamespace(ip=s) for s in ("127.0.0.1", ("::1", 0, 0), LOCAL)],
            )
        ]
        self.zc = self.api.Zeroconf.return_value
        self.scan = Scan(LOCAL)
        self.scan.cancel.wait = Mock()
        self.info = SimpleNamespace(port=49494, parsed_addresses=Mock(return_value=[MONITOR]))

    def announce(self, label, info, event="Added"):
        self.zc.get_service_info.return_value = info
        self.api.ServiceBrowser.call_args.kwargs["handlers"][0](
            self.zc,
            "_oca._udp.local.",
            label + "._oca._udp.local.",
            getattr(self.api.ServiceStateChange, event),
        )

    def test_selected_adapter_delayed_resolution_failure_and_removal(self):
        self.assertEqual(adapters(), [(LOCAL, "Private adapter")])

        def delayed(seconds):
            self.announce("Old", self.info)
            self.announce("Old", None, "Updated")
            self.announce("Gone", self.info)
            self.announce("Gone", None, "Removed")
            self.announce("Late", None)
            self.announce("Late", self.info, "Updated")

        self.scan.cancel.wait.side_effect = delayed
        self.assertEqual(discover(scan=self.scan), [("Late", MONITOR, 49494)])
        self.api.Zeroconf.assert_called_once_with(
            interfaces=[LOCAL], ip_version=self.api.IPVersion.V4Only
        )
        report = self.scan.report("missing", 1)
        self.assertEqual(
            (report["advertised"], report["unresolved"], report["withdrawn"]), (3, 1, 1)
        )
        self.assertIn("identity unverified", describe_scan(report))
        for secret in (LOCAL, MONITOR, "Late", "Private adapter"):
            self.assertNotIn(secret, json.dumps(report))

    def test_empty_or_unresolved_and_service_limit(self):
        self.assertIn("No OCA", self.scan.report("", 0)["outcome"])

        def flood(seconds):
            for i in range(MAX_SERVICES + 1):
                self.announce(str(i), None)

        self.scan.cancel.wait.side_effect = flood
        self.assertEqual(discover(scan=self.scan), [])
        report = self.scan.report("allow", 0)
        self.assertTrue(report["limited"])
        self.assertIn("without a usable", report["outcome"])
        self.assertEqual(self.scan.unresolved, MAX_SERVICES)

    def test_removed_adapter_does_not_fall_back_to_other_networks(self):
        with self.assertRaisesRegex(ValueError, "unavailable"):
            discover(scan=Scan("192.0.2.99"))
        self.api.Zeroconf.assert_not_called()

    def test_cancel_discards_late_results_and_closes_browser(self):
        def cancel(seconds):
            self.announce("First", self.info)
            self.scan.cancel.set()
            self.announce("Second", self.info)

        self.scan.cancel.wait.side_effect = cancel
        session = Session()
        self.addCleanup(session.close)
        with patch("adamcontroller.session.discovery_hint", return_value="missing"):
            result = session.execute("discover", self.scan)
        self.assertFalse(result.found)
        self.assertIn("cancelled", result.scan["outcome"])
        self.api.ServiceBrowser.return_value.cancel.assert_called_once()
        self.zc.close.assert_called_once()
        self.assertEqual(self.zc.get_service_info.call_count, 1)

    def test_cli_interface_listing_and_anonymous_diagnostics(self):
        def invoke(*args, expected=0):
            with redirect_stdout(StringIO()) as out:
                self.assertEqual(main(["discover", "--json", *args]), expected)
            return json.loads(out.getvalue())

        self.assertEqual(invoke("--list-interfaces")[0]["address"], LOCAL)
        self.api.Zeroconf.assert_not_called()
        with (
            patch("adamcontroller.cli.discovery_hint", return_value="blocked"),
            patch(
                "adamcontroller.cli.discover", return_value=[("Private", MONITOR, 49494)]
            ) as fake,
        ):
            report = invoke("--interface", LOCAL, "--diagnostics")
            self.assertEqual(fake.call_args.kwargs["scan"].interface, LOCAL)
            self.assertEqual(report["firewall_hint"], "blocked")
            self.assertEqual(report["endpoints"], 1)
            self.assertNotIn(MONITOR, str(report))
            fake.side_effect = OSError("Private failure")
            failure = invoke("--diagnostics", expected=2)
            self.assertNotIn("Private failure", str(failure))
            self.assertEqual(failure["outcome"], "Search failed")
