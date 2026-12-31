"""Developer ID sign, notarize and staple one qualified native preview app."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath

import apple_signing_diagnostic as signing_diagnostic
import macos_native
import select_apple_identity as apple_identity

NOTARY_PROFILE = "adam-controller-notary"
INPUT_RECEIPT_FIELDS = {
    "format",
    "schema",
    "version",
    "bundle_id",
    "minimum_macos",
    "executable_sha256",
    "helper_sha256",
    "architecture",
    "source_sha",
    "archive_sha256",
    "signing",
}
MAX_ARCHIVE_ENTRIES = 20_000
MAX_ARCHIVE_FILE = 512 * 1024 * 1024
MAX_ARCHIVE_TOTAL = 1024 * 1024 * 1024


def native(*args, timeout=180):
    try:
        return subprocess.run(
            [str(value) for value in args],
            check=True,
            timeout=timeout,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Native preview operation failed.") from None


def output(*args, timeout=60):
    try:
        return subprocess.check_output(
            [str(value) for value in args],
            text=True,
            timeout=timeout,
            stderr=subprocess.PIPE,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Native preview operation failed.") from None


def quiet_native(*args, timeout=180):
    try:
        subprocess.run(
            [str(value) for value in args],
            check=True,
            timeout=timeout,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Developer ID signing or verification failed.") from None


def signing_environment():
    fingerprint = os.environ.get("ADAM_DEVELOPER_ID_FINGERPRINT", "")
    team = os.environ.get("APPLE_TEAM_ID", "")
    keychain = Path(os.environ.get("APPLE_KEYCHAIN", ""))
    pinned_team, leaf_sha256 = apple_identity.load_metadata(
        Path(__file__).with_name("apple_developer_id.json")
    )
    if (
        not re.fullmatch(r"[0-9A-F]{40}", fingerprint)
        or team != pinned_team
        or not keychain.is_absolute()
        or not keychain.is_file()
    ):
        raise ValueError("Invalid Developer ID identity, team or temporary keychain.")
    requirement = apple_identity.requirement(fingerprint, team)
    return fingerprint, team, leaf_sha256, keychain, requirement


def extract_app(archive: Path, destination: Path) -> Path:
    """Extract only regular files/directories under the expected app root."""
    root = f"{macos_native.APP_NAME}.app"
    seen = set()
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES:
            raise ValueError("Native preview archive has too many entries.")
        total = 0
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if (
                path.is_absolute()
                or ".." in path.parts
                or not path.parts
                or path.parts[0] != root
                or path in seen
            ):
                raise ValueError("Unsafe or unexpected native preview archive entry.")
            seen.add(path)
            relative = path.parts[1:]
            allowed = (
                (not relative and entry.is_dir())
                or relative in (("Contents",), ("Contents", "Info.plist"))
                or (
                    relative[:2] == ("Contents", "MacOS")
                    and relative
                    in (
                        ("Contents", "MacOS"),
                        ("Contents", "MacOS", macos_native.EXECUTABLE),
                    )
                )
                or (
                    relative[:2] == ("Contents", "Helpers")
                    and relative
                    in (
                        ("Contents", "Helpers"),
                        ("Contents", "Helpers", "adamctl"),
                    )
                )
                or relative[:2] == ("Contents", "Resources")
                or relative
                in (
                    ("Contents", "_CodeSignature"),
                    ("Contents", "_CodeSignature", "CodeResources"),
                )
            )
            if not allowed:
                raise ValueError("Unexpected file in native preview archive.")
            if entry.file_size > MAX_ARCHIVE_FILE:
                raise ValueError("Native preview archive member is too large.")
            total += entry.file_size
            if total > MAX_ARCHIVE_TOTAL:
                raise ValueError("Native preview archive is too large.")
            mode = entry.external_attr >> 16
            kind = stat.S_IFMT(mode)
            if entry.is_dir():
                if kind not in (0, stat.S_IFDIR):
                    raise ValueError("Linked native preview directory is not allowed.")
                (destination / Path(*path.parts)).mkdir(parents=True, exist_ok=True)
                continue
            if kind not in (0, stat.S_IFREG):
                raise ValueError("Linked native preview file is not allowed.")
            target = destination / Path(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open(entry) as stream, target.open("xb") as sink:
                shutil.copyfileobj(stream, sink)
            target.chmod(mode & 0o777 or 0o644)
    app = destination / root
    macos_native.verify_layout(app)
    return app


def submit(app: Path, keychain: Path) -> str:
    submission = app.parent / "submission.zip"
    native("/usr/bin/ditto", "-c", "-k", "--keepParent", app, submission)
    response = json.loads(
        output(
            "/usr/bin/xcrun",
            "notarytool",
            "submit",
            submission,
            "--keychain-profile",
            NOTARY_PROFILE,
            "--keychain",
            keychain,
            "--wait",
            "--timeout",
            "30m",
            "--output-format",
            "json",
            timeout=1920,
        )
    )
    try:
        submission_id = uuid.UUID(str(response.get("id")))
    except (AttributeError, TypeError, ValueError):
        raise ValueError("Apple returned an invalid notarization submission ID.") from None
    if not submission_id.int or response.get("status") != "Accepted":
        raise ValueError(f"Apple did not accept notarization submission {submission_id}.")
    return str(submission_id)


def sign(app: Path, fingerprint: str, keychain: Path, requirement: str) -> None:
    base = (
        "/usr/bin/codesign",
        "--force",
        "--sign",
        fingerprint,
        "--keychain",
        keychain,
        "--options",
        "runtime",
        "--timestamp",
    )
    helper = app / "Contents" / "Helpers" / "adamctl"
    executable = app / "Contents" / "MacOS" / macos_native.EXECUTABLE
    quiet_native(*base, "--identifier", macos_native.BUNDLE_ID + ".helper", helper)
    verify_signed(helper, requirement)
    quiet_native(*base, "--identifier", macos_native.BUNDLE_ID, executable)
    verify_signed(executable, requirement)
    quiet_native(*base, app)
    verify_signed(app, requirement)
    quiet_native("/usr/bin/codesign", "--verify", "--deep", "--strict", app)


def verify_signed(path: Path, requirement: str) -> None:
    quiet_native(
        "/usr/bin/codesign", "--verify", "--strict", f"-R={requirement}", path
    )


def verify_notarized(app: Path, requirement: str) -> dict:
    receipt = macos_native.verify_layout(app)
    verify_signed(app / "Contents" / "Helpers" / "adamctl", requirement)
    verify_signed(app / "Contents" / "MacOS" / macos_native.EXECUTABLE, requirement)
    verify_signed(app, requirement)
    quiet_native("/usr/bin/codesign", "--verify", "--deep", "--strict", app)
    quiet_native("/usr/bin/xcrun", "stapler", "validate", app)
    quiet_native("/usr/sbin/spctl", "--assess", "--type", "execute", "--verbose=4", app)
    result = macos_native.helper_smoke(app / "Contents" / "Helpers" / "adamctl")
    if result["state"]["gain_db"] != -0.5:
        raise ValueError("Signed native helper integration did not match the contract.")
    return receipt


def verify_architecture(app: Path, expected: str) -> None:
    for executable in (
        app / "Contents" / "MacOS" / macos_native.EXECUTABLE,
        app / "Contents" / "Helpers" / "adamctl",
    ):
        arches = set(output("/usr/bin/lipo", "-archs", executable).split())
        if arches != {expected}:
            raise ValueError("Native preview architecture does not match its receipt.")


def verify_input_archive(
    archive: Path,
    version: str,
    source_sha: str,
    expected_architecture: str | None = None,
) -> dict:
    """Verify the exact reviewed input without using signing credentials."""
    if version != macos_native.VERSION or not re.fullmatch(r"[0-9a-f]{40}", source_sha):
        raise ValueError("Wrong native preview version or source revision.")
    if output("/usr/bin/git", "rev-parse", "HEAD") != source_sha:
        raise ValueError("The checkout does not match the reviewed source revision.")
    receipt_path = archive.with_suffix(".json")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if (
        not isinstance(receipt, dict)
        or set(receipt) != INPUT_RECEIPT_FIELDS
        or receipt.get("format") != "adamaudio-controller/native-preview-receipt"
        or type(receipt.get("schema")) is not int
        or receipt.get("schema") != 1
        or receipt.get("version") != version
        or receipt.get("bundle_id") != macos_native.BUNDLE_ID
        or receipt.get("minimum_macos") != "15.0"
        or not isinstance(receipt.get("executable_sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", receipt.get("executable_sha256", ""))
        or not isinstance(receipt.get("helper_sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", receipt.get("helper_sha256", ""))
        or receipt.get("source_sha") != source_sha
        or receipt.get("architecture") not in ("x86_64", "arm64")
        or (
            expected_architecture is not None
            and receipt.get("architecture") != expected_architecture
        )
        or receipt.get("archive_sha256") != macos_native.digest(archive)
        or receipt.get("signing") != "ad-hoc"
    ):
        raise ValueError("Native preview input receipt or checksum does not match.")
    with tempfile.TemporaryDirectory(prefix="adam-input-") as folder:
        app = extract_app(archive, Path(folder))
        layout = macos_native.verify_layout(app)
        if layout != {field: receipt[field] for field in layout}:
            raise ValueError("Native preview extracted layout does not match its receipt.")
        verify_architecture(app, receipt["architecture"])
    return receipt


def notarize(
    archive: Path,
    output_folder: Path,
    version: str,
    source_sha: str,
    expected_architecture: str | None = None,
) -> Path:
    if sys.platform != "darwin":
        raise ValueError("Native preview notarization requires macOS.")
    signing_diagnostic.advance_from_environment("input_receipt")
    receipt = verify_input_archive(
        archive, version, source_sha, expected_architecture=expected_architecture
    )
    if output_folder.exists():
        if (
            not output_folder.is_dir()
            or output_folder.is_symlink()
            or any(output_folder.iterdir())
        ):
            raise ValueError("Choose a new or empty notarization output folder.")
    output_folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="adam-notary-", dir=output_folder) as folder:
        work = Path(folder)
        app = extract_app(archive, work / "input")
        layout = macos_native.verify_layout(app)
        if layout != {field: receipt[field] for field in layout}:
            raise ValueError("Native preview extracted layout does not match its receipt.")
        verify_architecture(app, receipt["architecture"])
        fingerprint, team, leaf_sha256, keychain, requirement = signing_environment()
        signing_diagnostic.advance_from_environment("object_sign")
        sign(app, fingerprint, keychain, requirement)
        signing_diagnostic.advance_from_environment("notary_submit")
        submission_id = submit(app, keychain)
        signing_diagnostic.advance_from_environment("staple")
        native("/usr/bin/xcrun", "stapler", "staple", app)
        native("/usr/bin/xcrun", "stapler", "validate", app)
        signing_diagnostic.advance_from_environment("reopen_verify")
        final = work / archive.name
        macos_native.archive(app, final)
        reopened = work / "reopened"
        native("/usr/bin/ditto", "-x", "-k", final, reopened)
        checked = verify_notarized(reopened / app.name, requirement)
        verify_architecture(reopened / app.name, receipt["architecture"])
        submission_id_sha256 = hashlib.sha256(
            submission_id.encode("ascii")
        ).hexdigest()
        evidence = {
            **receipt,
            **checked,
            "original_archive_sha256": receipt["archive_sha256"],
            "original_executable_sha256": receipt["executable_sha256"],
            "original_helper_sha256": receipt["helper_sha256"],
            "archive_sha256": macos_native.digest(final),
            "signing": "developer-id",
            "team": team,
            "developer_id_leaf_sha256": leaf_sha256,
            "notarization": {
                "id_sha256": submission_id_sha256,
                "status": "Accepted",
                "stapled": True,
            },
        }
        destination = output_folder / archive.name
        final.replace(destination)
        destination.with_suffix(".json").write_text(
            json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
        )
        signing_diagnostic.advance_from_environment("complete")
        return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", dest="output_folder", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument(
        "--expected-architecture", choices=("x86_64", "arm64"), required=True
    )
    parser.add_argument("--verify-only", action="store_true")
    arguments = parser.parse_args()
    try:
        if arguments.verify_only:
            if arguments.output_folder is not None:
                raise ValueError("Verification-only mode does not accept an output folder.")
            verify_input_archive(
                arguments.archive,
                arguments.version,
                arguments.source_sha,
                expected_architecture=arguments.expected_architecture,
            )
            print("Native preview input verification completed.")
            return 0
        if arguments.output_folder is None:
            raise ValueError("Native preview notarization output is required.")
        notarize(
            arguments.archive,
            arguments.output_folder,
            arguments.version,
            arguments.source_sha,
            expected_architecture=arguments.expected_architecture,
        )
    except Exception:
        print(
            "Native preview signing, notarization or verification failed.",
            file=sys.stderr,
        )
        return 1
    print("Native preview signing, notarization and verification completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
