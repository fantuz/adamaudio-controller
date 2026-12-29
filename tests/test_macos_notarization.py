import io
import json
import os
import shutil
import stat
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

_ROOT = Path(__file__).resolve().parents[1]
_PACKAGING = _ROOT / "packaging"
_MAC_SPEC = spec_from_file_location("macos_native", _PACKAGING / "macos_native.py")
macos_native = module_from_spec(_MAC_SPEC)
_MAC_SPEC.loader.exec_module(macos_native)
_IDENTITY_SPEC = spec_from_file_location(
    "select_apple_identity", _PACKAGING / "select_apple_identity.py"
)
apple_identity = module_from_spec(_IDENTITY_SPEC)
_IDENTITY_SPEC.loader.exec_module(apple_identity)
_DIAGNOSTIC_SPEC = spec_from_file_location(
    "apple_signing_diagnostic", _PACKAGING / "apple_signing_diagnostic.py"
)
signing_diagnostic = module_from_spec(_DIAGNOSTIC_SPEC)
_DIAGNOSTIC_SPEC.loader.exec_module(signing_diagnostic)
with patch.dict(
    "sys.modules",
    macos_native=macos_native,
    select_apple_identity=apple_identity,
    apple_signing_diagnostic=signing_diagnostic,
):
    _NOTARY_SPEC = spec_from_file_location(
        "adam_notarize_macos_native", _PACKAGING / "notarize_macos_native.py"
    )
    notarize = module_from_spec(_NOTARY_SPEC)
    _NOTARY_SPEC.loader.exec_module(notarize)


class NativeMacNotarizationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        project = self.root / "project"
        (project / "docs").mkdir(parents=True)
        (project / "LICENSE").write_text("fixture license", encoding="utf-8")
        (project / "docs/NATIVE-MACOS.md").write_text("fixture guide", encoding="utf-8")
        self.enterContext(patch.object(macos_native, "ROOT", project))

    def executable(self, name):
        path = self.root / name
        path.write_bytes(name.encode())
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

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
        self.skipTest("Bash is unavailable for the executable signing-format test.")

    def archive(self):
        app = macos_native.stage_app(
            self.executable("swift"),
            self.executable("adamctl"),
            self.root / f"{macos_native.APP_NAME}.app",
            macos_native.VERSION,
        )
        output = self.root / "preview.zip"
        with ZipFile(output, "w") as archive:
            for path in app.rglob("*"):
                name = path.relative_to(app.parent).as_posix()
                if path.is_dir():
                    archive.writestr(name + "/", b"")
                else:
                    info = ZipInfo(name)
                    info.external_attr = path.stat().st_mode << 16
                    archive.writestr(info, path.read_bytes())
        return output

    def test_identity_requires_derived_fingerprint_pinned_team_and_real_keychain(self):
        keychain = self.root / "temporary.keychain-db"
        keychain.touch()
        valid = {
            "ADAM_DEVELOPER_ID_FINGERPRINT": "A" * 40,
            "APPLE_TEAM_ID": "Z5RR42UDV5",
            "APPLE_KEYCHAIN": str(keychain),
        }
        with patch.dict(os.environ, valid, clear=True):
            fingerprint, team, leaf, found, requirement = notarize.signing_environment()
        self.assertEqual(fingerprint, "A" * 40)
        self.assertEqual(team, "Z5RR42UDV5")
        self.assertEqual(
            leaf,
            "86EAC0EE821EE3508FA38CC2CB1B5AD21C18186673B848718BCEEE9DB5C266F6",
        )
        self.assertEqual(found, keychain)
        self.assertIn("Z5RR42UDV5", requirement)
        self.assertIn("1.2.840.113635.100.6.2.6", requirement)
        self.assertIn("1.2.840.113635.100.6.1.13", requirement)
        for changed in (
            {**valid, "ADAM_DEVELOPER_ID_FINGERPRINT": "short"},
            {**valid, "APPLE_TEAM_ID": "lowercase"},
            {**valid, "APPLE_KEYCHAIN": "relative"},
        ):
            with patch.dict(os.environ, changed, clear=True):
                with self.assertRaisesRegex(ValueError, "Invalid Developer ID"):
                    notarize.signing_environment()

    def test_extract_rejects_links_and_parent_entries(self):
        archive = self.archive()
        extracted = self.root / "extracted"
        app = notarize.extract_app(archive, extracted)
        self.assertEqual(macos_native.verify_layout(app)["bundle_id"], macos_native.BUNDLE_ID)

        unsafe = self.root / "unsafe.zip"
        with ZipFile(unsafe, "w") as output:
            output.writestr(f"{macos_native.APP_NAME}.app/../outside", b"bad")
        with self.assertRaisesRegex(ValueError, "Unsafe or unexpected"):
            notarize.extract_app(unsafe, self.root / "unsafe")

        linked = self.root / "linked.zip"
        with ZipFile(linked, "w") as output:
            info = ZipInfo(f"{macos_native.APP_NAME}.app/Contents/Helpers/adamctl")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            output.writestr(info, b"/outside")
        with self.assertRaisesRegex(ValueError, "Linked native preview"):
            notarize.extract_app(linked, self.root / "linked")

        extra = self.root / "extra.zip"
        with ZipFile(extra, "w") as output:
            output.writestr(f"{macos_native.APP_NAME}.app/Contents/unexpected", b"bad")
        with self.assertRaisesRegex(ValueError, "Unexpected file"):
            notarize.extract_app(extra, self.root / "extra")

        missing = self.root / "missing-helper.zip"
        with ZipFile(archive) as source, ZipFile(missing, "w") as output:
            for entry in source.infolist():
                if not entry.filename.endswith("Contents/Helpers/adamctl"):
                    output.writestr(entry, source.read(entry))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            notarize.extract_app(missing, self.root / "missing")

    def test_extract_enforces_entry_and_size_bounds(self):
        root = f"{macos_native.APP_NAME}.app/Contents/Resources"
        too_many = self.root / "too-many.zip"
        with ZipFile(too_many, "w") as output:
            for number in range(3):
                output.writestr(f"{root}/{number}", b"x")
        with patch.object(notarize, "MAX_ARCHIVE_ENTRIES", 2):
            with self.assertRaisesRegex(ValueError, "too many entries"):
                notarize.extract_app(too_many, self.root / "many")

        large = self.root / "large.zip"
        with ZipFile(large, "w") as output:
            output.writestr(f"{root}/large", b"xxx")
        with patch.object(notarize, "MAX_ARCHIVE_FILE", 2):
            with self.assertRaisesRegex(ValueError, "member is too large"):
                notarize.extract_app(large, self.root / "large")
        with patch.object(notarize, "MAX_ARCHIVE_TOTAL", 2):
            with self.assertRaisesRegex(ValueError, "archive is too large"):
                notarize.extract_app(large, self.root / "total")

    def test_submit_accepts_only_accepted_uuid(self):
        app = self.root / "Preview.app"
        app.mkdir()
        keychain = self.root / "keychain"
        keychain.touch()
        accepted = {"status": "Accepted", "id": "a1234567-1234-4567-8901-0123456789ab"}
        with (
            patch.object(notarize, "native"),
            patch.object(notarize, "output", return_value=json.dumps(accepted)) as command,
            patch("builtins.print"),
        ):
            result = notarize.submit(app, keychain)
        self.assertEqual(result, accepted["id"])
        args = command.call_args.args
        self.assertEqual(args[:3], ("/usr/bin/xcrun", "notarytool", "submit"))
        self.assertIn(notarize.NOTARY_PROFILE, args)
        self.assertIn(keychain, args)

        for response in (
            {"status": "Invalid", "id": accepted["id"]},
            {"status": "Accepted", "id": "not-a-uuid"},
        ):
            with (
                patch.object(notarize, "native"),
                patch.object(notarize, "output", return_value=json.dumps(response)),
            ):
                with self.assertRaisesRegex(ValueError, "Apple"):
                    notarize.submit(app, keychain)

    def test_signs_and_verifies_each_object_then_deep_verifies(self):
        app = self.root / "Preview.app"
        (app / "Contents/Helpers").mkdir(parents=True)
        (app / "Contents/MacOS").mkdir()
        (app / "Contents/Helpers/adamctl").touch()
        (app / "Contents/MacOS" / macos_native.EXECUTABLE).touch()
        calls = []
        with patch.object(
            notarize, "quiet_native", side_effect=lambda *args: calls.append(args)
        ):
            notarize.sign(app, "A" * 40, self.root / "keychain", "requirement")
        signing = calls[0], calls[2], calls[4]
        self.assertEqual(signing[0][-1], app / "Contents/Helpers/adamctl")
        self.assertEqual(signing[1][-1], app / "Contents/MacOS" / macos_native.EXECUTABLE)
        self.assertEqual(signing[2][-1], app)
        self.assertTrue(all("runtime" in call and "--timestamp" in call for call in signing))
        self.assertTrue(all("--deep" not in call for call in signing))
        for verification in (calls[1], calls[3], calls[5]):
            self.assertIn("-R=requirement", verification)
            self.assertNotIn("--deep", verification)
        self.assertIn("--deep", calls[6])

    def test_architecture_requires_one_matching_slice(self):
        app = self.root / "Preview.app"
        (app / "Contents/Helpers").mkdir(parents=True)
        (app / "Contents/MacOS").mkdir()
        (app / "Contents/Helpers/adamctl").touch()
        (app / "Contents/MacOS" / macos_native.EXECUTABLE).touch()
        with patch.object(notarize, "output", return_value="x86_64"):
            notarize.verify_architecture(app, "x86_64")
        with patch.object(notarize, "output", return_value="arm64 x86_64"):
            with self.assertRaisesRegex(ValueError, "architecture"):
                notarize.verify_architecture(app, "x86_64")

    def test_notarize_rejects_wrong_receipt_and_nonempty_output(self):
        archive = self.archive()
        source_sha = "a" * 40
        receipt = {
            "format": "adamaudio-controller/native-preview-receipt",
            "version": macos_native.VERSION,
            "source_sha": source_sha,
            "architecture": "x86_64",
            "archive_sha256": "0" * 64,
        }
        receipt_path = archive.with_suffix(".json")
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        with (
            patch.object(notarize.sys, "platform", "darwin"),
            patch.object(notarize, "output", return_value=source_sha),
        ):
            with self.assertRaisesRegex(ValueError, "receipt or checksum"):
                notarize.notarize(archive, self.root / "output", macos_native.VERSION, source_sha)

        receipt["archive_sha256"] = macos_native.digest(archive)
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        occupied = self.root / "occupied"
        occupied.mkdir()
        (occupied / "old").write_text("old", encoding="utf-8")
        with (
            patch.object(notarize.sys, "platform", "darwin"),
            patch.object(notarize, "output", return_value=source_sha),
        ):
            with self.assertRaisesRegex(ValueError, "new or empty"):
                notarize.notarize(archive, occupied, macos_native.VERSION, source_sha)

    def test_verification_fails_without_ticket_or_gatekeeper_acceptance(self):
        app = macos_native.stage_app(
            self.executable("swift-verify"),
            self.executable("helper-verify"),
            self.root / "Verify.app",
            macos_native.VERSION,
        )

        def missing_ticket(*args, **_kwargs):
            if "stapler" in args:
                raise subprocess.CalledProcessError(1, args)

        with patch.object(notarize, "quiet_native", side_effect=missing_ticket):
            with self.assertRaises(subprocess.CalledProcessError):
                notarize.verify_notarized(app, "requirement")

        def gatekeeper_refusal(*args, **_kwargs):
            if args and args[0] == "/usr/sbin/spctl":
                raise subprocess.CalledProcessError(1, args)

        with (
            patch.object(notarize, "quiet_native", side_effect=gatekeeper_refusal),
            patch.object(
                macos_native,
                "helper_smoke",
                return_value={"state": {"gain_db": -0.5}},
            ),
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                notarize.verify_notarized(app, "requirement")

    def test_gatekeeper_identity_output_is_captured_behind_generic_error(self):
        canary = "Developer ID Application: PRIVATE SUBJECT (TEAMID1234)"
        failure = subprocess.CalledProcessError(
            1, ["/usr/sbin/spctl"], output=canary, stderr=canary
        )
        with patch.object(notarize.subprocess, "run", side_effect=failure):
            with self.assertRaisesRegex(ValueError, "signing or verification") as caught:
                notarize.quiet_native("/usr/sbin/spctl", "--verbose=4", "/private/app")
        self.assertNotIn(canary, str(caught.exception))

    def test_native_and_output_failures_capture_raw_tool_canaries(self):
        canary = "PRIVATE-NOTARY-TOOL-CANARY /private/runner/path"
        failure = subprocess.CalledProcessError(
            1, ["notarytool", canary], output=canary, stderr=canary
        )
        with patch.object(notarize.subprocess, "run", side_effect=failure):
            with self.assertRaisesRegex(ValueError, "operation failed") as caught:
                notarize.native("notarytool", canary)
        self.assertNotIn(canary, str(caught.exception))
        with patch.object(notarize.subprocess, "check_output", side_effect=failure):
            with self.assertRaisesRegex(ValueError, "operation failed") as caught:
                notarize.output("notarytool", canary)
        self.assertNotIn(canary, str(caught.exception))

    def test_cli_failure_is_generic_and_never_echoes_uuid_or_path(self):
        canary_uuid = "a1234567-1234-4567-8901-0123456789ab"
        canary_path = self.root / "PRIVATE-CANARY.app"
        argv = [
            "notarize_macos_native.py",
            "--archive",
            str(canary_path),
            "--output",
            str(self.root / "PRIVATE-OUTPUT"),
            "--version",
            macos_native.VERSION,
            "--source-sha",
            "a" * 40,
        ]
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(sys, "argv", argv),
            patch.object(
                notarize,
                "notarize",
                side_effect=ValueError(f"{canary_uuid} {canary_path}"),
            ),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            status = notarize.main()
        self.assertEqual(status, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(
            stderr.getvalue().strip(),
            "Native preview signing, notarization or verification failed.",
        )
        self.assertNotIn(canary_uuid, stderr.getvalue())
        self.assertNotIn(str(canary_path), stderr.getvalue())

    def test_workflow_uses_protected_tag_only_signing_environment(self):
        workflow = (_ROOT / ".github/workflows/native-macos-notarize.yml").read_text(
            encoding="utf-8"
        )
        global_header, jobs = workflow.split("jobs:", 1)
        preflight, after_preflight = jobs.split("  notarize:", 1)
        notarize, assemble = after_preflight.split("  assemble:", 1)
        notarize_header = notarize.split("    steps:", 1)[0]
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("permissions:\n  contents: read", global_header)
        self.assertIn("permissions:\n      contents: write", preflight)
        self.assertNotIn("contents: write", notarize)
        self.assertIn("permissions:\n      contents: write", assemble)
        self.assertEqual(workflow.count("      contents: write"), 2)
        self.assertIn('[[ "$GITHUB_REF" == "refs/tags/$tag" ]]', workflow)
        self.assertIn('[[ "$(git log -1 --format=%s)" == "Release $tag "* ]]', workflow)
        self.assertIn('gh release view "$tag" --json isDraft,targetCommitish', preflight)
        self.assertIn("'.isDraft and .targetCommitish == $sha'", preflight)
        self.assertIn("environment: apple-signing", workflow)
        self.assertIn(
            "ADAM_SIGNING_RECEIPT: ${{ runner.temp }}/adam-signing-phase.json",
            workflow,
        )
        _, after_initialize = workflow.split(
            "      - name: Initialize protected phase receipt", 1
        )
        initialize_step, after_initialize = after_initialize.split(
            "      - name: Build, sign, notarize and reopen the native preview", 1
        )
        protected_step, after_protected = after_initialize.split(
            "      - name: Report protected phase predicate", 1
        )
        summary_step, upload_step = after_protected.split(
            "      - uses: actions/upload-artifact@v7", 1
        )
        self.assertNotIn("${{ secrets.", initialize_step)
        self.assertEqual(protected_step.count("${{ secrets."), 6)
        self.assertNotIn("${{ secrets.", summary_step)
        self.assertIn("if: always()", summary_step)
        self.assertIn("apple_signing_diagnostic.py initialize", initialize_step)
        self.assertIn("apple_signing_diagnostic.py summarize", summary_step)
        self.assertNotIn(
            "ADAM_SIGNING_RECEIPT", upload_step.split("  assemble:", 1)[0]
        )
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertIn("Assemble complete private release draft", workflow)
        self.assertNotIn("--draft=false", workflow)
        for secret in (
            "APPLE_CERTIFICATE_P12",
            "APPLE_CERTIFICATE_PASSWORD",
            "APPLE_TEAM_ID",
            "APPLE_API_ISSUER",
            "APPLE_API_KEY_ID",
            "APPLE_API_KEY_P8",
        ):
            self.assertNotIn(f"secrets.{secret}", notarize_header)
            self.assertIn(f"{secret}: ${{{{ secrets.{secret} }}}}", workflow)
        self.assertNotIn("APPLE_SIGN_ID", workflow)
        self.assertEqual(workflow.count("${{ secrets."), 6)
        self.assertNotIn("set -x", workflow)
        self.assertNotIn("printenv", workflow)

        build_workflow = (_ROOT / ".github/workflows/build.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("packaging/release.py --standard", build_workflow)
        self.assertIn("Stage GitHub release draft", build_workflow)
        self.assertNotIn("--draft=false", build_workflow)

    def test_signing_script_derives_identity_and_restores_search_list(self):
        script = (_PACKAGING / "apple_keychain_native.sh").read_text(encoding="utf-8")
        self.assertIn('printf \'%s\\n\' "$APPLE_API_KEY_P8"', script)
        self.assertIn('openssl pkey -in "$private/notary.p8" -noout -check', script)
        self.assertIn(
            'openssl pkey -in "$private/notary.p8" -noout -check >/dev/null 2>&1',
            script,
        )
        self.assertIn(
            '--key-id "$APPLE_API_KEY_ID" --issuer "$APPLE_API_ISSUER" >/dev/null 2>&1',
            script,
        )
        self.assertIn("packaging/portable_cli.py >/dev/null 2>&1", script)
        self.assertIn(
            'mktemp -d "$RUNNER_TEMP/adam-signing.XXXXXXXX" 2>/dev/null', script
        )
        self.assertIn(
            'rm -f "$private/identity.p12" >/dev/null 2>&1', script
        )
        self.assertIn('rm -f "$private/notary.p8" >/dev/null 2>&1', script)
        self.assertNotIn('"$APPLE_API_KEY_P8" | base64', script)
        self.assertIn('source "$script_dir/apple_team_id.sh"', script)
        self.assertIn('source "$script_dir/apple_keychain_search.sh"', script)
        self.assertIn("normalize_apple_team_id", script)
        self.assertIn("select_apple_identity.py\" select", script)
        self.assertIn("verify-probe", script)
        self.assertIn("snapshot_apple_user_keychains", script)
        self.assertIn("activate_apple_user_keychain", script)
        self.assertLess(
            script.index("search_list_changed=true"),
            script.rindex("activate_apple_user_keychain"),
        )
        self.assertIn("restore_before_apple_keychain_delete", script)
        self.assertIn("restore_apple_user_keychains", script)
        self.assertIn("trap cleanup EXIT", script)
        self.assertLess(
            script.index("trap cleanup EXIT"), script.index("mark_phase release_context")
        )
        self.assertIn("keychain_created=false", script)
        self.assertIn("keychain_created=true", script)
        self.assertLess(
            script.index("security create-keychain"),
            script.index("keychain_created=true"),
        )
        self.assertLess(
            script.index("keychain_created=true"),
            script.index("security set-keychain-settings"),
        )
        self.assertIn("LC_ALL=C", script)
        self.assertIn('select_apple_identity.py" confirm', script)
        self.assertNotIn("APPLE_SIGN_ID", script)
        self.assertIn(
            "cleanup_result=${APPLE_KEYCHAIN_CLEANUP_RESULT:-failed}", script
        )
        self.assertIn('if ! rm -f "$private/identity.p12" "$private/notary.p8"', script)
        credential_cleanup = script.split(
            'if ! rm -f "$private/identity.p12" "$private/notary.p8"', 1
        )[1].split("; then", 1)[0]
        self.assertIn(">/dev/null 2>&1", credential_cleanup)
        self.assertNotIn('rmdir "$private" || true', script)
        self.assertIn('rmdir "$private" >/dev/null 2>&1', script)
        for secret in (
            "APPLE_CERTIFICATE_P12",
            "APPLE_CERTIFICATE_PASSWORD",
            "APPLE_TEAM_ID",
            "APPLE_API_ISSUER",
            "APPLE_API_KEY_ID",
            "APPLE_API_KEY_P8",
        ):
            self.assertIn(f"-z ${{{secret}:-}}", script)
        for active in (
            "apple_team_id.sh",
            "select_apple_identity.py",
            "notarize_macos_native.py",
        ):
            self.assertNotIn(
                "APPLE_SIGN_ID", (_PACKAGING / active).read_text(encoding="utf-8")
            )

    def test_signing_team_format_normalizes_only_copy_artifacts(self):
        env = {
            **os.environ,
            "APPLE_TEAM_ID": "\u00a0\u2066TEAMID1234\u2069\r\n",
            "APPLE_SIGNING_PYTHON": Path(sys.executable).as_posix(),
        }
        result = subprocess.run(
            [
                self.bash(),
                "-c",
                'source packaging/apple_team_id.sh; '
                'normalize_apple_team_id "$APPLE_SIGNING_PYTHON"; '
                '[[ "$APPLE_TEAM_ID" == "TEAMID1234" ]]',
            ],
            cwd=_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_signing_team_format_rejects_malformed_values_without_echo(self):
        for team in ("teamid1234", "TEAM-ID1234", "TEAM:ID1234", "TEAMID12\x01"):
            with self.subTest(team=repr(team)):
                result = subprocess.run(
                    [
                        self.bash(),
                        "-c",
                        "source packaging/apple_team_id.sh; "
                        'normalize_apple_team_id "$APPLE_SIGNING_PYTHON"',
                    ],
                    cwd=_ROOT,
                    env={
                        **os.environ,
                        "APPLE_TEAM_ID": team,
                        "APPLE_SIGNING_PYTHON": Path(sys.executable).as_posix(),
                    },
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn("APPLE_TEAM_ID must be 10 uppercase", result.stderr)
                self.assertNotIn(team, result.stderr)


if __name__ == "__main__":
    unittest.main()
