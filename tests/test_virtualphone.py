"""Synthetic phone tests exercise recorder state without starting a server."""

import unittest
from unittest.mock import patch

from adamcontroller.phone import PhoneServer
from adamcontroller.virtualphone import SCENARIOS, _OfflineServer, simulate


class VirtualPhone(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError("Unexpected socket")))

    def test_cannot_listen_and_never_advances_another_session(self):
        first = _OfflineServer()
        self.addCleanup(first.stop)
        with self.assertRaisesRegex(RuntimeError, "cannot start"):
            first.start()
        before = first.url
        simulate("expired")
        self.assertTrue(before)
        self.assertEqual(first.url, before)
        self.assertEqual(first.elapsed, 0)

    def test_all_reports_are_deterministic_private_and_bounded(self):
        for key, case in SCENARIOS.items():
            with self.subTest(case=key):
                result = simulate(key)
                self.assertEqual(result, simulate(key))
                self.assertEqual(result.outcome, case.expected)
                self.assertEqual(result.deliveries, int(result.outcome != "Blocked"))
                self.assertLessEqual(len(result.events), 16)
                self.assertEqual(sorted(result.events), list(result.events))
                self.assertNotRegex(
                    repr(result),
                    r"[0-9a-f]{16}|https?|127\.0\.0\.1|virtual\.invalid|Bearer|samples",
                )

    def test_link_settings_reach_real_timestamp_calculation(self):
        baseline = simulate(side="Right")
        self.assertIn("Desk / Right", repr(baseline.events))
        self.assertIn("best RTT 30.0 ms", baseline.timing)
        self.assertIn("jitter (MAD) 2.0 ms", baseline.timing)
        self.assertIn("-25.0 ms (±15.0 ms", baseline.timing)
        slow = simulate(delay=400, jitter=300, drift=-1000)
        fast = simulate(delay=400, jitter=300, drift=1000)
        self.assertIn("best RTT 799.2 ms", slow.timing)
        self.assertIn("best RTT 800.8 ms", fast.timing)
        self.assertNotEqual(slow.timing, fast.timing)

    def test_clock_probe_losses_do_not_claim_complete_timing(self):
        spikes = simulate("spikes")
        self.assertEqual(spikes.probes, 3)
        self.assertIn("3 probes", spikes.timing)
        loss = simulate("untimed")
        self.assertEqual(loss.probes, 0)
        self.assertIn("timing unavailable", loss.timing)
        self.assertEqual(loss.deliveries, 1)

    def test_refresh_rejects_previous_receipts_before_confirming(self):
        for key in ("late", "missing"):
            result = simulate(key)
            details = [message for _, _, message in result.events]
            self.assertIn("409 · Previous receipt rejected", details)
            self.assertEqual(sum("Confirmed ·" in item for item in details), 1)
            self.assertIn("Expired receipt" if key == "late" else "missing", details[2])

    def test_retries_are_identical_and_create_exactly_one_take(self):
        calls = []
        original = PhoneServer._receive

        def receive(server, data, pcm):
            calls.append((data.copy(), pcm))
            return original(server, data, pcm)

        with patch.object(PhoneServer, "_receive", receive):
            receipt = simulate("ack", delay=400)
            elapsed = {stage: ms for ms, stage, _ in receipt.events}
            self.assertEqual(elapsed["Upload 1"] - elapsed["Payload"], 20_000)
            self.assertEqual(elapsed["Upload 2"] - elapsed["Upload 1"], 500 + 800)
            self.assertEqual((receipt.attempts, receipt.deliveries, len(calls)), (2, 1, 2))
            self.assertEqual(calls[0], calls[1])
            calls.clear()
            gap = simulate("gap")
            self.assertEqual((gap.attempts, gap.deliveries, len(calls)), (3, 1, 1))

    def test_expired_invitation_stale_timing_and_changed_selection_cannot_deliver(self):
        for key in ("expired", "changed", "stale"):
            result = simulate(key)
            self.assertEqual((result.outcome, result.deliveries, result.timing), ("Blocked", 0, ""))
            self.assertEqual(result.attempts, 0 if key == "expired" else 1)
            self.assertTrue(result.events[-1][2].startswith("410" if key == "expired" else "409"))
            self.assertEqual(simulate().deliveries, 1)

    def test_unexpected_response_stops_and_erases_session(self):
        with patch.object(_OfflineServer, "_request", return_value=(500, {})):
            with patch.object(
                _OfflineServer, "stop", autospec=True, side_effect=PhoneServer.stop
            ) as stop:
                with self.assertRaisesRegex(RuntimeError, "response differed"):
                    simulate()
                server = stop.call_args.args[0]
                self.assertEqual(server.status(), "Session ended")
                self.assertFalse(server.url or server.connection_steps())

    def test_bounds_checked_before_creating_a_session(self):
        with patch("adamcontroller.virtualphone._OfflineServer") as create:
            for kwargs in (
                dict(scenario="other"),
                dict(side="unknown"),
                dict(drift=-1001),
                dict(drift=1001),
                dict(delay=0),
                dict(delay=401),
                dict(jitter=True),
                dict(jitter=301),
            ):
                with self.assertRaises(ValueError):
                    simulate(**kwargs)
            create.assert_not_called()
