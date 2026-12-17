"""A local plan can choose bounded checks. Only disposable loopback peers receive packets."""

import json
import socket
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from threading import Event
from unittest.mock import patch

from adamcontroller import cli
from adamcontroller.lab import LabServer
from adamcontroller.scenarios import CASES, MODELS, Plan, load_plan, run_plan, save_json


class ScenarioChecks(unittest.TestCase):
    def check_case(self, case, writes, dropped):
        report = run_plan(Plan(cases=(case,)))
        self.assertEqual(report["status"], "passed", report)
        (result,) = report["results"]
        self.assertEqual(result["case"], case)
        self.assertEqual(result["writes"], writes)
        self.assertEqual(result["dropped"], dropped)
        self.assertGreater(result["elapsed_ms"], 0)
        self.assertNotIn("127.0.0.1", json.dumps(report))
        self.assertNotIn("LAB-", json.dumps(report))
        return result["detail"]

    def test_lost_reply_is_verified_once(self):
        self.assertIn("-9.5 dB", self.check_case("lost-ack", [1, 1], 1))

    def test_disconnect_after_left_records_partial_state(self):
        self.assertIn("Right -9 dB", self.check_case("partial", [1, 0], 1))

    def test_restart_invalidates_dim_restore(self):
        self.assertIn("-10 dB", self.check_case("reboot", [1, 1], 2))

    def test_reused_endpoint_blocks_paired_mute(self):
        self.assertIn("blocked", self.check_case("identity", [0, 0], 0))

    def test_same_serial_at_new_port_is_verified(self):
        self.assertIn("matched", self.check_case("move", [0, 0], 2))

    def test_external_trim_wins_over_stale_restore(self):
        self.assertIn("-12 dB", self.check_case("stale", [1, 1], 0))

    def test_missing_trim_does_not_default_to_zero(self):
        self.assertIn("unknown", self.check_case("unsupported", [0, 0], 0))

    def test_latency_reports_three_reads(self):
        trace = self.check_case("latency", [0, 0], 0)
        self.assertEqual(trace.count(" / "), 2)

    def test_all_a_series_use_loopback_and_close_peers(self):
        opened = []
        real_connect = socket.socket.connect

        def guarded(sock, address):
            self.assertEqual(address[0], "127.0.0.1")
            opened.append(sock)
            return real_connect(sock, address)

        with patch.object(socket.socket, "connect", guarded):
            for model in MODELS:
                with self.subTest(model=model):
                    report = run_plan(Plan(model, ("stale",)))
                    self.assertEqual(report["status"], "passed", report)
        self.assertEqual(len(opened), 10)
        self.assertTrue(all(sock.fileno() == -1 for sock in opened))

    def test_cancel_before_first_case_avoids_sockets(self):
        stop = Event()
        stop.set()
        with patch("socket.socket", side_effect=AssertionError):
            report = run_plan(Plan(), cancel=stop)
        self.assertEqual(report["status"], "cancelled")
        self.assertEqual(report["results"], [])

    def test_cancel_after_progress_keeps_completed_check_and_stops_workers(self):
        stop = Event()
        servers = []

        def start(model):
            servers.append(LabServer(model))
            return servers[-1]

        with patch("adamcontroller.scenarios.LabServer", side_effect=start):
            report = run_plan(
                Plan(cases=("identity", "move")), cancel=stop, on_result=lambda _: stop.set()
            )
        self.assertEqual(report["status"], "cancelled")
        self.assertEqual([r["case"] for r in report["results"]], ["identity"])
        self.assertEqual(len(servers), 2)
        self.assertFalse(any(peer._worker.is_alive() for peer in servers))

    def test_unexpected_acceptance_fails_check_but_runs_rest(self):
        with patch.object(LabServer, "replace_identity"):
            report = run_plan(Plan(cases=("identity", "unsupported")))
        self.assertEqual(report["status"], "failed")
        first, second = report["results"]
        self.assertFalse(first["passed"])
        self.assertTrue(second["passed"])
        self.assertEqual(second["writes"], [0, 0])

    def test_socket_failure_excludes_private_error_text(self):
        with patch("adamcontroller.scenarios.LabServer", side_effect=OSError("private")):
            report = run_plan(Plan(cases=("move",)))
        self.assertEqual(report["status"], "failed")
        self.assertIsNone(report["results"][0]["writes"])
        self.assertNotIn("private", str(report))

    def test_cannot_move_replay_or_sub(self):
        controls = dict(input=1, voicing=2, sleep=0, mute=1)
        with LabServer(replay_values=controls) as replay, LabServer("Sub8 PRO") as sub:
            for peer in replay, sub:
                with self.assertRaises(ValueError):
                    peer.relocate()


