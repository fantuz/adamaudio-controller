#!/usr/bin/env python3
"""Derive and verify the sole Developer ID identity in a temporary keychain."""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

TEAM = re.compile(r"[A-Z0-9]{10}")
IDENTITY = re.compile(
    r'^\s*\d+\)\s+([0-9A-Fa-f]{40})\s+"[^"\r\n]+"\s*$'
)
NUMBERED = re.compile(r"^\s*\d+\)")
FINGERPRINT = re.compile(r"[0-9A-F]{40}")
SHA256 = re.compile(r"[0-9A-F]{64}")
PEM_CERTIFICATE = re.compile(
    rb"-----BEGIN CERTIFICATE-----\s+"
    rb"([A-Za-z0-9+/=\r\n]+?)"
    rb"\s+-----END CERTIFICATE-----"
)
MAX_CERTIFICATE_INVENTORY = 1024 * 1024
SELECT_ERROR = "Temporary keychain must contain exactly one valid code-signing identity."
VERIFY_ERROR = "Imported Developer ID identity did not pass pinned Apple verification."
DRIFT_ERROR = "Temporary signing identity changed during the build."


def select_identity(inventory: str) -> str:
    """Return the only valid private-key-backed identity reported by Security."""
    matches = []
    for line in inventory.splitlines():
        if not NUMBERED.match(line):
            continue
        found = IDENTITY.fullmatch(line)
        if not found:
            raise ValueError(SELECT_ERROR)
        matches.append(found.group(1).upper())
    if len(matches) != 1:
        raise ValueError(SELECT_ERROR)
    return matches[0]


