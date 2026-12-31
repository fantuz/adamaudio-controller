import io
import json
import os
import stat
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "packaging" / "apple_signing_diagnostic.py"
SPEC = spec_from_file_location("adam_apple_signing_diagnostic", SCRIPT)
diagnostic = module_from_spec(SPEC)
SPEC.loader.exec_module(diagnostic)


class AppleSigningDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.receipt = self.folder / "phase.json"

    def advance_all(self):
        diagnostic.initialize(self.receipt)
        for phase in diagnostic.PHASES[1:]:
            diagnostic.advance(self.receipt, phase)

    def test_phase_contract_separates_each_private_material_boundary(self):
        phases = diagnostic.PHASES
        for required in (
            "identifier_validation",
            "p12_decode",
            "p8_decode",
            "p8_validate",
            "issuer_import",
            "identity_import",
            "search_snapshot",
            "search_activate",
            "identity_public_leaf",
            "probe_materialize",
            "probe_adhoc",
            "identity_probe_sign",
            "identity_probe_policy",
            "identity_probe_extract",
            "identity_probe_pin",
        ):
            self.assertIn(required, phases)
        self.assertLess(phases.index("p12_decode"), phases.index("p8_decode"))
        self.assertLess(phases.index("p8_decode"), phases.index("p8_validate"))
        self.assertLess(phases.index("issuer_import"), phases.index("identity_import"))
        expected_probe_order = (
            "identity_select",
            "search_snapshot",
            "search_activate",
            "identity_public_leaf",
            "probe_materialize",
            "probe_adhoc",
            "identity_probe_sign",
            "identity_probe_policy",
            "identity_probe_extract",
            "identity_probe_pin",
        )
        self.assertEqual(
            tuple(sorted(expected_probe_order, key=phases.index)), expected_probe_order
        )
        self.assertEqual((phases[-1], len(phases) - 1), ("complete", 33))
        self.assertLess(
            phases.index("identity_probe_sign"), phases.index("identity_probe_policy")
        )
        self.assertLess(
            phases.index("identity_probe_policy"),
            phases.index("identity_probe_extract"),
        )
        self.assertLess(
            phases.index("identity_probe_extract"), phases.index("identity_probe_pin")
        )
        for removed in (
            "credential_materialize",
            "credential_validate",
            "helper_build",
            "swift_build",
        ):
            self.assertNotIn(removed, phases)

    def test_initializes_owner_only_closed_receipt_and_advances_in_order(self):
        diagnostic.initialize(self.receipt)
        state = diagnostic.load(self.receipt)
        self.assertEqual(state, diagnostic.initial_state())
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.receipt.stat().st_mode), 0o600)
        self.assertEqual(set(state), diagnostic.KEYS)

        for completed, phase in enumerate(diagnostic.PHASES[1:], 1):
            diagnostic.advance(self.receipt, phase)
            state = diagnostic.load(self.receipt)
            self.assertEqual(
                (state["phase"], state["phase_index"]), (phase, completed)
            )
        diagnostic.set_primary_result(self.receipt, "passed")
        diagnostic.set_cleanup(self.receipt, "completed")
        self.assertEqual(
            diagnostic.summary_line(self.receipt),
            "ADAM_SIGNING_DIAGNOSTIC phase=complete predicate=passed "
            f"count={len(diagnostic.PHASES) - 1} cleanup=completed",
        )
        self.assertEqual(list(self.folder.glob(".phase.json.*.tmp")), [])

    def test_rejects_skipped_repeated_reverse_and_post_result_phases(self):
        diagnostic.initialize(self.receipt)
        for phase in ("architecture", "pending"):
            with self.subTest(phase=phase):
                with self.assertRaisesRegex(ValueError, "receipt rejected"):
                    diagnostic.advance(self.receipt, phase)
        diagnostic.advance(self.receipt, "release_context")
        for phase in ("release_context", "secret_presence"):
            with self.subTest(phase=phase):
                with self.assertRaisesRegex(ValueError, "receipt rejected"):
                    diagnostic.advance(self.receipt, phase)
        diagnostic.set_primary_result(self.receipt, "failed")
        with self.assertRaisesRegex(ValueError, "receipt rejected"):
            diagnostic.advance(self.receipt, "architecture")

    def test_primary_failure_and_cleanup_outcome_are_independent(self):
        diagnostic.initialize(self.receipt)
        diagnostic.advance(self.receipt, "release_context")
        diagnostic.set_primary_result(self.receipt, "failed")
        diagnostic.set_cleanup(self.receipt, "retained_locked")
        state = diagnostic.load(self.receipt)
        self.assertEqual(state["phase"], "release_context")
        self.assertEqual(state["primary_result"], "failed")
        self.assertEqual(state["cleanup"], "retained_locked")

        other = self.folder / "cleanup-only.json"
        receipt = self.receipt
        self.receipt = other
        self.advance_all()
        diagnostic.set_primary_result(other, "passed")
        diagnostic.set_cleanup(other, "failed")
        state = diagnostic.load(other)
        self.assertEqual(state["primary_result"], "passed")
        self.assertEqual(state["cleanup"], "failed")
        self.receipt = receipt

    def test_rejects_unknown_fields_types_counts_modes_sizes_and_links(self):
        invalid = (
            {**diagnostic.initial_state(), "unknown": "CANARY"},
            {**diagnostic.initial_state(), "schema": True},
            {**diagnostic.initial_state(), "phase_index": True},
            {**diagnostic.initial_state(), "phase_index": 1},
            {**diagnostic.initial_state(), "phase": "PRIVATE-CANARY"},
            {**diagnostic.initial_state(), "primary_result": "unknown"},
            {**diagnostic.initial_state(), "cleanup": "unknown"},
            {**diagnostic.initial_state(), "cleanup": "completed"},
            {**diagnostic.initial_state(), "primary_result": "passed"},
        )
        for number, state in enumerate(invalid):
            path = self.folder / f"invalid-{number}.json"
            path.write_text(json.dumps(state), encoding="ascii")
            os.chmod(path, 0o600)
            with self.subTest(number=number):
                with self.assertRaisesRegex(ValueError, "receipt rejected"):
                    diagnostic.load(path)

        duplicate = self.folder / "duplicate.json"
        valid_payload = json.dumps(diagnostic.initial_state())
        format_field = f'"format": "{diagnostic.FORMAT}",'
        duplicate.write_text(
            valid_payload.replace(format_field, format_field + format_field, 1),
            encoding="ascii",
        )
        os.chmod(duplicate, 0o600)
        with self.assertRaisesRegex(ValueError, "receipt rejected"):
            diagnostic.load(duplicate)

        mode = self.folder / "mode.json"
        mode.write_text(json.dumps(diagnostic.initial_state()), encoding="ascii")
        os.chmod(mode, 0o644)
        if os.name != "nt":
            with self.assertRaisesRegex(ValueError, "receipt rejected"):
                diagnostic.load(mode)

        large = self.folder / "large.json"
        large.write_bytes(b"X" * (diagnostic.MAX_RECEIPT_BYTES + 1))
        os.chmod(large, 0o600)
        with self.assertRaisesRegex(ValueError, "receipt rejected"):
            diagnostic.load(large)

        target = self.folder / "target.json"
        target.write_text(json.dumps(diagnostic.initial_state()), encoding="ascii")
        os.chmod(target, 0o600)
        linked = self.folder / "linked.json"
        try:
            linked.symlink_to(target)
        except OSError:
            pass
        else:
            with self.assertRaisesRegex(ValueError, "receipt rejected"):
                diagnostic.load(linked)

    def test_invalid_summary_and_cli_errors_never_echo_canaries_or_paths(self):
        canary = "PRIVATE-P12-PASSWORD-CANARY"
        self.receipt.write_text(canary, encoding="ascii")
        os.chmod(self.receipt, 0o600)
        summary = self.folder / "summary.txt"
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            status = diagnostic.summarize(self.receipt, summary)
        self.assertEqual(status, 1)
        invalid = (
            "ADAM_SIGNING_DIAGNOSTIC "
            "phase=invalid predicate=invalid count=0 cleanup=invalid"
        )
        self.assertEqual(stdout.getvalue().strip(), invalid)
        self.assertEqual(
            summary.read_text(encoding="utf-8").strip(),
            invalid,
        )
        for output in (stdout.getvalue(), summary.read_text(encoding="utf-8")):
            self.assertNotIn(canary, output)
            self.assertNotIn(str(self.receipt), output)

        result = subprocess.run(
            [sys.executable, SCRIPT, "phase", self.receipt, "release_context"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.strip(), diagnostic.ERROR)
        self.assertNotIn(canary, result.stderr)
        self.assertNotIn(str(self.receipt), result.stderr)

    def test_environment_hook_is_quiet_and_optional(self):
        diagnostic.initialize(self.receipt)
        with patch.dict(os.environ, {"ADAM_SIGNING_RECEIPT": str(self.receipt)}):
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                diagnostic.advance_from_environment("release_context")
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(diagnostic.load(self.receipt)["phase"], "release_context")
        with patch.dict(os.environ, {}, clear=True):
            diagnostic.advance_from_environment("architecture")
        self.assertEqual(diagnostic.load(self.receipt)["phase"], "release_context")

    def test_every_phase_failure_has_one_bounded_parseable_summary(self):
        canary = "PRIVATE-IDENTITY-SUBJECT-CANARY"
        for failed_index, failed_phase in enumerate(diagnostic.PHASES[1:], 1):
            path = self.folder / f"failure-{failed_index}.json"
            diagnostic.initialize(path)
            for phase in diagnostic.PHASES[1 : failed_index + 1]:
                diagnostic.advance(path, phase)
            diagnostic.set_primary_result(path, "failed")
            diagnostic.set_cleanup(path, "completed")
            line = diagnostic.summary_line(path)
            with self.subTest(phase=failed_phase):
                self.assertEqual(
                    line,
                    "ADAM_SIGNING_DIAGNOSTIC "
                    f"phase={failed_phase} predicate=failed "
                    f"count={failed_index} cleanup=completed",
                )
                self.assertNotIn(canary, line)
                self.assertNotIn(str(path), line)


if __name__ == "__main__":
    unittest.main()
