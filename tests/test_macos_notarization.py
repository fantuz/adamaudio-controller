import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import textwrap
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
            root = ZipInfo(f"{macos_native.APP_NAME}.app/")
            root.external_attr = (stat.S_IFDIR | 0o755) << 16
            archive.writestr(root, b"")
            for path in app.rglob("*"):
                name = path.relative_to(app.parent).as_posix()
                if path.is_dir():
                    archive.writestr(name + "/", b"")
                else:
                    info = ZipInfo(name)
                    info.external_attr = path.stat().st_mode << 16
                    archive.writestr(info, path.read_bytes())
        return output

    def receipt(self, archive, source_sha="a" * 40, architecture="x86_64"):
        app = self.root / f"{macos_native.APP_NAME}.app"
        return {
            **macos_native.verify_layout(app),
            "architecture": architecture,
            "source_sha": source_sha,
            "archive_sha256": macos_native.digest(archive),
            "signing": "ad-hoc",
        }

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

        root_file = self.root / "root-file.zip"
        with ZipFile(root_file, "w") as output:
            info = ZipInfo(f"{macos_native.APP_NAME}.app")
            info.external_attr = (stat.S_IFREG | 0o755) << 16
            output.writestr(info, b"not a directory")
        with self.assertRaisesRegex(ValueError, "Unexpected file"):
            notarize.extract_app(root_file, self.root / "root-file")

        root_link = self.root / "root-link.zip"
        with ZipFile(root_link, "w") as output:
            info = ZipInfo(f"{macos_native.APP_NAME}.app/")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            output.writestr(info, b"outside")
        with self.assertRaisesRegex(ValueError, "Linked native preview directory"):
            notarize.extract_app(root_link, self.root / "root-link")

        duplicate_root = self.root / "duplicate-root.zip"
        with ZipFile(duplicate_root, "w") as output:
            info = ZipInfo(f"{macos_native.APP_NAME}.app/")
            info.external_attr = (stat.S_IFDIR | 0o755) << 16
            output.writestr(info, b"")
            with self.assertWarns(UserWarning):
                output.writestr(info, b"")
        with self.assertRaisesRegex(ValueError, "Unsafe or unexpected"):
            notarize.extract_app(duplicate_root, self.root / "duplicate-root")

        alternate_root = self.root / "alternate-root.zip"
        with ZipFile(alternate_root, "w") as output:
            info = ZipInfo("Other Preview.app/")
            info.external_attr = (stat.S_IFDIR | 0o755) << 16
            output.writestr(info, b"")
        with self.assertRaisesRegex(ValueError, "Unsafe or unexpected"):
            notarize.extract_app(alternate_root, self.root / "alternate-root")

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

    def test_notarize_hashes_submission_id_before_writing_evidence(self):
        archive = self.archive()
        source_sha = "a" * 40
        receipt = self.receipt(archive, source_sha)
        archive.with_suffix(".json").write_text(
            json.dumps(receipt), encoding="utf-8"
        )
        submission_id = "a1234567-1234-4567-8901-0123456789ab"
        submission_hash = hashlib.sha256(submission_id.encode("ascii")).hexdigest()
        checked = macos_native.verify_layout(
            self.root / f"{macos_native.APP_NAME}.app"
        )

        def write_signed_archive(_app, output):
            output.write_bytes(b"signed-native-preview")

        with (
            patch.object(notarize.sys, "platform", "darwin"),
            patch.object(notarize, "output", return_value=source_sha),
            patch.object(signing_diagnostic, "advance_from_environment"),
            patch.object(notarize, "verify_architecture"),
            patch.object(
                notarize,
                "signing_environment",
                return_value=(
                    "A" * 40,
                    "Z5RR42UDV5",
                    "B" * 64,
                    self.root / "temporary.keychain-db",
                    "requirement",
                ),
            ),
            patch.object(notarize, "sign"),
            patch.object(notarize, "submit", return_value=submission_id),
            patch.object(notarize, "native"),
            patch.object(
                macos_native, "archive", side_effect=write_signed_archive
            ),
            patch.object(notarize, "verify_notarized", return_value=checked),
        ):
            result = notarize.notarize(
                archive,
                self.root / "signed-output",
                macos_native.VERSION,
                source_sha,
            )

        written = result.with_suffix(".json").read_text(encoding="utf-8")
        evidence = json.loads(written)
        self.assertEqual(
            evidence["notarization"],
            {
                "id_sha256": submission_hash,
                "status": "Accepted",
                "stapled": True,
            },
        )
        self.assertNotIn(submission_id, written)
        self.assertNotIn("id", evidence["notarization"])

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

    def test_input_preflight_rejects_a_different_expected_architecture(self):
        archive = self.archive()
        source_sha = "a" * 40
        archive.with_suffix(".json").write_text(
            json.dumps(self.receipt(archive, source_sha, architecture="x86_64")),
            encoding="utf-8",
        )
        with (
            patch.object(notarize, "output", return_value=source_sha),
            patch.object(notarize, "verify_architecture") as architecture_check,
        ):
            with self.assertRaisesRegex(ValueError, "receipt or checksum"):
                notarize.verify_input_archive(
                    archive,
                    macos_native.VERSION,
                    source_sha,
                    expected_architecture="arm64",
                )
        architecture_check.assert_not_called()

    def test_input_preflight_rejects_wrong_receipt_fields_before_architecture(self):
        archive = self.archive()
        source_sha = "a" * 40
        mutations = {
            "format": "different/native-preview-receipt",
            "schema": True,
            "version": "0.0.0",
            "bundle_id": "example.invalid.preview",
            "minimum_macos": "14.0",
            "source_sha": "b" * 40,
            "architecture": "ppc64",
            "archive_sha256": "0" * 64,
            "signing": "developer-id",
        }
        for field, value in mutations.items():
            with self.subTest(field=field):
                receipt = self.receipt(archive, source_sha, architecture="x86_64")
                receipt[field] = value
                archive.with_suffix(".json").write_text(
                    json.dumps(receipt), encoding="utf-8"
                )
                with (
                    patch.object(notarize, "output", return_value=source_sha),
                    patch.object(notarize, "verify_architecture") as architecture_check,
                ):
                    with self.assertRaisesRegex(ValueError, "receipt or checksum"):
                        notarize.verify_input_archive(
                            archive,
                            macos_native.VERSION,
                            source_sha,
                            expected_architecture="x86_64",
                        )
                architecture_check.assert_not_called()

    def test_notarize_rejects_wrong_receipt_and_nonempty_output(self):
        archive = self.archive()
        source_sha = "a" * 40
        receipt = self.receipt(archive, source_sha)
        receipt["archive_sha256"] = "0" * 64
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
            patch.object(notarize, "verify_architecture"),
        ):
            with self.assertRaisesRegex(ValueError, "new or empty"):
                notarize.notarize(archive, occupied, macos_native.VERSION, source_sha)

    def test_notarize_rejects_resealed_inner_digest_before_signing(self):
        archive = self.archive()
        source_sha = "a" * 40
        receipt_path = archive.with_suffix(".json")
        for field in ("helper_sha256", "executable_sha256"):
            with self.subTest(field=field):
                receipt = self.receipt(archive, source_sha)
                receipt[field] = "0" * 64
                receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
                with (
                    patch.object(notarize.sys, "platform", "darwin"),
                    patch.object(notarize, "output", return_value=source_sha),
                    patch.object(notarize, "signing_environment") as signing_environment,
                    patch.object(notarize, "sign") as sign,
                ):
                    with self.assertRaisesRegex(ValueError, "extracted layout"):
                        notarize.notarize(
                            archive,
                            self.root / f"output-{field}",
                            macos_native.VERSION,
                            source_sha,
                        )
                signing_environment.assert_not_called()
                sign.assert_not_called()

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
            "--expected-architecture",
            "x86_64",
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

    def test_verify_only_cli_uses_the_shared_input_validator(self):
        archive = self.root / "reviewed.zip"
        argv = [
            "notarize_macos_native.py",
            "--verify-only",
            "--archive",
            str(archive),
            "--version",
            macos_native.VERSION,
            "--source-sha",
            "a" * 40,
            "--expected-architecture",
            "arm64",
        ]
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(sys, "argv", argv),
            patch.object(notarize, "verify_input_archive") as verify,
            patch.object(notarize, "notarize") as sign,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            status = notarize.main()
        self.assertEqual(status, 0)
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(stdout.getvalue().strip(), "Native preview input verification completed.")
        verify.assert_called_once_with(
            archive,
            macos_native.VERSION,
            "a" * 40,
            expected_architecture="arm64",
        )
        sign.assert_not_called()

        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(sys, "argv", argv),
            patch.object(
                notarize,
                "verify_input_archive",
                side_effect=ValueError("PRIVATE-INPUT-CANARY"),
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
        self.assertNotIn("PRIVATE-INPUT-CANARY", stderr.getvalue())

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
        self.assertIn("actions: read", preflight)
        self.assertIn("contents: write", preflight)
        self.assertNotIn("contents: write", notarize)
        self.assertIn("permissions:\n      actions: read\n      contents: write", assemble)
        self.assertEqual(workflow.count("      contents: write"), 2)
        self.assertIn("actions: read", assemble)
        self.assertIn("actions: read", notarize_header)
        self.assertIn("contents: read", notarize_header)
        self.assertIn("ref: ${{ github.sha }}", preflight)
        self.assertIn("fetch-depth: 0", preflight)
        self.assertIn("ref: ${{ github.sha }}", notarize)
        self.assertIn("fetch-depth: 0", notarize)
        self.assertIn('[[ "$DEFAULT_BRANCH" == "main" ]]', preflight)
        self.assertIn('[[ "$GITHUB_REF" == "refs/tags/$tag" ]]', workflow)
        self.assertIn("git/ref/heads/$DEFAULT_BRANCH", preflight)
        self.assertIn('[[ "$(git rev-parse HEAD)" == "$GITHUB_SHA" ]]', preflight)
        self.assertIn('[[ "$(git log -1 --format=%s)" == "Release $tag "* ]]', workflow)
        self.assertIn('gh release view "$tag" --json isDraft,targetCommitish', preflight)
        self.assertIn("'.isDraft and .targetCommitish == $sha'", preflight)
        self.assertIn("actions/workflows/build.yml/runs", preflight)
        self.assertIn("head_sha=$GITHUB_SHA", preflight)
        self.assertIn('.event == "push" and .conclusion == "success"', preflight)
        self.assertIn("isinstance(total_count, bool)", preflight)
        self.assertIn("total_count != len(workflow_runs)", preflight)
        self.assertIn(
            "build_run_id: ${{ steps.provenance.outputs.build_run_id }}", preflight
        )
        self.assertIn(
            "native_input_x86_64: ${{ steps.provenance.outputs.native_input_x86_64 }}",
            preflight,
        )
        self.assertIn(
            "native_input_arm64: ${{ steps.provenance.outputs.native_input_arm64 }}",
            preflight,
        )
        self.assertIn(
            'echo "build_run_id=$build_run_id" >> "$GITHUB_OUTPUT"', preflight
        )
        self.assertIn(
            'r"native-input-(x86_64|arm64)-attempt-([1-9][0-9]*)"',
            preflight,
        )
        self.assertIn('artifact["expired"] is False', preflight)
        self.assertIn("isinstance(total_count, bool)", preflight)
        self.assertIn("total_count != len(artifacts)", preflight)
        self.assertIn("if name in seen:", preflight)
        self.assertIn("if len(matches) != 1:", preflight)
        self.assertIn("environment: apple-signing", workflow)
        receipt_env = (
            "ADAM_SIGNING_RECEIPT: ${{ runner.temp }}/adam-signing-phase.json"
        )
        self.assertNotIn("${{ runner.temp }}", notarize_header)
        self.assertEqual(notarize.count(receipt_env), 3)
        _, steps_after_initialize = notarize.split(
            "      - name: Initialize protected phase receipt", 1
        )
        initialize_step, steps_after_download = steps_after_initialize.split(
            "      - name: Download the reviewed native preview", 1
        )
        download_step, steps_after_verify = steps_after_download.split(
            "      - name: Verify the reviewed native preview", 1
        )
        verify_step, steps_after_recheck = steps_after_verify.split(
            "      - name: Recheck remote release provenance before secrets", 1
        )
        recheck_step, steps_after_protected = steps_after_recheck.split(
            "      - name: Sign, notarize and reopen the reviewed native preview", 1
        )
        protected_step, after_protected = steps_after_protected.split(
            "      - name: Report protected phase predicate", 1
        )
        summary_step, upload_step = after_protected.split(
            "      # actions/upload-artifact v7.0.2", 1
        )
        self.assertIn(receipt_env, initialize_step)
        self.assertIn(receipt_env, protected_step)
        self.assertIn(receipt_env, summary_step)
        self.assertNotIn("${{ secrets.", initialize_step)
        self.assertNotIn("${{ secrets.", download_step)
        self.assertNotIn("${{ secrets.", verify_step)
        self.assertNotIn("${{ secrets.", recheck_step)
        self.assertEqual(protected_step.count("${{ secrets."), 6)
        self.assertNotIn("${{ secrets.", summary_step)
        self.assertIn("if: always()", summary_step)
        self.assertIn("apple_signing_diagnostic.py initialize", initialize_step)
        self.assertIn("apple_signing_diagnostic.py summarize", summary_step)
        self.assertNotIn(
            "ADAM_SIGNING_RECEIPT", upload_step.split("  assemble:", 1)[0]
        )
        signed_upload = upload_step.split("  assemble:", 1)[0]
        self.assertIn(
            "name: signed-native-preview-${{ matrix.arch }}-attempt-"
            "${{ github.run_attempt }}",
            signed_upload,
        )
        self.assertNotIn("overwrite: true", signed_upload)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertIn("Assemble complete private release draft", workflow)
        self.assertIn("DEFAULT_BRANCH: ${{ github.event.repository.default_branch }}", assemble)
        assembly_markers = (
            "python3 packaging/release.py\n",
            "git/ref/heads/$DEFAULT_BRANCH",
            "git/ref/tags/$tag",
            "build-draft-before-upload.json",
            'gh release upload "$tag" release/* --clobber',
        )
        assembly_offsets = [assemble.index(marker) for marker in assembly_markers]
        self.assertEqual(assembly_offsets, sorted(assembly_offsets))
        signed_selection_markers = (
            "Select signed native preview artifacts",
            "actions/runs/$GITHUB_RUN_ID/artifacts?per_page=100",
            "Download the selected x86_64 signed preview",
            "Download the selected arm64 signed preview",
            "Validate and flatten selected signed previews",
            "Verify receipts and rebuild the complete inventory",
        )
        signed_offsets = [assemble.index(marker) for marker in signed_selection_markers]
        self.assertEqual(signed_offsets, sorted(signed_offsets))
        self.assertIn(
            'r"signed-native-preview-(x86_64|arm64)-attempt-([1-9][0-9]*)"',
            assemble,
        )
        self.assertIn("total_count != len(artifacts)", assemble)
        self.assertIn("if name in seen:", assemble)
        self.assertIn("if attempt > run_attempt:", assemble)
        self.assertIn(
            "name: ${{ steps.signed_artifacts.outputs.signed_x86_64 }}", assemble
        )
        self.assertIn(
            "name: ${{ steps.signed_artifacts.outputs.signed_arm64 }}", assemble
        )
        self.assertIn("path: selected-signed/x86_64", assemble)
        self.assertIn("path: selected-signed/arm64", assemble)
        self.assertIn('len(entries) != 2', assemble)
        self.assertIn('entry.is_symlink()', assemble)
        self.assertIn('destination.mkdir(parents=False, exist_ok=False)', assemble)
        self.assertIn('target.open("xb")', assemble)
        self.assertNotIn("pattern: signed-native-preview-*", assemble)
        self.assertIn(
            "'.isDraft and .targetCommitish == $sha' build-draft-before-upload.json",
            assemble,
        )
        after_upload_verification = assemble.split(
            "python3 packaging/release.py --verify-uploads", 1
        )[1]
        final_notes_markers = (
            "git/ref/heads/$DEFAULT_BRANCH",
            "build-tag-before-notes.json",
            "build-draft-before-notes.json",
            'gh release edit "$tag" --notes-file build/release-notes.md',
            "build/draft-after-notes.json",
            "Complete private-draft notes differ from the release inventory.",
        )
        final_notes_offsets = [
            after_upload_verification.index(marker) for marker in final_notes_markers
        ]
        self.assertEqual(final_notes_offsets, sorted(final_notes_offsets))
        self.assertIn(
            'gh release view "$tag" --json body,isDraft,targetCommitish', assemble
        )
        self.assertIn("not isinstance(release, dict)", assemble)
        self.assertIn(
            'set(release) != {"body", "isDraft", "targetCommitish"}', assemble
        )
        self.assertGreaterEqual(assemble.count("git/ref/heads/$DEFAULT_BRANCH"), 2)
        self.assertGreaterEqual(assemble.count("git/ref/tags/$tag"), 2)
        self.assertNotIn("--draft=false", workflow)
        self.assertIn("timeout-minutes: 75", notarize_header)
        self.assertIn("primary_os: macos-15, retry_os: macos-26", notarize_header)
        self.assertIn(
            "primary_os: macos-15-intel, retry_os: macos-26-intel",
            notarize_header,
        )
        self.assertIn("github.run_attempt", notarize_header)
        self.assertIn(
            "name: ${{ matrix.arch == 'x86_64' && "
            "needs.preflight.outputs.native_input_x86_64 || "
            "needs.preflight.outputs.native_input_arm64 }}",
            download_step,
        )
        self.assertNotIn("github.run_attempt", download_step)
        self.assertIn(
            "run-id: ${{ needs.preflight.outputs.build_run_id }}", download_step
        )
        self.assertIn("github-token: ${{ github.token }}", download_step)
        self.assertIn("len(entries) != 2", verify_step)
        self.assertIn("not item.is_file() or item.is_symlink()", verify_step)
        self.assertIn('data.get("archive_sha256") != digest', verify_step)
        self.assertIn("notarize_macos_native.py --verify-only", verify_step)
        self.assertIn('--expected-architecture "$MACOS_ARCH"', verify_step)
        self.assertIn("git/ref/heads/$DEFAULT_BRANCH", recheck_step)
        self.assertIn("git/ref/tags/$tag", recheck_step)
        self.assertIn('.object.type == "commit" and .object.sha == $sha', recheck_step)
        self.assertNotIn("gh release view", recheck_step)
        self.assertNotIn("\n      - name:", recheck_step)
        self.assertLess(
            notarize.index("      - name: Verify the reviewed native preview"),
            notarize.index(
                "      - name: Recheck remote release provenance before secrets"
            ),
        )
        self.assertLess(
            notarize.index(
                "      - name: Recheck remote release provenance before secrets"
            ),
            notarize.index(
                "      - name: Sign, notarize and reopen the reviewed native preview"
            ),
        )
        self.assertNotIn("pip install", notarize)
        self.assertNotIn("requirements-build.txt", notarize)
        self.assertNotIn("swift build", notarize)
        self.assertNotIn("gh release download", notarize)
        pinned_actions = {
            "actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",
            "actions/setup-python": "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",
            "actions/download-artifact": "9000827ccba6bdab643e8b6fd33ac0654aef8333b",
            "actions/upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9",
        }
        for action, revision in pinned_actions.items():
            self.assertIn(f"uses: {action}@{revision}", workflow)
            self.assertNotRegex(workflow, rf"uses: {re.escape(action)}@v\d")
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
        publish = build_workflow.split("  publish:", 1)[1]
        self.assertIn("name: desktop-${{ matrix.name }}", build_workflow)
        self.assertIn("pattern: desktop-windows-*", build_workflow)
        self.assertIn(
            "name: native-input-${{ matrix.arch == 'x64'"
            " && 'x86_64' || matrix.arch }}-attempt-${{ github.run_attempt }}",
            build_workflow,
        )
        self.assertIn("build/native-preview/*.zip", build_workflow)
        self.assertIn("build/native-preview/*.json", build_workflow)
        self.assertIn("notarize_macos_native.py --verify-only", build_workflow)
        self.assertIn('--expected-architecture "$native_arch"', build_workflow)
        self.assertEqual(build_workflow.count("overwrite: true"), 2)
        self.assertEqual(build_workflow.count("job logs retain failures"), 2)
        desktop_standard_upload = build_workflow.split(
            "          name: desktop-${{ matrix.name }}", 1
        )[1].split("      - name: Preserve the reviewed native preview input", 1)[0]
        self.assertIn("overwrite: true", desktop_standard_upload)
        native_input_upload = build_workflow.split(
            "      - name: Preserve the reviewed native preview input", 1
        )[1].split("\n  installers:", 1)[0]
        self.assertNotIn("overwrite: true", native_input_upload)
        installers_upload = build_workflow.split("\n  installers:", 1)[1].split(
            "\n  publish:", 1
        )[0]
        self.assertIn("overwrite: true", installers_upload)
        self.assertIn("pattern: desktop-*", publish)
        self.assertIn("name: installers", publish)
        self.assertNotIn("native-input-", publish)
        self.assertIn("packaging/release.py --standard", build_workflow)
        self.assertIn("Stage GitHub release draft", build_workflow)
        self.assertNotIn("--draft=false", build_workflow)
        for action, revision in pinned_actions.items():
            self.assertIn(f"uses: {action}@{revision}", build_workflow)
            self.assertNotRegex(build_workflow, rf"uses: {re.escape(action)}@v\d")

    def test_complete_draft_notes_verifier_requires_private_exact_body_and_target(self):
        workflow = (_ROOT / ".github/workflows/native-macos-notarize.yml").read_text(
            encoding="utf-8"
        )
        marker = (
            "          python3 - build/release-notes.md "
            'build/draft-after-notes.json "$GITHUB_SHA" <<\'PY\'\n'
        )
        verifier = workflow.split(marker, 1)[1].split("\n          PY", 1)[0]
        verifier = textwrap.dedent(verifier) + "\n"
        source_sha = "a" * 40
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            notes = folder / "notes.md"
            release = folder / "release.json"
            notes.write_text("Complete notes\n\nSecond paragraph.\n", encoding="utf-8")

            def run(payload):
                release.write_text(json.dumps(payload), encoding="utf-8")
                return subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        verifier,
                        str(notes),
                        str(release),
                        source_sha,
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                )

            exact = {
                "body": "Complete notes\n\nSecond paragraph.\n",
                "isDraft": True,
                "targetCommitish": source_sha,
            }
            self.assertEqual(run(exact).returncode, 0)
            line_normalized = dict(exact, body="Complete notes\r\n\r\nSecond paragraph.")
            self.assertEqual(run(line_normalized).returncode, 0)
            for label, changed, canary in (
                ("body", dict(exact, body="Incomplete notes\n"), "Incomplete notes"),
                ("public", dict(exact, isDraft=False), "Complete notes"),
                ("target", dict(exact, targetCommitish="b" * 40), "Complete notes"),
                ("field", {**exact, "unexpected": True}, "Complete notes"),
                ("type", ["PUBLIC-BODY-CANARY"], "PUBLIC-BODY-CANARY"),
            ):
                with self.subTest(label=label):
                    result = run(changed)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn(canary, result.stderr)

    def test_preflight_selects_latest_native_input_attempt_per_architecture(self):
        workflow = (_ROOT / ".github/workflows/native-macos-notarize.yml").read_text(
            encoding="utf-8"
        )
        marker = (
            '          python3 - build-artifacts.json "$GITHUB_OUTPUT" '
            '"$build_run_attempt" <<\'PY\'\n'
        )
        selector = workflow.split(marker, 1)[1].split("\n          PY", 1)[0]
        selector = textwrap.dedent(selector) + "\n"
        with TemporaryDirectory() as folder:
            root = Path(folder)
            inventory = root / "artifacts.json"
            output = root / "output.txt"
            artifacts = [
                {"name": "desktop-macos-intel", "expired": False},
                {"name": "native-input-x86_64-attempt-1", "expired": False},
                {"name": "native-input-x86_64-attempt-2", "expired": True},
                {"name": "native-input-arm64-attempt-1", "expired": False},
                {"name": "native-input-arm64-attempt-2", "expired": False},
            ]
            inventory.write_text(
                json.dumps({"total_count": len(artifacts), "artifacts": artifacts}),
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, "-c", selector, inventory, output, "2"],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            selected = dict(
                line.split("=", 1)
                for line in output.read_text(encoding="utf-8").splitlines()
            )
            self.assertEqual(
                selected,
                {
                    "native_input_x86_64": "native-input-x86_64-attempt-1",
                    "native_input_arm64": "native-input-arm64-attempt-2",
                },
            )
            malformed = artifacts + [
                {"name": "native-input-arm64-attempt-0", "expired": False}
            ]
            duplicate = [artifacts[1], artifacts[1], artifacts[3]]
            invalid_cases = {
                "malformed": (malformed, len(malformed)),
                "duplicate": (duplicate, len(duplicate)),
                "truncated": (artifacts, len(artifacts) + 1),
                "boolean-count": (artifacts, True),
            }
            for case, (items, total_count) in invalid_cases.items():
                with self.subTest(case=case):
                    inventory.write_text(
                        json.dumps(
                            {"total_count": total_count, "artifacts": items}
                        ),
                        encoding="utf-8",
                    )
                    output.unlink(missing_ok=True)
                    result = subprocess.run(
                        [sys.executable, "-c", selector, inventory, output, "2"],
                        check=False,
                        capture_output=True,
                        text=True,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(output.exists())

    def test_preflight_rejects_truncated_build_run_inventory(self):
        workflow = (_ROOT / ".github/workflows/native-macos-notarize.yml").read_text(
            encoding="utf-8"
        )
        marker = "          python3 - build-runs.json <<'PY'\n"
        validator = workflow.split(marker, 1)[1].split("\n          PY", 1)[0]
        validator = textwrap.dedent(validator) + "\n"
        with TemporaryDirectory() as folder:
            inventory = Path(folder) / "runs.json"
            valid = {"total_count": 1, "workflow_runs": [{"id": 1}]}
            inventory.write_text(json.dumps(valid), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-c", validator, inventory],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            invalid = (
                {"total_count": 2, "workflow_runs": [{"id": 1}]},
                {"total_count": True, "workflow_runs": [{"id": 1}]},
            )
            for payload in invalid:
                with self.subTest(total_count=payload["total_count"]):
                    inventory.write_text(json.dumps(payload), encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, "-c", validator, inventory],
                        check=False,
                        capture_output=True,
                        text=True,
                    )
                    self.assertNotEqual(result.returncode, 0)

    def test_assembly_selects_latest_signed_attempt_per_architecture(self):
        workflow = (_ROOT / ".github/workflows/native-macos-notarize.yml").read_text(
            encoding="utf-8"
        )
        marker = (
            '          python3 - signed-artifacts.json "$GITHUB_OUTPUT" '
            '"$GITHUB_RUN_ATTEMPT" <<\'PY\'\n'
        )
        selector = workflow.split(marker, 1)[1].split("\n          PY", 1)[0]
        selector = textwrap.dedent(selector) + "\n"
        with TemporaryDirectory() as folder:
            root = Path(folder)
            inventory = root / "artifacts.json"
            output = root / "output.txt"
            artifacts = [
                {"name": "standard-package", "expired": False},
                {
                    "name": "signed-native-preview-x86_64-attempt-1",
                    "expired": False,
                },
                {
                    "name": "signed-native-preview-x86_64-attempt-2",
                    "expired": True,
                },
                {
                    "name": "signed-native-preview-arm64-attempt-1",
                    "expired": False,
                },
                {
                    "name": "signed-native-preview-arm64-attempt-2",
                    "expired": False,
                },
            ]
            inventory.write_text(
                json.dumps({"total_count": len(artifacts), "artifacts": artifacts}),
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, "-c", selector, inventory, output, "2"],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            selected = dict(
                line.split("=", 1)
                for line in output.read_text(encoding="utf-8").splitlines()
            )
            self.assertEqual(
                selected,
                {
                    "signed_x86_64": "signed-native-preview-x86_64-attempt-1",
                    "signed_arm64": "signed-native-preview-arm64-attempt-2",
                },
            )
            malformed = artifacts + [
                {"name": "signed-native-preview-arm64-attempt-0", "expired": False}
            ]
            duplicate = [artifacts[1], artifacts[1], artifacts[3]]
            invalid_cases = {
                "malformed": (malformed, len(malformed)),
                "duplicate": (duplicate, len(duplicate)),
                "truncated": (artifacts, len(artifacts) + 1),
                "boolean-count": (artifacts, True),
            }
            for case, (items, total_count) in invalid_cases.items():
                with self.subTest(case=case):
                    inventory.write_text(
                        json.dumps(
                            {"total_count": total_count, "artifacts": items}
                        ),
                        encoding="utf-8",
                    )
                    output.unlink(missing_ok=True)
                    result = subprocess.run(
                        [sys.executable, "-c", selector, inventory, output, "2"],
                        check=False,
                        capture_output=True,
                        text=True,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(output.exists())

    def test_assembly_flattens_only_isolated_expected_signed_files(self):
        workflow = (_ROOT / ".github/workflows/native-macos-notarize.yml").read_text(
            encoding="utf-8"
        )
        marker = '          python3 - "$version" <<\'PY\'\n'
        flattener = workflow.split(marker, 1)[1].split("\n          PY", 1)[0]
        flattener = textwrap.dedent(flattener) + "\n"

        def prepare(root):
            expected = {}
            for architecture in ("x86_64", "arm64"):
                folder = root / "selected-signed" / architecture
                folder.mkdir(parents=True)
                archive = (
                    f"ADAM-Controller-Swift-Preview-{macos_native.VERSION}"
                    f"-macos-{architecture}.zip"
                )
                expected[archive] = f"zip-{architecture}".encode()
                expected[Path(archive).with_suffix(".json").name] = (
                    f"json-{architecture}".encode()
                )
                for name in tuple(expected):
                    if architecture in name:
                        (folder / name).write_bytes(expected[name])
            return expected

        with TemporaryDirectory() as folder:
            root = Path(folder)
            expected = prepare(root)
            result = subprocess.run(
                [sys.executable, "-c", flattener, macos_native.VERSION],
                cwd=root,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            evidence = root / "native-evidence"
            self.assertEqual({path.name for path in evidence.iterdir()}, set(expected))
            for name, content in expected.items():
                self.assertEqual((evidence / name).read_bytes(), content)

        for case in ("extra", "non-regular", "existing-destination"):
            with self.subTest(case=case), TemporaryDirectory() as folder:
                root = Path(folder)
                prepare(root)
                if case == "extra":
                    (root / "selected-signed" / "arm64" / "extra.txt").write_text(
                        "extra", encoding="utf-8"
                    )
                elif case == "non-regular":
                    receipt = next(
                        (root / "selected-signed" / "arm64").glob("*.json")
                    )
                    receipt.unlink()
                    receipt.mkdir()
                else:
                    (root / "native-evidence").mkdir()
                result = subprocess.run(
                    [sys.executable, "-c", flattener, macos_native.VERSION],
                    cwd=root,
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(result.returncode, 0)

    def test_signing_script_decodes_material_without_build_and_restores_search(self):
        script = (_PACKAGING / "apple_keychain_native.sh").read_text(encoding="utf-8")
        self.assertIn('apple_secret_material.py" identifiers', script)
        self.assertIn('apple_secret_material.py" p12', script)
        self.assertIn('apple_secret_material.py" p8', script)
        self.assertIn('openssl pkey -in "$private/notary.p8" -noout -check', script)
        self.assertIn(
            'openssl pkey -in "$private/notary.p8" -noout -check >/dev/null 2>&1',
            script,
        )
        self.assertIn(
            '--key-id "$APPLE_API_KEY_ID" --issuer "$APPLE_API_ISSUER" >/dev/null 2>&1',
            script,
        )
        self.assertIn(
            'mktemp -d "$RUNNER_TEMP/adam-signing.XXXXXXXX" 2>/dev/null', script
        )
        self.assertIn('rm -f "$private/identity.p12" >/dev/null 2>&1', script)
        self.assertIn('rm -f "$private/notary.p8" >/dev/null 2>&1', script)
        self.assertNotIn('printf \'%s\\n\' "$APPLE_API_KEY_P8"', script)
        self.assertNotIn('"$APPLE_API_KEY_P8" | base64', script)
        self.assertIn('source "$script_dir/apple_team_id.sh"', script)
        self.assertIn('source "$script_dir/apple_keychain_search.sh"', script)
        self.assertIn("normalize_apple_team_id", script)
        self.assertIn("select_apple_identity.py\" select", script)
        self.assertIn("verify-probe", script)
        self.assertIn('--expected-architecture "$MACOS_ARCH"', script)
        for removed in (
            "packaging/portable_cli.py",
            "packaging/macos_native.py",
            "restore_apple_user_keychains",
            "PYINSTALLER_CODESIGN_IDENTITY",
        ):
            self.assertNotIn(removed, script)
        for required in (
            "snapshot_apple_user_keychains",
            "activate_apple_user_keychain",
            "restore_before_apple_keychain_delete",
            "search_list_changed=true",
            "mark_phase search_snapshot",
            "mark_phase search_activate",
        ):
            self.assertIn(required, script)
        self.assertLess(
            script.index("mark_phase search_snapshot"),
            script.index("snapshot_apple_user_keychains"),
        )
        self.assertLess(
            script.index("snapshot_apple_user_keychains"),
            script.index("search_list_changed=true"),
        )
        self.assertLess(
            script.index("search_list_changed=true"),
            script.index("activate_apple_user_keychain"),
        )
        self.assertLess(
            script.index("mark_phase search_activate"),
            script.index("activate_apple_user_keychain"),
        )
        self.assertLess(
            script.index("activate_apple_user_keychain"),
            script.index('select_apple_identity.py" verify-probe'),
        )
        self.assertLess(
            script.index('select_apple_identity.py" verify-probe'),
            script.index("notarize_macos_native.py"),
        )
        self.assertIn("trap cleanup EXIT", script)
        self.assertLess(
            script.index("trap cleanup EXIT"), script.index("mark_phase release_context")
        )
        self.assertIn("keychain_created=false", script)
        self.assertIn("keychain_created=true", script)
        self.assertLess(
            script.index('"$security_tool" create-keychain'),
            script.index("keychain_created=true"),
        )
        self.assertLess(
            script.index("keychain_created=true"),
            script.index('"$security_tool" set-keychain-settings'),
        )
        self.assertIn("LC_ALL=C", script)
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
