#!/usr/bin/env python3
"""Build and verify public fixtures for the secret-free macOS keychain smoke."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ERROR = "macOS signing smoke helper rejected input."
FORMAT = "adamaudio-controller/ephemeral-signing-smoke"
COMMON_NAME = "ADAM Controller ephemeral signing smoke"
FINGERPRINT = re.compile(r"[0-9A-F]{40}")
SHA256 = re.compile(r"[0-9A-F]{64}")
MAX_FIXTURE_BYTES = 64 * 1024 * 1024


def _new_regular(path: Path) -> Path:
    if (
        not path.is_absolute()
        or path.exists()
        or path.is_symlink()
        or path.parent.is_symlink()
        or not path.parent.is_dir()
    ):
        raise ValueError(ERROR)
    return path


def _existing_regular(path: Path, *, limit: int = MAX_FIXTURE_BYTES) -> Path:
    try:
        details = path.stat(follow_symlinks=False)
    except OSError:
        raise ValueError(ERROR) from None
    if (
        not path.is_absolute()
        or path.is_symlink()
        or not stat.S_ISREG(details.st_mode)
        or details.st_size <= 0
        or details.st_size > limit
    ):
        raise ValueError(ERROR)
    return path


def _metadata(path: Path) -> dict[str, str]:
    try:
        data = json.loads(_existing_regular(path, limit=4096).read_text(encoding="ascii"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError(ERROR) from None
    if (
        not isinstance(data, dict)
        or set(data) != {"format", "common_name", "sha1", "sha256"}
        or data.get("format") != FORMAT
        or data.get("common_name") != COMMON_NAME
        or not FINGERPRINT.fullmatch(str(data.get("sha1", "")))
        or not SHA256.fullmatch(str(data.get("sha256", "")))
    ):
        raise ValueError(ERROR)
    return data


def generate(p12_path: Path, metadata_path: Path) -> None:
    password = os.environ.get("ADAM_SMOKE_P12_PASSWORD", "")
    if not re.fullmatch(r"[0-9a-f]{64}", password):
        raise ValueError(ERROR)
    p12_path = _new_regular(p12_path)
    metadata_path = _new_regular(metadata_path)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name(
        (
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ADAM Controller CI"),
            x509.NameAttribute(NameOID.COMMON_NAME, COMMON_NAME),
        )
    )
    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(hours=2))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=None,
                decipher_only=None,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage((ExtendedKeyUsageOID.CODE_SIGNING,)),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    bundle = pkcs12.serialize_key_and_certificates(
        COMMON_NAME.encode("ascii"),
        key,
        certificate,
        None,
        serialization.BestAvailableEncryption(password.encode("ascii")),
    )
    metadata = {
        "format": FORMAT,
        "common_name": COMMON_NAME,
        "sha1": certificate.fingerprint(hashes.SHA1()).hex().upper(),
        "sha256": certificate.fingerprint(hashes.SHA256()).hex().upper(),
    }
    try:
        with p12_path.open("xb") as destination:
            destination.write(bundle)
        os.chmod(p12_path, 0o600)
        with metadata_path.open("x", encoding="ascii", newline="\n") as destination:
            json.dump(metadata, destination, sort_keys=True, separators=(",", ":"))
            destination.write("\n")
        os.chmod(metadata_path, 0o600)
    except OSError:
        for path in (p12_path, metadata_path):
            try:
                path.unlink()
            except OSError:
                pass
        raise ValueError(ERROR) from None


def _certificate_fingerprints(certificate: x509.Certificate) -> tuple[str, str]:
    return (
        certificate.fingerprint(hashes.SHA1()).hex().upper(),
        certificate.fingerprint(hashes.SHA256()).hex().upper(),
    )


def verify_materialized(source: Path, destination: Path) -> None:
    source = _existing_regular(source)
    destination = _existing_regular(destination)
    try:
        source_details = source.stat(follow_symlinks=False)
        destination_details = destination.stat(follow_symlinks=False)
        listxattr = getattr(os, "listxattr", None)
        if (
            (source_details.st_dev, source_details.st_ino)
            == (destination_details.st_dev, destination_details.st_ino)
            or stat.S_IMODE(destination_details.st_mode) != 0o700
            or getattr(destination_details, "st_flags", 0)
            or (listxattr is not None and listxattr(destination, follow_symlinks=False))
            or source.read_bytes() != destination.read_bytes()
        ):
            raise ValueError(ERROR)
    except OSError:
        raise ValueError(ERROR) from None


def verify_certificate(metadata_path: Path, certificate_path: Path, encoding: str) -> None:
    expected = _metadata(metadata_path)
    raw = _existing_regular(certificate_path, limit=1024 * 1024).read_bytes()
    try:
        if encoding == "der":
            certificates = [x509.load_der_x509_certificate(raw)]
        else:
            certificates = x509.load_pem_x509_certificates(raw)
    except ValueError:
        raise ValueError(ERROR) from None
    matches = [
        certificate
        for certificate in certificates
        if _certificate_fingerprints(certificate)
        == (expected["sha1"], expected["sha256"])
    ]
    if len(certificates) != 1 or len(matches) != 1:
        raise ValueError(ERROR)
    certificate = matches[0]
    common_names = certificate.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    try:
        usages = certificate.extensions.get_extension_for_class(
            x509.ExtendedKeyUsage
        ).value
    except x509.ExtensionNotFound:
        raise ValueError(ERROR) from None
    if (
        len(common_names) != 1
        or common_names[0].value != COMMON_NAME
        or usages != x509.ExtendedKeyUsage((ExtendedKeyUsageOID.CODE_SIGNING,))
    ):
        raise ValueError(ERROR)


def verify_inventory(metadata_path: Path, inventory_path: Path) -> None:
    expected = _metadata(metadata_path)
    try:
        lines = _existing_regular(inventory_path, limit=64 * 1024).read_text(
            encoding="utf-8"
        )
    except (OSError, UnicodeError):
        raise ValueError(ERROR) from None
    matches = []
    for line in lines.splitlines():
        match = re.match(
            r'^\s*\d+\)\s+([0-9A-Fa-f]{40})\s+"([^"\r\n]+)"'
            r'(?:\s+\(CSSMERR_TP_NOT_TRUSTED\))?\s*$',
            line,
        )
        if match:
            matches.append((match.group(1).upper(), match.group(2)))
    if matches != [(expected["sha1"], COMMON_NAME)]:
        raise ValueError(ERROR)


def verify_search(before: Path, active: Path, keychain: Path) -> None:
    try:
        original = json.loads(_existing_regular(before, limit=64 * 1024).read_text())
        current = json.loads(_existing_regular(active, limit=64 * 1024).read_text())
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError(ERROR) from None
    if (
        not keychain.is_absolute()
        or not isinstance(original, list)
        or not isinstance(current, list)
        or any(not isinstance(item, str) for item in original + current)
        or current
        != [str(keychain), *(item for item in original if item != str(keychain))]
    ):
        raise ValueError(ERROR)


def field(metadata_path: Path, name: str) -> None:
    if name != "sha1":
        raise ValueError(ERROR)
    sys.stdout.write(_metadata(metadata_path)[name])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("generate")
    create.add_argument("p12", type=Path)
    create.add_argument("metadata", type=Path)
    cert = commands.add_parser("verify-certificate")
    cert.add_argument("metadata", type=Path)
    cert.add_argument("certificate", type=Path)
    cert.add_argument("--encoding", choices=("der", "pem"), required=True)
    inventory = commands.add_parser("verify-inventory")
    inventory.add_argument("metadata", type=Path)
    inventory.add_argument("inventory", type=Path)
    search = commands.add_parser("verify-search")
    search.add_argument("before", type=Path)
    search.add_argument("active", type=Path)
    search.add_argument("keychain", type=Path)
    public = commands.add_parser("field")
    public.add_argument("metadata", type=Path)
    public.add_argument("name", choices=("sha1",))
    materialized = commands.add_parser("verify-materialized")
    materialized.add_argument("source", type=Path)
    materialized.add_argument("destination", type=Path)
    arguments = parser.parse_args()
    try:
        if arguments.command == "generate":
            generate(arguments.p12, arguments.metadata)
        elif arguments.command == "verify-certificate":
            verify_certificate(
                arguments.metadata, arguments.certificate, arguments.encoding
            )
        elif arguments.command == "verify-inventory":
            verify_inventory(arguments.metadata, arguments.inventory)
        elif arguments.command == "verify-search":
            verify_search(arguments.before, arguments.active, arguments.keychain)
        elif arguments.command == "verify-materialized":
            verify_materialized(arguments.source, arguments.destination)
        else:
            field(arguments.metadata, arguments.name)
    except (OSError, ValueError):
        print(ERROR, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
