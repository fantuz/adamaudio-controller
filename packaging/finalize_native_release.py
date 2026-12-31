"""Validate notarization receipts and stage the two SwiftUI preview ZIPs."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
VERSION = run_path(str(ROOT / "adamcontroller" / "__init__.py"))["__version__"]
BUNDLE_ID = "io.github.fantuz.adamcontroller.swift-preview"
DEVELOPER_ID = json.loads(
    (ROOT / "packaging" / "apple_developer_id.json").read_text(encoding="utf-8")
)
DEVELOPER_ID_LEAF_SHA256 = DEVELOPER_ID["leaf_sha256"]
EXPECTED = {
    "arm64": f"ADAM-Controller-Swift-Preview-{VERSION}-macos-arm64.zip",
    "x86_64": f"ADAM-Controller-Swift-Preview-{VERSION}-macos-x86_64.zip",
}
HASH_FIELDS = (
    "archive_sha256",
    "executable_sha256",
    "helper_sha256",
    "original_archive_sha256",
    "original_executable_sha256",
    "original_helper_sha256",
)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _regular(path: Path) -> bool:
    return path.is_file() and not path.is_symlink() and path.stat().st_size > 0


def validate_receipt(receipt: dict, archive: Path, architecture: str, source_sha: str) -> dict:
    if (
        receipt.get("format") != "adamaudio-controller/native-preview-receipt"
        or receipt.get("schema") != 1
        or receipt.get("version") != VERSION
        or receipt.get("source_sha") != source_sha
        or receipt.get("architecture") != architecture
        or receipt.get("bundle_id") != BUNDLE_ID
        or receipt.get("minimum_macos") != "15.0"
        or receipt.get("signing") != "developer-id"
        or not re.fullmatch(r"[A-Z0-9]{10}", str(receipt.get("team", "")))
        or receipt.get("team") != DEVELOPER_ID.get("team_id")
        or receipt.get("developer_id_leaf_sha256") != DEVELOPER_ID_LEAF_SHA256
    ):
        raise ValueError("Native preview receipt identity does not match the release.")
    if any(not re.fullmatch(r"[0-9a-f]{64}", str(receipt.get(key, ""))) for key in HASH_FIELDS):
        raise ValueError("Native preview receipt contains an invalid digest.")
    if receipt["archive_sha256"] != digest(archive):
        raise ValueError("Native preview ZIP does not match its receipt.")
    notarization = receipt.get("notarization")
    submission_hash = (
        notarization.get("id_sha256") if isinstance(notarization, dict) else None
    )
    if (
        not isinstance(notarization, dict)
        or set(notarization) != {"id_sha256", "status", "stapled"}
        or not isinstance(submission_hash, str)
        or not re.fullmatch(r"[0-9a-f]{64}", submission_hash)
        or submission_hash == "0" * 64
        or notarization.get("status") != "Accepted"
        or notarization.get("stapled") is not True
    ):
        raise ValueError("Native preview was not accepted and stapled.")
    return {
        "architecture": architecture,
        "status": "Accepted",
        "stapled": True,
    }


def stage(evidence: Path, release: Path, source_sha: str, summary: Path) -> dict:
    if not re.fullmatch(r"[0-9a-f]{40}", source_sha):
        raise ValueError("Invalid release source revision.")
    if (
        not evidence.is_dir()
        or evidence.is_symlink()
        or not release.is_dir()
        or release.is_symlink()
    ):
        raise ValueError("Native evidence and release staging must be real directories.")
    expected_names = {
        name for name in EXPECTED.values()
    } | {Path(name).with_suffix(".json").name for name in EXPECTED.values()}
    found = {path.name for path in evidence.iterdir()}
    if found != expected_names:
        raise ValueError(f"Missing or unexpected native evidence: {sorted(expected_names ^ found)}")

    public = {}
    for architecture, name in EXPECTED.items():
        archive = evidence / name
        receipt_path = evidence / Path(name).with_suffix(".json").name
        if (
            not _regular(archive)
            or not _regular(receipt_path)
            or receipt_path.stat().st_size > 64 * 1024
        ):
            raise ValueError("Native evidence must contain non-empty regular files.")
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise ValueError("Native preview receipt is unreadable.") from None
        public[name] = validate_receipt(receipt, archive, architecture, source_sha)
        destination = release / name
        if destination.exists() or destination.is_symlink():
            raise ValueError("Native preview release destination already exists.")
        shutil.copyfile(archive, destination)

    summary.parent.mkdir(parents=True, exist_ok=True)
    summary.write_text(json.dumps({"assets": public}, indent=2) + "\n", encoding="utf-8")
    return public


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--summary", type=Path, required=True)
    arguments = parser.parse_args()
    print(json.dumps(stage(**vars(arguments)), sort_keys=True))


if __name__ == "__main__":
    main()
