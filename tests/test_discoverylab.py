"""Network failures must not require an adapter, a live device or a wall-clock retry."""

import unittest
from unittest.mock import patch

from adamcontroller.discoverylab import ADAPTERS, SCENARIOS, rehearse


class DiscoveryLabTests(unittest.TestCase):
    def test_virtual_time_and_no_external_io(self):
        with (
            patch("socket.socket", side_effect=AssertionError) as net,
            patch("adamcontroller.discovery.adapters", side_effect=AssertionError) as adapters,
            patch("adamcontroller.session.Speaker", side_effect=AssertionError) as speaker,
        ):
            for key in SCENARIOS:
                for adapter in ADAPTERS:
                    result = rehearse(key, adapter)
                    self.assertEqual(result, rehearse(key, adapter))
                    self.assertLessEqual(result.connection["attempts"], 3)
                    stamps = [row[0] for row in result.timeline]
                    self.assertEqual(stamps, sorted(stamps))
                    self.assertLessEqual(len(result.scans), 2)
            for guard in (net, adapters, speaker):
                guard.assert_not_called()

    def test_busy_and_filtered_are_distinct_from_direct_read(self):
        busy = rehearse("busy")
        self.assertEqual(len(busy.scans), 1)
        self.assertEqual(busy.scans[0]["outcome"], "Search failed")
        self.assertIn("port conflict", busy.advice)
        self.assertIn("port in use", rehearse("busy", loss=100).advice)
        blocked = rehearse("filtered")
        self.assertEqual(blocked.scans[-1]["firewall_hint"], "Blocked")
        for result in (busy, blocked, rehearse("missing"), rehearse(adapter=ADAPTERS[2])):
            self.assertEqual(len(result.scans), 1)
            self.assertEqual(result.scans[-1]["endpoints"], 0)
            self.assertEqual(result.connection["outcome"], "Verified read-only")
        self.assertEqual(rehearse(adapter=ADAPTERS[1]).scans[0]["endpoints"], 2)

    def test_duplicates_withdrawals_and_delays(self):
        duplicate = rehearse("duplicate").scans[0]
        self.assertEqual((duplicate["advertised"], duplicate["endpoints"]), (3, 2))
        for name in ("unresolved", "withdrawn"):
            report = rehearse(name).scans[0]
            self.assertEqual((report[name], report["endpoints"]), (1, 1))
        first, last = rehearse("late").scans
        self.assertEqual((first["firewall_hint"], last["firewall_hint"]), ("Missing", "Allowed"))
        self.assertEqual((first["endpoints"], last["endpoints"]), (0, 2))
        self.assertTrue(last["retry"])

    def test_recovery_never_retries_identity_mismatch(self):
        replaced = rehearse("replace").connection
        self.assertEqual(replaced["attempts"], 1)
        self.assertEqual(replaced["outcome"], "Failed")
        self.assertEqual(replaced["checks"][-1]["status"], "Mismatch")
        self.assertEqual(replaced["checks"][-1]["side"], "Right")
        dropped = rehearse("drop")
        self.assertEqual(dropped.connection["attempts"], 2)
        self.assertEqual(dropped.connection["outcome"], "Verified read-only")
        self.assertEqual(dropped.connection["checks"][2]["status"], "Timeout")
        failure = rehearse("offline")
        self.assertEqual(failure.connection["outcome"], "Timeout")
        self.assertEqual(failure.timeline[-1][0], 26000)

    def test_packet_loss_and_latency_boundaries(self):
        for kwargs in (dict(loss=100), dict(latency=1001, jitter=0)):
            result = rehearse(**kwargs)
            self.assertEqual(result.connection["outcome"], "Timeout")
            self.assertEqual(result.connection["attempts"], 3)
        self.assertEqual(rehearse(latency=1000, jitter=0).connection["attempts"], 1)
        self.assertNotEqual(rehearse(seed=4).timeline, rehearse(seed=42).timeline)
        self.assertEqual(rehearse(latency=2999, jitter=0).scans[-1]["endpoints"], 2)
        self.assertEqual(rehearse(latency=3000, jitter=0).scans[-1]["endpoints"], 0)

    def test_reject_external_targets_and_invalid_bounds(self):
        for kwargs in (
            dict(loss=True),
            dict(loss=101),
            dict(jitter=-1),
            dict(seed=1.3),
            dict(latency=4001),
            dict(adapter="my adapter"),
            dict(scenario="connect"),
        ):
            with self.assertRaises(ValueError):
                rehearse(**kwargs)
