import os
import shlex
import shutil
import stat
import subprocess
import sys
import textwrap
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"
SCRIPT = PACKAGING / "apple_keychain_native.sh"
DIAGNOSTIC_SCRIPT = PACKAGING / "apple_signing_diagnostic.py"
SPEC = spec_from_file_location("adam_native_shell_diagnostic", DIAGNOSTIC_SCRIPT)
diagnostic = module_from_spec(SPEC)
SPEC.loader.exec_module(diagnostic)


def _bash() -> str | None:
    if os.name == "nt":
        for candidate in (
            Path(r"C:\Program Files\Git\bin\bash.exe"),
            Path(r"C:\Program Files\Git\usr\bin\bash.exe"),
        ):
            if candidate.is_file():
                return str(candidate)
    return shutil.which("bash")


def _posix(path: Path) -> str:
    value = str(path.resolve())
    if os.name != "nt":
        return value
    drive, remainder = os.path.splitdrive(value)
    remainder = remainder.lstrip("\\/").replace("\\", "/")
    return f"/{drive[0].lower()}/{remainder}"


def _write_tool(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@unittest.skipUnless(_bash(), "Bash is required for the native keychain harness")
class AppleKeychainNativeHarnessTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.sequence = 0
        self.fake_bin = self.folder / "bin"
        self.fake_bin.mkdir()
        self._install_tools()

    def _install_tools(self) -> None:
        _write_tool(self.fake_bin / "uname", "printf '%s\\n' Darwin\n")
        _write_tool(self.fake_bin / "git", "printf '%s\\n' \"$GITHUB_SHA\"\n")
        _write_tool(
            self.fake_bin / "curl",
            textwrap.dedent(
                """\
                [[ ${FAKE_FAILURE:-} != issuer_fetch ]] || exit 1
                output=
                while [[ $# -gt 0 ]]; do
                    if [[ $1 == -o && $# -ge 2 ]]; then
                        output=$2
                        shift 2
                    else
                        shift
                    fi
                done
                [[ -n $output ]] || exit 1
                printf 'PINNED-ISSUER-FIXTURE' > "$output"
                """
            ),
        )
        _write_tool(
            self.fake_bin / "shasum",
            textwrap.dedent(
                """\
                cat >/dev/null
                [[ ${FAKE_FAILURE:-} != issuer_digest ]]
                """
            ),
        )
        _write_tool(
            self.fake_bin / "openssl",
            textwrap.dedent(
                """\
                case ${1:-} in
                    rand)
                        password=0123456789abcdef0123456789abcdef
                        password+=0123456789abcdef0123456789abcdef
                        printf '%s\\n' "$password"
                        ;;
                    pkey)
                        [[ ${FAKE_FAILURE:-} != p8_validate ]]
                        ;;
                    *)
                        exit 1
                        ;;
                esac
                """
            ),
        )
        _write_tool(
            self.fake_bin / "xcrun",
            textwrap.dedent(
                """\
                printf '%s\n' NOTARY_PROFILE >> "$FAKE_EVENT_LOG"
                [[ ${FAKE_FAILURE:-} != notary_profile ]]
                """
            ),
        )
        _write_tool(
            self.fake_bin / "mktemp",
            textwrap.dedent(
                """\
                [[ ${FAKE_FAILURE:-} != workspace_create ]] || exit 1
                exec /usr/bin/mktemp "$@"
                """
            ),
        )
        _write_tool(
            self.fake_bin / "security",
            textwrap.dedent(
                """\
                command=${1:-}
                shift || true
                case $command in
                    list-keychains)
                        if [[ $# -eq 2 && ${1:-} == -d && ${2:-} == user ]]; then
                            if [[ -e ${FAKE_SECURITY_STATE:-} ]]; then
                                printf '%s\n' READBACK >> "$FAKE_EVENT_LOG"
                                first=$(head -n 1 "$FAKE_SECURITY_STATE")
                                if [[ ${FAKE_FAILURE:-} == search_readback ]]; then
                                    [[ $first != *"${APPLE_KEYCHAIN:-}"* ]] || exit 1
                                fi
                                if [[ ${FAKE_FAILURE:-} == cleanup_restore_readback ]]; then
                                    [[ $first == *"${APPLE_KEYCHAIN:-}"* ]] || exit 1
                                fi
                                cat "$FAKE_SECURITY_STATE"
                            else
                                printf '%s\n' SNAPSHOT >> "$FAKE_EVENT_LOG"
                                [[ ${FAKE_FAILURE:-} != search_snapshot ]] || exit 1
                                printf '%s\n' "$FAKE_SECURITY_LISTING"
                            fi
                        elif [[ $# -ge 3 && ${1:-} == -d && ${2:-} == user &&
                                ${3:-} == -s ]]; then
                            shift 3
                            printf 'SET' >> "$FAKE_EVENT_LOG"
                            for item in "$@"; do
                                printf '\t%s' "$item" >> "$FAKE_EVENT_LOG"
                            done
                            printf '\n' >> "$FAKE_EVENT_LOG"
                            if [[ ${1:-} == "${APPLE_KEYCHAIN:-}" ]]; then
                                [[ ${FAKE_FAILURE:-} != search_activate ]] || exit 1
                            else
                                [[ ${FAKE_FAILURE:-} != cleanup_restore &&
                                   ${FAKE_FAILURE:-} != cleanup_restore_and_lock ]] ||
                                    exit 1
                            fi
                            : > "$FAKE_SECURITY_STATE"
                            if [[ ${FAKE_FAILURE:-} == search_readback_mismatch &&
                                  ${1:-} == "${APPLE_KEYCHAIN:-}" ]]; then
                                printf '  "%s"\n' /private/unexpected.keychain-db \
                                    > "$FAKE_SECURITY_STATE"
                            else
                                for item in "$@"; do
                                    printf '  "%s"\n' "$item" >> "$FAKE_SECURITY_STATE"
                                done
                            fi
                        else
                            exit 1
                        fi
                        ;;
                    create-keychain)
                        [[ ${FAKE_FAILURE:-} != keychain_create ]] || exit 1
                        keychain=${!#}
                        : > "$keychain"
                        ;;
                    set-keychain-settings)
                        [[ ${FAKE_FAILURE:-} != keychain_configure ]]
                        ;;
                    unlock-keychain)
                        [[ ${FAKE_FAILURE:-} != keychain_unlock ]]
                        ;;
                    import)
                        material=${1:-}
                        if [[ $material == *issuer.cer ]]; then
                            [[ ${FAKE_FAILURE:-} != issuer_import ]]
                        else
                            [[ ${FAKE_FAILURE:-} != identity_import ]] || exit 1
                            [[ $# -eq 9 &&
                               ${2:-} == -f &&
                               ${3:-} == pkcs12 &&
                               ${4:-} == -P &&
                               ${5:-} == "${EXPECTED_P12_PASSWORD:-}" &&
                               ${6:-} == -k &&
                               ${7:-} == "${APPLE_KEYCHAIN:-}" &&
                               ${8:-} == -T &&
                               ${9:-} == /usr/bin/codesign ]]
                        fi
                        ;;
                    set-key-partition-list)
                        [[ ${FAKE_FAILURE:-} != key_partition ]]
                        ;;
                    find-identity)
                        [[ ${FAKE_FAILURE:-} != identity_inventory ]] || exit 1
                        fingerprint=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
                        printf '  1) %s "%s"\\n' "$fingerprint" \
                            'Developer ID Application: CANARY fixture (CANARY0000)'
                        ;;
                    delete-keychain)
                        printf 'DELETE\t%s\n' "${1:-}" >> "$FAKE_EVENT_LOG"
                        if [[ ${FAKE_FAILURE:-} == cleanup_delete ||
                              ${FAKE_FAILURE:-} == cleanup_delete_and_lock ]]; then
                            exit 1
                        fi
                        rm -f -- "${1:?}"
                        ;;
                    lock-keychain)
                        printf 'LOCK\t%s\n' "${1:-}" >> "$FAKE_EVENT_LOG"
                        [[ ${FAKE_FAILURE:-} != cleanup_delete_and_lock &&
                           ${FAKE_FAILURE:-} != cleanup_restore_and_lock ]]
                        ;;
                    *)
                        exit 1
                        ;;
                esac
                """
            ),
        )
        real_python = shlex.quote(_posix(Path(sys.executable)))
        packaging = shlex.quote(_posix(PACKAGING))
        _write_tool(
            self.fake_bin / "python3",
            textwrap.dedent(
                f"""\
                real_python={real_python}
                packaging={packaging}
                first=${{1:-}}
                name=${{first##*/}}
                if [[ $first == -c &&
                      ${{2:-}} == *'from adamcontroller import __version__'* ]]; then
                    [[ ${{FAKE_FAILURE:-}} != release_context ]] || exit 1
                    printf '%s\\n' 4.2.2
                    exit 0
                fi
                case $name in
                    apple_signing_diagnostic.py)
                        exec "$real_python" "$@"
                        ;;
                    apple_secret_material.py)
                        operation=${{2:-}}
                        [[ ${{FAKE_FAILURE:-}} != "$operation" ]] || exit 1
                        exec "$real_python" "$@"
                        ;;
                    select_apple_identity.py)
                        operation=${{2:-}}
                        if [[ $operation == select ]]; then
                            cat >/dev/null
                            [[ ${{FAKE_FAILURE:-}} != identity_select ]] || exit 1
                            printf '%s' AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
                        elif [[ $operation == verify-probe ]]; then
                            for phase in identity_public_leaf probe_materialize probe_adhoc \
                                identity_probe_sign identity_probe_policy \
                                identity_probe_extract identity_probe_pin; do
                                "$real_python" \
                                    "$packaging/apple_signing_diagnostic.py" \
                                    phase "$ADAM_SIGNING_RECEIPT" "$phase" \
                                    >/dev/null || exit 1
                                printf 'PROBE_PHASE\t%s\n' "$phase" \
                                    >> "$FAKE_EVENT_LOG"
                                [[ ${{FAKE_FAILURE:-}} != "$phase" ]] || exit 1
                            done
                        else
                            exit 1
                        fi
                        ;;
                    notarize_macos_native.py)
                        for phase in input_receipt object_sign notary_submit \
                            staple reopen_verify complete; do
                            "$real_python" "$packaging/apple_signing_diagnostic.py" \
                                phase "$ADAM_SIGNING_RECEIPT" "$phase" \
                                >/dev/null || exit 1
                            printf 'NOTARIZE_PHASE\t%s\n' "$phase" \
                                >> "$FAKE_EVENT_LOG"
                            [[ ${{FAKE_FAILURE:-}} != "notarize_$phase" ]] || exit 1
                        done
                        ;;
                    *)
                        exec "$real_python" "$@"
                        ;;
                esac
                """
            ),
        )

    def _case(self, failure: str = "", *, missing_secret: bool = False):
        self.sequence += 1
        folder = self.folder / f"case-{self.sequence}"
        folder.mkdir()
        runner = folder / "runner"
        runner.mkdir()
        receipt = folder / "phase.json"
        diagnostic.initialize(receipt)

        shell = folder / "apple-keychain-native.sh"
        source = SCRIPT.read_text(encoding="utf-8")
        source = source.replace(
            "#!/usr/bin/env bash\n",
            "#!/usr/bin/env bash\n"
            f"PATH={shlex.quote(_posix(self.fake_bin))}:/usr/bin:/bin:$PATH\n",
            1,
        )
        source = source.replace(
            'script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)',
            f"script_dir={shlex.quote(_posix(PACKAGING))}",
            1,
        )
        source = source.replace(
            "security_tool=/usr/bin/security",
            'security_tool="$FAKE_SECURITY_TOOL"',
            1,
        )
        shell.write_text(source, encoding="utf-8", newline="\n")

        der_canary = "MAxCANARYAAAAAAAAAA="
        environment = {
            **os.environ,
            "PATH": str(self.fake_bin) + os.pathsep + os.environ.get("PATH", ""),
            "RUNNER_TEMP": _posix(runner),
            "ADAM_SIGNING_RECEIPT": str(receipt),
            "FAKE_SECURITY_TOOL": _posix(self.fake_bin / "security"),
            "FAKE_SECURITY_STATE": _posix(folder / "security-state.txt"),
            "FAKE_EVENT_LOG": _posix(folder / "events.log"),
            "FAKE_SECURITY_LISTING": (
                '"/Users/runner/login.keychain-db"\n'
                '"/Users/runner/Keychains/with space.keychain-db"'
            ),
            "FAKE_FAILURE": failure,
            "GITHUB_ACTIONS": "true",
            "GITHUB_REPOSITORY": "fantuz/adamaudio-controller",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REF": "refs/tags/v4.2.2",
            "GITHUB_SHA": "c" * 40,
            "MACOS_ARCH": "invalid" if failure == "architecture" else "arm64",
            "APPLE_CERTIFICATE_P12": der_canary,
            "APPLE_CERTIFICATE_PASSWORD": "PRIVATE-PASSWORD-CANARY",
            "EXPECTED_P12_PASSWORD": "PRIVATE-PASSWORD-CANARY",
            "APPLE_TEAM_ID": "CANARY0000",
            "APPLE_API_ISSUER": "12345678-1234-4234-8234-123456789abc",
            "APPLE_API_KEY_ID": "CANARY1111",
            "APPLE_API_KEY_P8": (
                "-----BEGIN PRIVATE KEY-----\n"
                f"{der_canary}\n"
                "-----END PRIVATE KEY-----\n"
            ),
        }
        if failure == "team_normalization":
            environment["APPLE_TEAM_ID"] = "invalid-team"
        if missing_secret:
            environment["APPLE_API_KEY_P8"] = ""
        result = subprocess.run(
            [_bash(), "--noprofile", "--norc", _posix(shell)],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return result, diagnostic.load(receipt), runner

    def events(self, runner: Path) -> list[str]:
        return (runner.parent / "events.log").read_text(encoding="utf-8").splitlines()

    def assert_no_canaries(self, result: subprocess.CompletedProcess[str]) -> None:
        output = result.stdout + result.stderr
        for canary in (
            "CANARY",
            "PRIVATE-PASSWORD-CANARY",
            "MAxCANARYAAAAAAAAAA=",
            "12345678-1234-4234-8234-123456789abc",
        ):
            self.assertNotIn(canary, output)

    def test_success_uses_prebuilt_inputs_and_cleans_private_workspace(self):
        result, state, runner = self._case()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            diagnostic.summary_line(runner.parent / "phase.json"),
            "ADAM_SIGNING_DIAGNOSTIC phase=complete predicate=passed "
            f"count={len(diagnostic.PHASES) - 1} cleanup=completed",
        )
        self.assertEqual(state["primary_result"], "passed")
        self.assertEqual(list(runner.iterdir()), [])
        events = self.events(runner)
        activation = next(
            event for event in events if event.startswith("SET\t")
        )
        self.assertIn("\t/Users/runner/login.keychain-db", activation)
        self.assertIn("\t/Users/runner/Keychains/with space.keychain-db", activation)
        self.assertLess(events.index("SNAPSHOT"), events.index(activation))
        self.assertLess(events.index(activation), events.index("READBACK"))
        self.assertLess(
            events.index("READBACK"),
            events.index("PROBE_PHASE\tprobe_materialize"),
        )
        self.assertLess(
            events.index("PROBE_PHASE\tprobe_adhoc"),
            events.index("PROBE_PHASE\tidentity_probe_sign"),
        )
        self.assertLess(
            events.index("PROBE_PHASE\tidentity_probe_pin"),
            events.index("NOTARIZE_PHASE\tinput_receipt"),
        )
        restore = (
            "SET\t/Users/runner/login.keychain-db"
            "\t/Users/runner/Keychains/with space.keychain-db"
        )
        self.assertLess(
            events.index("NOTARIZE_PHASE\tcomplete"), events.index(restore)
        )
        self.assertLess(events.index(restore), events.index(next(
            event for event in events if event.startswith("DELETE\t")
        )))
        self.assert_no_canaries(result)

    def test_fake_helpers_remain_compatible_with_macos_bash_3(self):
        source = (self.fake_bin / "python3").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"\$\{[^}]+(?:\^\^|,,)\}")

    def test_fixed_receipts_cover_early_and_phase_failures(self):
        cases = (
            ("release_context", False, "release_context"),
            ("architecture", False, "architecture"),
            ("", True, "secret_presence"),
            ("team_normalization", False, "team_normalization"),
            ("identifiers", False, "identifier_validation"),
            ("workspace_create", False, "workspace_create"),
            ("p12", False, "p12_decode"),
            ("p8", False, "p8_decode"),
            ("p8_validate", False, "p8_validate"),
            ("issuer_fetch", False, "issuer_fetch"),
            ("issuer_digest", False, "issuer_digest"),
            ("keychain_create", False, "keychain_create"),
            ("keychain_configure", False, "keychain_create"),
            ("issuer_import", False, "issuer_import"),
            ("identity_import", False, "identity_import"),
            ("key_partition", False, "key_partition"),
            ("identity_inventory", False, "identity_inventory"),
            ("identity_select", False, "identity_select"),
            ("search_snapshot", False, "search_snapshot"),
            ("search_activate", False, "search_activate"),
            ("search_readback", False, "search_activate"),
            ("search_readback_mismatch", False, "search_activate"),
            ("identity_public_leaf", False, "identity_public_leaf"),
            ("probe_materialize", False, "probe_materialize"),
            ("probe_adhoc", False, "probe_adhoc"),
            ("identity_probe_sign", False, "identity_probe_sign"),
            ("identity_probe_policy", False, "identity_probe_policy"),
            ("identity_probe_extract", False, "identity_probe_extract"),
            ("identity_probe_pin", False, "identity_probe_pin"),
            ("notary_profile", False, "notary_profile"),
            ("notarize_input_receipt", False, "input_receipt"),
            ("notarize_object_sign", False, "object_sign"),
            ("notarize_notary_submit", False, "notary_submit"),
            ("notarize_staple", False, "staple"),
            ("notarize_reopen_verify", False, "reopen_verify"),
            ("notarize_complete", False, "complete"),
        )
        for failure, missing, expected_phase in cases:
            with self.subTest(failure=failure or "missing_secret"):
                result, state, runner = self._case(
                    failure, missing_secret=missing
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(state["phase"], expected_phase)
                self.assertEqual(state["primary_result"], "failed")
                self.assertEqual(state["cleanup"], "completed")
                self.assertEqual(list(runner.iterdir()), [])
                self.assert_no_canaries(result)

    def test_activation_failure_restores_exact_list_before_delete(self):
        result, state, runner = self._case("search_activate")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state["phase"], "search_activate")
        self.assertEqual(state["cleanup"], "completed")
        events = self.events(runner)
        activation = next(event for event in events if event.startswith("SET\t"))
        restore = (
            "SET\t/Users/runner/login.keychain-db"
            "\t/Users/runner/Keychains/with space.keychain-db"
        )
        self.assertIn("adam.keychain-db", activation)
        self.assertIn(restore, events)
        self.assertLess(events.index(activation), events.index(restore))
        self.assertLess(
            events.index(restore),
            events.index(next(event for event in events if event.startswith("DELETE\t"))),
        )
        self.assert_no_canaries(result)

    def test_activation_readback_mismatch_restores_before_delete(self):
        result, state, runner = self._case("search_readback_mismatch")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state["phase"], "search_activate")
        self.assertEqual(state["cleanup"], "completed")
        events = self.events(runner)
        self.assertIn("READBACK", events)
        restore = (
            "SET\t/Users/runner/login.keychain-db"
            "\t/Users/runner/Keychains/with space.keychain-db"
        )
        self.assertIn(restore, events)
        self.assertLess(events.index("READBACK"), events.index(restore))
        self.assertLess(
            events.index(restore),
            events.index(next(event for event in events if event.startswith("DELETE\t"))),
        )
        self.assert_no_canaries(result)

    def test_cleanup_failure_retains_only_locked_nonsecret_evidence(self):
        result, state, runner = self._case("cleanup_delete")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state["phase"], "complete")
        self.assertEqual(state["primary_result"], "passed")
        self.assertEqual(state["cleanup"], "retained_locked")
        retained = list(runner.glob("adam-signing.*"))
        self.assertEqual(len(retained), 1)
        self.assertTrue((retained[0] / "adam.keychain-db").is_file())
        self.assertFalse((retained[0] / "identity.p12").exists())
        self.assertFalse((retained[0] / "notary.p8").exists())
        self.assert_no_canaries(result)

    def test_restore_readback_failure_locks_and_retains_keychain(self):
        result, state, runner = self._case("cleanup_restore_readback")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state["phase"], "complete")
        self.assertEqual(state["primary_result"], "passed")
        self.assertEqual(state["cleanup"], "retained_locked")
        retained = list(runner.glob("adam-signing.*"))
        self.assertEqual(len(retained), 1)
        self.assertTrue((retained[0] / "adam.keychain-db").is_file())
        events = self.events(runner)
        self.assertIn("LOCK", "\n".join(events))
        self.assert_no_canaries(result)

    def test_cleanup_delete_and_lock_failure_is_bounded(self):
        result, state, runner = self._case("cleanup_delete_and_lock")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state["phase"], "complete")
        self.assertEqual(state["primary_result"], "passed")
        self.assertEqual(state["cleanup"], "failed")
        retained = list(runner.glob("adam-signing.*"))
        self.assertEqual(len(retained), 1)
        self.assertFalse((retained[0] / "identity.p12").exists())
        self.assertFalse((retained[0] / "notary.p8").exists())
        self.assert_no_canaries(result)

    def test_restore_failure_locks_and_retains_snapshot_without_delete(self):
        result, state, runner = self._case("cleanup_restore")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state["phase"], "complete")
        self.assertEqual(state["primary_result"], "passed")
        self.assertEqual(state["cleanup"], "retained_locked")
        retained = list(runner.glob("adam-signing.*"))
        self.assertEqual(len(retained), 1)
        self.assertTrue((retained[0] / "adam.keychain-db").is_file())
        self.assertTrue((retained[0] / "user-keychains.json").is_file())
        events = self.events(runner)
        self.assertTrue(any(event.startswith("LOCK\t") for event in events))
        self.assertFalse(any(event.startswith("DELETE\t") for event in events))
        self.assert_no_canaries(result)

    def test_restore_and_lock_failure_reports_failed_cleanup(self):
        result, state, runner = self._case("cleanup_restore_and_lock")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state["phase"], "complete")
        self.assertEqual(state["primary_result"], "passed")
        self.assertEqual(state["cleanup"], "failed")
        retained = list(runner.glob("adam-signing.*"))
        self.assertEqual(len(retained), 1)
        self.assertTrue((retained[0] / "user-keychains.json").is_file())
        self.assert_no_canaries(result)

    def test_shell_uses_bounded_search_lifecycle_without_building(self):
        source = SCRIPT.read_text(encoding="utf-8")
        for forbidden in (
            "portable_cli.py",
            "python3 packaging/macos_native.py",
        ):
            self.assertNotIn(forbidden, source)
        for required in (
            "snapshot_apple_user_keychains",
            "activate_apple_user_keychain",
            "restore_before_apple_keychain_delete",
            "search_list_changed=true",
            "mark_phase search_snapshot",
            "mark_phase search_activate",
        ):
            self.assertIn(required, source)
        self.assertLess(
            source.index("search_list_changed=true"),
            source.index("activate_apple_user_keychain"),
        )
        self.assertLess(
            source.index("activate_apple_user_keychain"),
            source.index("select_apple_identity.py\" verify-probe"),
        )
        self.assertLess(
            source.index("select_apple_identity.py\" verify-probe"),
            source.index("notarize_macos_native.py"),
        )
        self.assertIn('security_tool=/usr/bin/security', source)
        self.assertIn('--keychain "$APPLE_KEYCHAIN"', source)


if __name__ == "__main__":
    unittest.main()
