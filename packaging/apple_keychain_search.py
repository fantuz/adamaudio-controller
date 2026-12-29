#!/usr/bin/env python3
"""Encode a macOS user-keychain search list without shell evaluation."""

from __future__ import annotations

import argparse
import ast
import json
import sys
import unicodedata
from pathlib import PurePosixPath

ERROR = "Unable to preserve the user keychain search list."


def validate(paths: object) -> list[str]:
    if not isinstance(paths, list):
        raise ValueError(ERROR)
    checked = []
    for path in paths:
        if (
            not isinstance(path, str)
            or not PurePosixPath(path).is_absolute()
            or not path
            or any(unicodedata.category(character).startswith("C") for character in path)
        ):
            raise ValueError(ERROR)
        checked.append(path)
    if len(set(checked)) != len(checked):
        raise ValueError(ERROR)
    return checked


def parse_security_listing(text: str) -> list[str]:
    paths = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            path = ast.literal_eval(line.strip())
        except (SyntaxError, ValueError):
            raise ValueError(ERROR) from None
        paths.append(path)
    return validate(paths)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("capture", "emit"))
    parser.add_argument("snapshot", type=argparse.FileType("r+", encoding="utf-8"))
    args = parser.parse_args()
    try:
        if args.mode == "capture":
            paths = parse_security_listing(sys.stdin.read())
            args.snapshot.seek(0)
            args.snapshot.truncate()
            json.dump(paths, args.snapshot, ensure_ascii=True)
            args.snapshot.write("\n")
            args.snapshot.flush()
        else:
            paths = validate(json.load(args.snapshot))
            for path in paths:
                sys.stdout.buffer.write(path.encode("utf-8") + b"\0")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        print(ERROR, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
