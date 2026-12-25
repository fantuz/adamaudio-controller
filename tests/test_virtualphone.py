"""Synthetic phone tests exercise recorder state without starting a server."""

import unittest
from unittest.mock import patch

from adamcontroller.phone import PhoneServer, _timing
from adamcontroller.virtualphone import SCENARIOS, _OfflineServer, guidance, simulate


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

    def test_clock_overlap_handles_asymmetry_queues_and_limited_evidence(self):
        # Equal RTTs from opposite asymmetric paths bracket +50 ms to ±1 ms.
        probes = [(0, 51, 52, 11), (20, 79, 81, 32), (40, 95, 96, 51)]
        agreement = _timing(probes)
        self.assertIn("Clock overlap 3/3", agreement)
        self.assertIn("+50.0 ms (±1.0 ms", agreement)
        self.assertIn("Limited timing", _timing(probes[:2]))
        self.assertIn("Clock overlap 4/5", simulate("queue_spike").timing)
        report = simulate("clock_step")
        self.assertIn("Clock disagreement", report.timing)
        self.assertIn("offset withheld", report.timing)
        self.assertNotIn("path estimate", report.timing)
        self.assertEqual(report.deliveries, 1)

    def test_manual_resume_after_three_lost_replies_is_exactly_once(self):
        report = simulate("resume")
        self.assertEqual((report.probes, report.attempts, report.deliveries), (5, 4, 1))
        self.assertIn("User retries", repr(report.events))
        self.assertIn("no duplicate", report.events[-1][2])

    def test_delivered_take_guidance_distinguishes_retries_and_clock_quality(self):
        for key, advice in (
            ("resume", "confirmed one delivery"),
            ("clock_step", "fresh probes"),
            ("queue_spike", "clock overlap"),
        ):
            with self.subTest(scenario=key):
                self.assertEqual(simulate(key).deliveries, 1)
                self.assertIn(advice, guidance(key).lower())
                self.assertNotIn("refresh", guidance(key).lower())
        # The slow reply is an outlier only for some return-delay distributions.
        self.assertIn("Clock overlap 5/5", simulate("queue_spike", jitter=300).timing)
        self.assertNotIn("4/5", guidance("queue_spike"))

    def test_sleep_drift_and_display_expiry(self):
        for rate in (-1000, 1000):
            report = simulate("sleep", drift=rate)
            self.assertIn(f"{rate * 0.09:+.2f} ms", repr(report.events))
            self.assertIn("fresh display", repr(report.events))
            self.assertEqual((report.probes, report.deliveries), (5, 1))
        self.assertEqual(simulate("ended").deliveries, 0)
        server = _OfflineServer()
        self.addCleanup(server.stop)
        server.configure(dict(side="Left", mode="Check", stage="Before", zone="Desk"))
        code, auth = server._request("/pair", "Bearer " + server.url.split("#")[1], {})
        self.assertEqual(code, 200)
        token = "Bearer " + auth["session"]
        server._request("/task", token, {})
        server.elapsed += 60_000
        self.assertIn("Wake", server.progress())
        server._request("/task", token, {})
        self.assertNotIn("Wake", server.progress())

    def test_delayed_upload_and_fresh_retake(self):
        queued = simulate("queued", delay=400, jitter=300, drift=1000)
        self.assertIn("54.750 s", repr(queued.events))
        self.assertEqual((queued.attempts, queued.deliveries), (1, 1))
        report = simulate("retake", side="Right", delay=400, jitter=300)
        self.assertIn("409", repr(report.events))
        self.assertIn("Retake", repr(report.events))
        self.assertEqual((report.attempts, report.probes, report.deliveries), (2, 5, 1))
        status = []
        original = PhoneServer._request

        def request(server, route, *args):
            response = original(server, route, *args)
            # Read progress only after the recorder releases its request lock.
            if route == "/take":
                status.append(server.progress())
            return response

        with patch.object(PhoneServer, "_request", request):
            simulate("retake")
        self.assertIn("Timing expired", status[0])
        self.assertIn("Take received", status[1])

    def test_old_upload_cannot_clear_a_new_display_after_refresh(self):
        original = PhoneServer._request
        rejected = []

        def request(server, route, *args):
            response = original(server, route, *args)
            if route == "/take" and response[0] == 409:
                rejected.append(args)
            if route == "/display" and response[0] == 200 and rejected:
                before = server.connection_steps(), server.progress()
                self.assertEqual(original(server, "/take", *rejected[0])[0], 409)
                self.assertEqual(before, (server.connection_steps(), server.progress()))
                self.assertIsNone(server.poll())
            return response

        with patch.object(PhoneServer, "_request", request):
            self.assertEqual(simulate("retake").deliveries, 1)
        self.assertEqual(len(rejected), 1)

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
