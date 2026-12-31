#!/usr/bin/env python3
"""Materialize bounded Apple signing inputs without exposing their values."""

from __future__ import annotations

import argparse
import base64
import binascii
import os
import re
import stat
import sys
import tempfile
import textwrap
import uuid
from pathlib import Path

ERROR = "Protected Apple signing material rejected."
MAX_SECRET_CHARS = 256 * 1024
MAX_MATERIAL_BYTES = 192 * 1024
MIN_DER_BYTES = 8
ASCII_WHITESPACE = " \t\r\n\v\f"
P8_BEGIN = "-----BEGIN PRIVATE KEY-----"
P8_END = "-----END PRIVATE KEY-----"
KEY_ID = re.compile(r"[A-Z0-9]{10}")


def _secret(name: str) -> str:
    value = os.environ.get(name)
    if value is None or not value or len(value) > MAX_SECRET_CHARS or "\x00" in value:
        raise ValueError(ERROR)
    return value


def _decode_base64(value: str) -> bytes:
    if len(value) > MAX_SECRET_CHARS or "\x00" in value:
        raise ValueError(ERROR)
    compact = "".join(character for character in value if character not in ASCII_WHITESPACE)
    if not compact:
        raise ValueError(ERROR)
    try:
        encoded = compact.encode("ascii")
        decoded = base64.b64decode(encoded, validate=True)
    except (UnicodeEncodeError, binascii.Error, ValueError):
        raise ValueError(ERROR) from None
    if not decoded or len(decoded) > MAX_MATERIAL_BYTES:
        raise ValueError(ERROR)
    return decoded


def _der_sequence(value: bytes) -> bytes:
    """Require one complete, definite-length, non-empty DER SEQUENCE."""
    if len(value) < MIN_DER_BYTES or value[0] != 0x30:
        raise ValueError(ERROR)
    marker = value[1]
    if marker < 0x80:
        header = 2
        length = marker
    else:
        width = marker & 0x7F
        if width == 0 or width > 4 or len(value) < 2 + width:
            raise ValueError(ERROR)
        length_bytes = value[2 : 2 + width]
        if length_bytes[0] == 0:
            raise ValueError(ERROR)
        header = 2 + width
        length = int.from_bytes(length_bytes, "big")
        if length < 0x80:
            raise ValueError(ERROR)
    if length < 2 or header + length != len(value):
        raise ValueError(ERROR)
    return value


def decode_p12(value: str) -> bytes:
    """Decode strict Base64 whose complete payload is a DER SEQUENCE."""
    return _der_sequence(_decode_base64(value))


def decode_p8(value: str) -> bytes:
    """Accept canonical PKCS#8 PEM text or Base64 of that PEM."""
    if len(value) > MAX_SECRET_CHARS or "\x00" in value:
        raise ValueError(ERROR)
    if value.startswith(P8_BEGIN):
        try:
            text = value.encode("ascii").decode("ascii")
        except UnicodeError:
            raise ValueError(ERROR) from None
    else:
        try:
            text = _decode_base64(value).decode("ascii")
        except UnicodeError:
            raise ValueError(ERROR) from None
    text = text.replace("\r\n", "\n")
    if "\r" in text:
        raise ValueError(ERROR)
    if text.endswith("\n"):
        text = text[:-1]
    lines = text.split("\n")
    if len(lines) < 3 or lines[0] != P8_BEGIN or lines[-1] != P8_END:
        raise ValueError(ERROR)
    body_lines = lines[1:-1]
    if any(
        not line or any(character in ASCII_WHITESPACE for character in line)
        for line in body_lines
    ):
        raise ValueError(ERROR)
    der = _der_sequence(_decode_base64("".join(body_lines)))
    body = base64.b64encode(der).decode("ascii")
    canonical = "\n".join((P8_BEGIN, *textwrap.wrap(body, 64), P8_END, ""))
    encoded = canonical.encode("ascii")
    if len(encoded) > MAX_MATERIAL_BYTES:
        raise ValueError(ERROR)
    return encoded


def validate_identifiers(key_id: str, issuer: str) -> None:
    if not KEY_ID.fullmatch(key_id):
        raise ValueError(ERROR)
    try:
        parsed = uuid.UUID(issuer)
    except (AttributeError, ValueError):
        raise ValueError(ERROR) from None
    if str(parsed) != issuer.lower():
        raise ValueError(ERROR)


def _checked_output(path: Path) -> Path:
    if not path.is_absolute() or path.name in ("", ".", ".."):
        raise ValueError(ERROR)
    parent = path.parent
    if parent.is_symlink() or not parent.is_dir() or path.exists() or path.is_symlink():
        raise ValueError(ERROR)
    return path


def write_new(path: Path, payload: bytes) -> None:
    """Publish an owner-only file atomically without replacing an existing path."""
    path = _checked_output(path)
    temporary: Path | None = None
    published = False
    try:
        descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        temporary = Path(name)
        os.chmod(temporary, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        _checked_output(path)
        if os.name == "nt":
            # Windows rename is atomic within a volume and refuses an existing target.
            os.rename(temporary, path)
        else:
            # A same-filesystem hard link atomically publishes without replacement.
            os.link(temporary, path, follow_symlinks=False)
        published = True
        if temporary.exists():
            temporary.unlink()
        temporary = None
        os.chmod(path, 0o600)
        details = path.stat(follow_symlinks=False)
        if not stat.S_ISREG(details.st_mode) or (
            os.name != "nt" and stat.S_IMODE(details.st_mode) != 0o600
        ):
            raise ValueError(ERROR)
    except (OSError, ValueError):
        try:
            if published:
                path.unlink()
        except OSError:
            pass
        raise ValueError(ERROR) from None
    finally:
        if temporary is not None:
            try:
                temporary.unlink()
            except OSError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("identifiers")
    for command in ("p12", "p8"):
        child = subparsers.add_parser(command)
        child.add_argument("output", type=Path)
    arguments = parser.parse_args()
    try:
        if arguments.command == "identifiers":
            validate_identifiers(_secret("APPLE_API_KEY_ID"), _secret("APPLE_API_ISSUER"))
        elif arguments.command == "p12":
            write_new(arguments.output, decode_p12(_secret("APPLE_CERTIFICATE_P12")))
        else:
            write_new(arguments.output, decode_p8(_secret("APPLE_API_KEY_P8")))
    except ValueError:
        print(ERROR, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
