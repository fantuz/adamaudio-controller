import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


identity = load("adam_select_apple_identity", PACKAGING / "select_apple_identity.py")
search = load("adam_apple_keychain_search", PACKAGING / "apple_keychain_search.py")


class AppleSigningIdentityTests(unittest.TestCase):
    fingerprint = "a1" * 20
    subject = "Developer ID Application: Fixture (TEAMID1234)"

    def line(self, number=1, fingerprint=None, subject=None):
        return f'  {number}) {fingerprint or self.fingerprint} "{subject or self.subject}"'

    def test_selects_one_private_key_identity_and_uppercases_fingerprint(self):
        inventory = f"{self.line()}\n     1 valid identities found.\n"
        self.assertEqual(identity.select_identity(inventory), self.fingerprint.upper())

    def test_rejects_zero_multiple_malformed_and_certificate_only(self):
        cases = (
            "     0 valid identities found.\n",
            f"{self.line()}\n{self.line(2, 'B2' * 20)}\n2 valid identities found.\n",
            f"{self.line()}\n{self.line(2, 'B2' * 20, 'Apple Development: Other')}\n",
            f'  1) {"A" * 39} "{self.subject}"\n',
            f'  1) {"G" * 40} "{self.subject}"\n',
            f'  1) {"A" * 40} unquoted\n',
            f'SHA-1 hash: {"A" * 40}\n-----BEGIN CERTIFICATE-----\n',
        )
        for inventory in cases:
            with self.subTest(inventory=inventory.splitlines()[0]):
                with self.assertRaisesRegex(ValueError, "exactly one"):
                    identity.select_identity(inventory)

    def test_cli_failure_is_bounded_and_does_not_echo_identity_canaries(self):
        canaries = (
            "P12-PASSWORD-CANARY",
            "Developer ID Application: PRIVATE NAME (TEAMID1234)",
            "C" * 40,
        )
        result = subprocess.run(
            [sys.executable, PACKAGING / "select_apple_identity.py", "select"],
            input="\n".join(canaries),
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.strip(), identity.SELECT_ERROR)
        for canary in canaries:
            self.assertNotIn(canary, result.stderr)

    def test_confirm_rejects_post_build_identity_drift_without_echo(self):
        original = "A" * 40
        changed = "B" * 40
        inventory = self.line(fingerprint=changed)
        result = subprocess.run(
            [sys.executable, PACKAGING / "select_apple_identity.py", "confirm"],
            input=inventory,
            text=True,
            capture_output=True,
            check=False,
            env={**os.environ, "ADAM_DEVELOPER_ID_FINGERPRINT": original},
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.strip(), identity.DRIFT_ERROR)
        self.assertNotIn(original, result.stderr)
        self.assertNotIn(changed, result.stderr)

    def metadata(self, folder, *, team="TEAMID1234", leaf=b"leaf"):
        path = folder / "identity.json"
        path.write_text(
            json.dumps(
                {
                    "format": "adamaudio-controller/developer-id-pin",
                    "team_id": team,
                    "leaf_sha256": hashlib.sha256(leaf).hexdigest().upper(),
                }
            ),
            encoding="utf-8",
        )
        return path

    def probe_environment(self, folder, *, team="TEAMID1234"):
        keychain = folder / "identity.keychain-db"
        keychain.touch()
        return {
            "ADAM_DEVELOPER_ID_FINGERPRINT": "A" * 40,
            "APPLE_TEAM_ID": team,
            "APPLE_KEYCHAIN": str(keychain),
        }

    def test_probe_pins_leaf_and_uses_apple_oids_and_explicit_keychain(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            metadata = self.metadata(folder)
            calls = []
            phases = []

            materialized = []

            def copy_probe(_source, destination):
                materialized.append(Path(destination))
                Path(destination).write_bytes(b"probe")

            def command(*args, cwd=None):
                calls.append((args, cwd))
                if "--extract-certificates" in args:
                    (folder / "codesign0").write_bytes(b"leaf")

            with (
                patch.dict(os.environ, self.probe_environment(folder), clear=True),
                patch.object(identity, "prevalidate_public_leaf"),
                patch.object(identity, "materialize_probe", side_effect=copy_probe),
                patch.object(identity, "quiet_run", side_effect=command),
            ):
                result = identity.verify_probe(folder, metadata, phases.append)
            self.assertEqual(result, hashlib.sha256(b"leaf").hexdigest().upper())
            self.assertEqual(
                phases,
                [
                    "identity_public_leaf",
                    "probe_materialize",
                    "probe_adhoc",
                    "identity_probe_sign",
                    "identity_probe_policy",
                    "identity_probe_extract",
                    "identity_probe_pin",
                ],
            )
            self.assertEqual(len(materialized), 1)
            self.assertEqual(calls[0][0][2:4], ("--sign", "-"))
            self.assertEqual(calls[1][0][1:3], ("--verify", "--strict"))
            self.assertIn("--keychain", calls[2][0])
            self.assertIn("--timestamp=none", calls[2][0])
            verification = " ".join(str(value) for value in calls[3][0])
            self.assertIn("anchor apple generic", verification)
            self.assertIn("1.2.840.113635.100.6.2.6", verification)
            self.assertIn("1.2.840.113635.100.6.1.13", verification)
            self.assertFalse((folder / "developer-id-probe").exists())
            self.assertFalse((folder / "codesign0").exists())

    def test_probe_rejects_wrong_team_wrong_leaf_and_policy_failure(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            metadata = self.metadata(folder)
            with patch.dict(
                os.environ,
                self.probe_environment(folder, team="WRONGT1234"),
                clear=True,
            ):
                with self.assertRaisesRegex(ValueError, "pinned Apple"):
                    identity.verify_probe(folder, metadata)

            def copy_probe(_source, destination):
                Path(destination).write_bytes(b"probe")

            def wrong_leaf(*args, cwd=None):
                if "--extract-certificates" in args:
                    (folder / "codesign0").write_bytes(b"other leaf")

            with (
                patch.dict(os.environ, self.probe_environment(folder), clear=True),
                patch.object(identity, "prevalidate_public_leaf"),
                patch.object(identity, "materialize_probe", side_effect=copy_probe),
                patch.object(identity, "quiet_run", side_effect=wrong_leaf),
            ):
                with self.assertRaisesRegex(ValueError, "pinned Apple"):
                    identity.verify_probe(folder, metadata)

            for rejected in ("wrong-subject", "self-signed", "expired"):
                canary = f"{rejected.upper()}-CERTIFICATE-CANARY"
                with self.subTest(rejected=rejected):
                    with (
                        patch.dict(
                            os.environ, self.probe_environment(folder), clear=True
                        ),
                        patch.object(identity, "prevalidate_public_leaf"),
                        patch.object(
                            identity, "materialize_probe", side_effect=copy_probe
                        ),
                        patch.object(
                            identity,
                            "quiet_run",
                            side_effect=ValueError(identity.VERIFY_ERROR),
                        ),
                    ):
                        with self.assertRaisesRegex(
                            ValueError, "pinned Apple"
                        ) as caught:
                            identity.verify_probe(folder, metadata)
                    self.assertNotIn(canary, str(caught.exception))

    def test_public_leaf_is_pinned_before_private_key_use(self):
        leaf = b"public-leaf-fixture"
        other = b"issuer-fixture"

        def pem(value):
            encoded = base64.b64encode(value)
            return b"-----BEGIN CERTIFICATE-----\n" + encoded + (
                b"\n-----END CERTIFICATE-----\n"
            )

        fingerprint = hashlib.sha1(leaf, usedforsecurity=False).hexdigest().upper()
        digest = hashlib.sha256(leaf).hexdigest().upper()
        keychain = Path("/private/keychain")
        with patch.object(
            identity, "quiet_output", return_value=pem(other) + pem(leaf)
        ) as output:
            identity.prevalidate_public_leaf(Path("/private/keychain"), fingerprint, digest)
        output.assert_called_once_with(
            "/usr/bin/security", "find-certificate", "-a", "-p", keychain
        )
        for inventory, expected_digest in (
            (pem(other), digest),
            (pem(leaf) + pem(leaf), digest),
            (pem(leaf), "0" * 64),
            (b"PRIVATE-CERTIFICATE-CANARY", digest),
        ):
            with self.subTest(inventory=inventory[:24]):
                with patch.object(identity, "quiet_output", return_value=inventory):
                    with self.assertRaisesRegex(ValueError, "pinned Apple"):
                        identity.prevalidate_public_leaf(
                            Path("/private/keychain"), fingerprint, expected_digest
                        )

    def test_probe_materialization_is_data_only_fresh_and_owner_executable(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "source"
            destination = folder / "probe"
            source.write_bytes(b"mach-o-fixture")
            source.chmod(0o644)
            identity.materialize_probe(source, destination)
            self.assertEqual(destination.read_bytes(), b"mach-o-fixture")
            if os.name != "nt":
                self.assertEqual(destination.stat().st_mode & 0o777, 0o700)
            with self.assertRaisesRegex(ValueError, "pinned Apple"):
                identity.materialize_probe(source, destination)
            self.assertEqual(destination.read_bytes(), b"mach-o-fixture")

    def test_quiet_command_does_not_reemit_subprocess_output(self):
        canary = "PRIVATE-SIGNING-OUTPUT-CANARY"
        failure = subprocess.CalledProcessError(
            1, ["codesign", canary], output=canary, stderr=canary
        )
        with patch.object(identity.subprocess, "run", side_effect=failure):
            with self.assertRaisesRegex(ValueError, "pinned Apple") as caught:
                identity.quiet_run("codesign", canary)
        self.assertNotIn(canary, str(caught.exception))
        with patch.object(identity.subprocess, "run", side_effect=failure):
            with self.assertRaisesRegex(ValueError, "pinned Apple") as caught:
                identity.quiet_output("security", canary)
        self.assertNotIn(canary, str(caught.exception))


class AppleKeychainSearchTests(unittest.TestCase):
    def bash(self):
        candidates = [shutil.which("bash")]
        if os.name == "nt":
            candidates.extend(
                Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / relative
                for relative in ("Git/bin/bash.exe", "Git/usr/bin/bash.exe")
            )
        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                return str(candidate)
        self.skipTest("Bash is unavailable for the keychain restoration test.")

    def test_listing_codec_accepts_absolute_paths_and_rejects_injection(self):
        listing = '  "/Users/runner/Library/Keychains/login.keychain-db"\n' \
            '  "/Users/runner/Keychains/with space.keychain-db"\n'
        self.assertEqual(
            search.parse_security_listing(listing),
            [
                "/Users/runner/Library/Keychains/login.keychain-db",
                "/Users/runner/Keychains/with space.keychain-db",
            ],
        )
        for malformed in (
            '"relative.keychain-db"\n',
            '"/valid"; touch "/tmp/canary"\n',
            '"/Users/runner/Keychains/control\\x01"\n',
            '"/same"\n"/same"\n',
        ):
            with self.subTest(malformed=malformed):
                with self.assertRaisesRegex(ValueError, "preserve"):
                    search.parse_security_listing(malformed)

    def fake_security(self, folder):
        tool = folder / "security"
        tool.write_text(
            """#!/usr/bin/env bash
set -u
state=${FAKE_SECURITY_STATE:-${FAKE_SECURITY_LOG}.state}
if [[ $1 == list-keychains && $2 == -d && $3 == user && $# -eq 3 ]]; then
    if [[ -e $state ]]; then
        if [[ ${FAKE_SECURITY_READBACK_MISMATCH:-0} == 1 ]]; then
            printf '  "%s"\\n' /private/unexpected.keychain-db
        else
            cat "$state"
        fi
    else
        printf '%s\\n' "$FAKE_SECURITY_LISTING"
    fi
    exit "${FAKE_SECURITY_READ_STATUS:-0}"
fi
if [[ $1 == list-keychains && $2 == -d && $3 == user && $4 == -s ]]; then
    printf 'SET' >> "$FAKE_SECURITY_LOG"
    shift 4
    for item in "$@"; do printf '\\t%s' "$item" >> "$FAKE_SECURITY_LOG"; done
    printf '\\n' >> "$FAKE_SECURITY_LOG"
    status=${FAKE_SECURITY_SET_STATUS:-0}
    [[ $status == 0 ]] || exit "$status"
    : > "$state"
    for item in "$@"; do printf '  "%s"\\n' "$item" >> "$state"; done
    exit 0
fi
if [[ $1 == lock-keychain ]]; then
    printf 'LOCK\t%s\n' "$2" >> "$FAKE_SECURITY_LOG"
    exit "${FAKE_SECURITY_LOCK_STATUS:-0}"
fi
if [[ $1 == delete-keychain ]]; then
    printf 'DELETE\t%s\n' "$2" >> "$FAKE_SECURITY_LOG"
    exit "${FAKE_SECURITY_DELETE_STATUS:-0}"
fi
exit 64
""",
            encoding="utf-8",
            newline="\n",
        )
        tool.chmod(tool.stat().st_mode | 0o100)
        return tool

    def run_shell(self, folder, command, **environment):
        return subprocess.run(
            [self.bash(), "-c", command],
            cwd=ROOT,
            env={**os.environ, **environment},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_snapshot_activation_and_exact_restore_are_argument_safe(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            log = folder / "security.log"
            snapshot = folder / "snapshot.json"
            command = (
                "source packaging/apple_keychain_search.sh; "
                f"snapshot_apple_user_keychains '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}'; "
                f"activate_apple_user_keychain '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}' '/private/temp keychain'; "
                f"restore_apple_user_keychains '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}'"
            )
            result = self.run_shell(
                folder,
                command,
                FAKE_SECURITY_LISTING=(
                    '"/Users/runner/login.keychain-db"\n'
                    '"/Users/runner/Keychains/with space.keychain-db"'
                ),
                FAKE_SECURITY_LOG=log.as_posix(),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                log.read_text(encoding="utf-8").splitlines(),
                [
                    "SET\t/private/temp keychain"
                    "\t/Users/runner/login.keychain-db"
                    "\t/Users/runner/Keychains/with space.keychain-db",
                    "SET\t/Users/runner/login.keychain-db"
                    "\t/Users/runner/Keychains/with space.keychain-db",
                ],
            )

    def test_restore_failure_propagates_and_helper_contains_no_eval(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            snapshot = folder / "snapshot.json"
            snapshot.write_text('["/Users/runner/login.keychain-db"]\n', encoding="utf-8")
            result = self.run_shell(
                folder,
                "source packaging/apple_keychain_search.sh; "
                f"restore_apple_user_keychains '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}'",
                FAKE_SECURITY_LISTING='"/unused"',
                FAKE_SECURITY_LOG=(folder / "security.log").as_posix(),
                FAKE_SECURITY_SET_STATUS="23",
            )
            self.assertEqual(result.returncode, 1)
            helper = (PACKAGING / "apple_keychain_search.sh").read_text(encoding="utf-8")
            self.assertNotIn("eval", helper)

    def test_restore_readback_mismatch_is_rejected_without_disclosure(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            snapshot = folder / "snapshot.json"
            canary = "/Users/runner/PRIVATE-RESTORE-CANARY.keychain-db"
            snapshot.write_text(json.dumps([canary]) + "\n", encoding="utf-8")
            result = self.run_shell(
                folder,
                "source packaging/apple_keychain_search.sh; "
                f"restore_apple_user_keychains '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}'",
                FAKE_SECURITY_LISTING='"/unused"',
                FAKE_SECURITY_LOG=(folder / "security.log").as_posix(),
                FAKE_SECURITY_READBACK_MISMATCH="1",
            )
            self.assertEqual(result.returncode, 1)
            self.assertEqual(
                result.stderr.strip(),
                "Unable to verify the restored user keychain search list.",
            )
            self.assertNotIn(canary, result.stdout + result.stderr)

    def test_empty_original_search_list_restores_as_zero_arguments(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            log = folder / "security.log"
            snapshot = folder / "snapshot.json"
            snapshot.write_text("[]\n", encoding="utf-8")
            result = self.run_shell(
                folder,
                "source packaging/apple_keychain_search.sh; "
                f"restore_apple_user_keychains '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}'",
                FAKE_SECURITY_LISTING='"/unused"',
                FAKE_SECURITY_LOG=log.as_posix(),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(log.read_text(encoding="utf-8"), "SET\n")

    def test_activation_failure_is_executable_and_bounded(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            snapshot = folder / "snapshot.json"
            snapshot.write_text(
                '["/Users/runner/login.keychain-db"]\n', encoding="utf-8"
            )
            result = self.run_shell(
                folder,
                "source packaging/apple_keychain_search.sh; "
                f"activate_apple_user_keychain '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}' '/private/ephemeral'",
                FAKE_SECURITY_LISTING='"/unused"',
                FAKE_SECURITY_LOG=(folder / "security.log").as_posix(),
                FAKE_SECURITY_SET_STATUS="19",
            )
            self.assertEqual(result.returncode, 1)
            self.assertEqual(
                result.stderr.strip(), "Unable to activate the temporary signing keychain."
            )

    def test_activation_readback_mismatch_is_rejected_without_disclosure(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            snapshot = folder / "snapshot.json"
            canary = "/Users/runner/PRIVATE-CANARY.keychain-db"
            snapshot.write_text(json.dumps([canary]) + "\n", encoding="utf-8")
            result = self.run_shell(
                folder,
                "source packaging/apple_keychain_search.sh; "
                f"activate_apple_user_keychain '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}' '/private/ephemeral'",
                FAKE_SECURITY_LISTING=f'"{canary}"',
                FAKE_SECURITY_LOG=(folder / "security.log").as_posix(),
                FAKE_SECURITY_READBACK_MISMATCH="1",
            )
            self.assertEqual(result.returncode, 1)
            self.assertEqual(
                result.stderr.strip(),
                "Unable to verify the temporary signing keychain activation.",
            )
            self.assertNotIn(canary, result.stdout + result.stderr)

    def test_persistent_restore_failure_retains_snapshot_and_never_deletes(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            log = folder / "security.log"
            snapshot = folder / "snapshot.json"
            keychain = folder / "ephemeral.keychain-db"
            snapshot.write_text('["/Users/runner/login.keychain-db"]\n', encoding="utf-8")
            keychain.touch()
            result = self.run_shell(
                folder,
                "source packaging/apple_keychain_search.sh; "
                f"restore_before_apple_keychain_delete '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}' '{keychain.as_posix()}'",
                FAKE_SECURITY_LISTING='"/unused"',
                FAKE_SECURITY_LOG=log.as_posix(),
                FAKE_SECURITY_SET_STATUS="23",
            )
            self.assertEqual(result.returncode, 1)
            self.assertTrue(snapshot.is_file())
            self.assertTrue(keychain.is_file())
            operations = log.read_text(encoding="utf-8")
            self.assertIn("SET\t/Users/runner/login.keychain-db", operations)
            self.assertIn(f"LOCK\t{keychain.as_posix()}", operations)
            self.assertNotIn("DELETE", operations)

    def test_restore_then_delete_failure_locks_and_retains_evidence(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            log = folder / "security.log"
            snapshot = folder / "snapshot.json"
            keychain = folder / "ephemeral.keychain-db"
            snapshot.write_text('["/Users/runner/login.keychain-db"]\n', encoding="utf-8")
            keychain.touch()
            result = self.run_shell(
                folder,
                "source packaging/apple_keychain_search.sh; "
                f"restore_before_apple_keychain_delete '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}' '{keychain.as_posix()}'",
                FAKE_SECURITY_LISTING='"/unused"',
                FAKE_SECURITY_LOG=log.as_posix(),
                FAKE_SECURITY_DELETE_STATUS="31",
            )
            self.assertEqual(result.returncode, 1)
            self.assertTrue(snapshot.is_file())
            self.assertTrue(keychain.is_file())
            operations = log.read_text(encoding="utf-8")
            self.assertIn("SET\t/Users/runner/login.keychain-db", operations)
            self.assertIn(f"DELETE\t{keychain.as_posix()}", operations)
            self.assertIn(f"LOCK\t{keychain.as_posix()}", operations)

    def test_already_restored_delete_failure_also_locks_keychain(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            log = folder / "security.log"
            keychain = folder / "ephemeral.keychain-db"
            keychain.touch()
            result = self.run_shell(
                folder,
                "source packaging/apple_keychain_search.sh; "
                f"delete_or_lock_apple_keychain '{tool.as_posix()}' "
                f"'{keychain.as_posix()}'",
                FAKE_SECURITY_LISTING='"/unused"',
                FAKE_SECURITY_LOG=log.as_posix(),
                FAKE_SECURITY_DELETE_STATUS="31",
            )
            self.assertEqual(result.returncode, 1)
            operations = log.read_text(encoding="utf-8")
            self.assertIn(f"DELETE\t{keychain.as_posix()}", operations)
            self.assertIn(f"LOCK\t{keychain.as_posix()}", operations)

    def test_delete_and_lock_failure_does_not_overclaim_lock(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            keychain = folder / "ephemeral.keychain-db"
            keychain.touch()
            result = self.run_shell(
                folder,
                "source packaging/apple_keychain_search.sh; "
                f"delete_or_lock_apple_keychain '{tool.as_posix()}' "
                f"'{keychain.as_posix()}'",
                FAKE_SECURITY_LISTING='"/unused"',
                FAKE_SECURITY_LOG=(folder / "security.log").as_posix(),
                FAKE_SECURITY_DELETE_STATUS="31",
                FAKE_SECURITY_LOCK_STATUS="32",
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("lock attempt also failed", result.stderr)
            self.assertNotIn("retained and locked", result.stderr)

    def test_cleanup_result_distinguishes_locked_retention_from_lock_failure(self):
        for lock_status, expected in (("0", "retained_locked"), ("32", "failed")):
            with self.subTest(lock_status=lock_status):
                with TemporaryDirectory() as temporary:
                    folder = Path(temporary)
                    tool = self.fake_security(folder)
                    keychain = folder / "ephemeral.keychain-db"
                    keychain.touch()
                    command = (
                        "source packaging/apple_keychain_search.sh; set +e; "
                        f"delete_or_lock_apple_keychain '{tool.as_posix()}' "
                        f"'{keychain.as_posix()}'; status=$?; "
                        'printf "%s" "$APPLE_KEYCHAIN_CLEANUP_RESULT"; exit "$status"'
                    )
                    result = self.run_shell(
                        folder,
                        command,
                        FAKE_SECURITY_LISTING='"/unused"',
                        FAKE_SECURITY_LOG=(folder / "security.log").as_posix(),
                        FAKE_SECURITY_DELETE_STATUS="31",
                        FAKE_SECURITY_LOCK_STATUS=lock_status,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, expected)

    def test_exit_cleanup_restores_after_a_build_failure(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tool = self.fake_security(folder)
            log = folder / "security.log"
            snapshot = folder / "snapshot.json"
            command = (
                "set -euo pipefail; source packaging/apple_keychain_search.sh; "
                "changed=false; cleanup() { status=$?; trap - EXIT; set +e; "
                "if [[ $changed == true ]]; then "
                f"restore_apple_user_keychains '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}' || status=1; fi; exit \"$status\"; }}; "
                "trap cleanup EXIT; "
                f"snapshot_apple_user_keychains '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}'; "
                "changed=true; "
                f"activate_apple_user_keychain '{tool.as_posix()}' "
                f"'{Path(sys.executable).as_posix()}' "
                f"'{(PACKAGING / 'apple_keychain_search.py').as_posix()}' "
                f"'{snapshot.as_posix()}' '/private/ephemeral'; "
                "false"
            )
            result = self.run_shell(
                folder,
                command,
                FAKE_SECURITY_LISTING='"/Users/runner/login.keychain-db"',
                FAKE_SECURITY_LOG=log.as_posix(),
            )
            self.assertEqual(result.returncode, 1)
            self.assertEqual(
                log.read_text(encoding="utf-8").splitlines(),
                [
                    "SET\t/private/ephemeral\t/Users/runner/login.keychain-db",
                    "SET\t/Users/runner/login.keychain-db",
                ],
            )


if __name__ == "__main__":
    unittest.main()