class ScenarioFiles(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "plan.json"

    def test_order_and_delay_survive_save(self):
        plan = Plan("A77H", ("stale", "partial", "latency"), 78)
        save_json(self.path, plan.export())
        self.assertEqual(load_plan(self.path), plan)
        with self.assertRaises(FileExistsError):
            save_json(self.path, Plan().export())
        self.assertEqual(load_plan(self.path), plan)

    def test_invalid_delay_and_model(self):
        for value in True, 4, 101, 40.0, None, "5":
            with self.assertRaises(ValueError):
                Plan(latency_ms=value)
        for model in "Sub8 PRO", "A8H Left", [], "10.1.1.1", "":
            with self.assertRaises(ValueError):
                Plan(model=model)

    def test_empty_repeated_and_unknown_cases(self):
        for values in (
            (),
            ("lost-ack", "lost-ack"),
            ("cmd",),
            ("identity", []),
            tuple(CASES) + ("partial",),
        ):
            with self.assertRaises(ValueError):
                Plan(cases=values)

    def test_invalid_files_fail_before_socket_creation(self):
        doc = Plan().export()
        with patch("socket.socket", side_effect=AssertionError):
            for content in (
                json.dumps(doc | {"endpoint": "192.0.2.50"}),
                json.dumps(doc | {"address": "127.0.0.1:12345"}),
                json.dumps(doc | {"cases": "partial"}),
                json.dumps(doc | {"format": "other"}),
                json.dumps(doc | {"cases": [{"run": "move"}]}),
                json.dumps(doc)[:-1] + ',"model":"A7V"}',
                json.dumps(doc) + " " * 4096,
                "[]",
                "{",
                "[" * 1600,
            ):
                self.path.write_text(content)
                with self.assertRaises(ValueError):
                    load_plan(self.path)

    def test_share_paths_rejected_before_file_access(self):
        with patch.object(Path, "open", side_effect=AssertionError):
            for path in "//host/share/file", r"\\host\share\file":
                with self.assertRaises(ValueError):
                    load_plan(path)
                with self.assertRaises(ValueError):
                    save_json(path, {})

    def test_reports_cannot_be_run_as_plans(self):
        with patch("adamcontroller.scenarios.LabServer", side_effect=OSError):
            save_json(self.path, run_plan(Plan(cases=("stale",))))
        with self.assertRaises(ValueError):
            load_plan(self.path)

    def command(self, *args, code=0):
        stdout = StringIO()
        with redirect_stdout(stdout), redirect_stderr(StringIO()):
            self.assertEqual(cli.main(["scenarios", *args]), code)
        return stdout.getvalue()

    def test_cli_run_save_reopen(self):
        path = str(self.path)
        output = self.command(
            "--model",
            "A44H",
            "--case",
            "identity",
            "--case",
            "latency",
            "--latency-ms",
            "15",
            "--save",
            path,
        )
        self.assertIn("PASS  identity", output)
        second = json.loads(self.command("--open", path, "--json"))
        self.assertEqual(second["plan"], Plan("A44H", ("identity", "latency"), 15).export())
        self.assertEqual([r["case"] for r in second["results"]], ["identity", "latency"])
        self.assertEqual(second["status"], "passed")

    def test_cli_fail_exit_code(self):
        with patch("adamcontroller.scenarios.LabServer", side_effect=OSError):
            self.assertIn("FAIL", self.command("--case", "move", code=1))

    def test_cli_refuses_invalid_arguments_before_start(self):
        save_json(self.path, Plan().export())
        with patch("socket.socket", side_effect=AssertionError):
            for args in (
                ("--host", "127.0.0.1"),
                ("--model", "Sub10 PRO"),
                ("--case", "bogus"),
                ("--open", str(self.path), "--model", "A7V"),
                ("--latency-ms", "0"),
                ("--save", str(self.path)),
                ("--case", "identity", "--case", "identity"),
            ):
                self.command(*args, code=2)