def load_metadata(path: Path) -> tuple[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError(VERIFY_ERROR) from None
    if (
        not isinstance(data, dict)
        or data.get("format") != "adamaudio-controller/developer-id-pin"
        or not TEAM.fullmatch(str(data.get("team_id", "")))
        or not SHA256.fullmatch(str(data.get("leaf_sha256", "")))
        or set(data) != {"format", "team_id", "leaf_sha256"}
    ):
        raise ValueError(VERIFY_ERROR)
    return data["team_id"], data["leaf_sha256"]


def requirement(fingerprint: str, team: str) -> str:
    if not FINGERPRINT.fullmatch(fingerprint) or not TEAM.fullmatch(team):
        raise ValueError(VERIFY_ERROR)
    return (
        f'anchor apple generic and certificate leaf = H"{fingerprint}" '
        f'and certificate leaf[subject.OU] = "{team}" '
        "and certificate 1[field.1.2.840.113635.100.6.2.6] exists "
        "and certificate leaf[field.1.2.840.113635.100.6.1.13] exists"
    )


def quiet_run(*args: object, cwd: Path | None = None) -> None:
    try:
        subprocess.run(
            [str(value) for value in args],
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        raise ValueError(VERIFY_ERROR) from None


def quiet_output(*args: object) -> bytes:
    try:
        result = subprocess.run(
            [str(value) for value in args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        raise ValueError(VERIFY_ERROR) from None
    if len(result.stdout) > MAX_CERTIFICATE_INVENTORY:
        raise ValueError(VERIFY_ERROR)
    return result.stdout


def prevalidate_public_leaf(keychain: Path, fingerprint: str, leaf_sha256: str) -> None:
    inventory = quiet_output(
        "/usr/bin/security", "find-certificate", "-a", "-p", keychain
    )
    matches = []
    try:
        for encoded in PEM_CERTIFICATE.findall(inventory):
            certificate = base64.b64decode(b"".join(encoded.split()), validate=True)
            identity = hashlib.sha1(
                certificate, usedforsecurity=False
            ).hexdigest().upper()
            if identity == fingerprint:
                matches.append(certificate)
    except (ValueError, binascii.Error):
        raise ValueError(VERIFY_ERROR) from None
    if (
        len(matches) != 1
        or hashlib.sha256(matches[0]).hexdigest().upper() != leaf_sha256
    ):
        raise ValueError(VERIFY_ERROR)


def materialize_probe(source: Path, destination: Path) -> None:
    created = False
    try:
        with source.open("rb") as incoming, destination.open("xb") as outgoing:
            created = True
            shutil.copyfileobj(incoming, outgoing)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        destination.chmod(0o700)
    except OSError:
        if created:
            try:
                destination.unlink()
            except OSError:
                pass
        raise ValueError(VERIFY_ERROR) from None


def verify_probe(
    work: Path,
    metadata: Path,
    advance_phase: Callable[[str], None] | None = None,
) -> str:
    fingerprint = os.environ.get("ADAM_DEVELOPER_ID_FINGERPRINT", "")
    team = os.environ.get("APPLE_TEAM_ID", "")
    keychain = Path(os.environ.get("APPLE_KEYCHAIN", ""))
    pinned_team, leaf_sha256 = load_metadata(metadata)
    if (
        not FINGERPRINT.fullmatch(fingerprint)
        or team != pinned_team
        or not keychain.is_absolute()
        or not keychain.is_file()
        or not work.is_absolute()
        or not work.is_dir()
    ):
        raise ValueError(VERIFY_ERROR)
    policy = requirement(fingerprint, team)
    probe = work / "developer-id-probe"
    actual = ""
    try:
        if advance_phase is not None:
            advance_phase("identity_public_leaf")
        prevalidate_public_leaf(keychain, fingerprint, leaf_sha256)
        if advance_phase is not None:
            advance_phase("probe_materialize")
        materialize_probe(Path("/usr/bin/true"), probe)
        if advance_phase is not None:
            advance_phase("probe_adhoc")
        quiet_run("/usr/bin/codesign", "--force", "--sign", "-", probe)
        quiet_run("/usr/bin/codesign", "--verify", "--strict", probe)
        if advance_phase is not None:
            advance_phase("identity_probe_sign")
        quiet_run(
            "/usr/bin/codesign",
            "--force",
            "--sign",
            fingerprint,
            "--keychain",
            keychain,
            "--timestamp=none",
            probe,
        )
        if advance_phase is not None:
            advance_phase("identity_probe_policy")
        quiet_run(
            "/usr/bin/codesign", "--verify", "--strict", f"-R={policy}", probe
        )
        if advance_phase is not None:
            advance_phase("identity_probe_extract")
        quiet_run(
            "/usr/bin/codesign", "-d", "--extract-certificates", probe, cwd=work
        )
        actual = hashlib.sha256((work / "codesign0").read_bytes()).hexdigest().upper()
        if advance_phase is not None:
            advance_phase("identity_probe_pin")
    except OSError:
        raise ValueError(VERIFY_ERROR) from None
    finally:
        for extracted in work.glob("codesign*"):
            try:
                if extracted.is_file() or extracted.is_symlink():
                    extracted.unlink()
            except OSError:
                pass
        try:
            probe.unlink()
        except OSError:
            pass
    if actual != leaf_sha256:
        raise ValueError(VERIFY_ERROR)
    return leaf_sha256


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=("select", "confirm", "verify-probe", "materialize-probe")
    )
    parser.add_argument("--work", type=Path)
    parser.add_argument("--metadata", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    try:
        if args.mode in ("select", "confirm"):
            if any(
                value is not None
                for value in (
                    args.work,
                    args.metadata,
                    args.source,
                    args.destination,
                )
            ):
                raise ValueError(SELECT_ERROR)
            fingerprint = select_identity(sys.stdin.read())
            if args.mode == "confirm":
                if fingerprint != os.environ.get("ADAM_DEVELOPER_ID_FINGERPRINT", ""):
                    raise ValueError(DRIFT_ERROR)
            else:
                sys.stdout.write(fingerprint)
        elif args.mode == "verify-probe":
            if (
                args.work is None
                or args.metadata is None
                or args.source is not None
                or args.destination is not None
            ):
                raise ValueError(VERIFY_ERROR)
            import apple_signing_diagnostic as signing_diagnostic

            verify_probe(
                args.work,
                args.metadata,
                signing_diagnostic.advance_from_environment,
            )
        else:
            if (
                args.source is None
                or args.destination is None
                or args.work is not None
                or args.metadata is not None
            ):
                raise ValueError(VERIFY_ERROR)
            materialize_probe(args.source, args.destination)
    except ValueError:
        error = {
            "select": SELECT_ERROR,
            "confirm": DRIFT_ERROR,
            "verify-probe": VERIFY_ERROR,
            "materialize-probe": VERIFY_ERROR,
        }[args.mode]
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
