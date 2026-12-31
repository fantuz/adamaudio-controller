#!/usr/bin/env python3
"""Maintain a bounded, secret-free receipt for protected Apple signing."""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

FORMAT = "adamaudio-controller/apple-signing-phase"
SCHEMA = 1
MAX_RECEIPT_BYTES = 4096
PHASES = (
    "pending",
    "release_context",
    "architecture",
    "secret_presence",
    "team_normalization",
    "identifier_validation",
    "workspace_create",
    "p12_decode",
    "p8_decode",
    "p8_validate",
    "issuer_fetch",
    "issuer_digest",
    "keychain_create",
    "issuer_import",
    "identity_import",
    "key_partition",
    "identity_inventory",
    "identity_select",
    "search_snapshot",
    "search_activate",
    "identity_public_leaf",
    "probe_materialize",
    "probe_adhoc",
    "identity_probe_sign",
    "identity_probe_policy",
    "identity_probe_extract",
    "identity_probe_pin",
    "notary_profile",
    "input_receipt",
    "object_sign",
    "notary_submit",
    "staple",
    "reopen_verify",
    "complete",
)
PRIMARY_RESULTS = ("running", "failed", "passed")
CLEANUP_RESULTS = ("not_started", "completed", "retained_locked", "failed")
KEYS = {
    "format",
    "schema",
    "phase",
    "phase_index",
    "primary_result",
    "cleanup",
}
ERROR = "Protected signing phase receipt rejected."
# ``phase_index`` is the closed ordinal of the current attempted phase. It is
# not a claim that the phase action succeeded; ``primary_result`` records that.


def initial_state() -> dict[str, object]:
    return {
        "format": FORMAT,
        "schema": SCHEMA,
        "phase": PHASES[0],
        "phase_index": 0,
        "primary_result": "running",
        "cleanup": "not_started",
    }


def validate(state: object) -> dict[str, object]:
    if not isinstance(state, dict) or set(state) != KEYS:
        raise ValueError(ERROR)
    phase = state.get("phase")
    phase_index = state.get("phase_index")
    if (
        state.get("format") != FORMAT
        or type(state.get("schema")) is not int
        or state["schema"] != SCHEMA
        or type(phase) is not str
        or phase not in PHASES
        or type(phase_index) is not int
        or phase_index != PHASES.index(phase)
        or state.get("primary_result") not in PRIMARY_RESULTS
        or state.get("cleanup") not in CLEANUP_RESULTS
    ):
        raise ValueError(ERROR)
    if (
        (state["primary_result"] == "running" and state["cleanup"] != "not_started")
        or (state["primary_result"] == "passed" and phase != PHASES[-1])
    ):
        raise ValueError(ERROR)
    return state


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    if len({key for key, _value in pairs}) != len(pairs):
        raise ValueError(ERROR)
    return dict(pairs)


def _checked_path(path: Path, *, existing: bool) -> Path:
    if not path.is_absolute() or path.name in ("", ".", ".."):
        raise ValueError(ERROR)
    if path.parent.is_symlink() or not path.parent.is_dir():
        raise ValueError(ERROR)
    if not existing:
        if path.exists() or path.is_symlink():
            raise ValueError(ERROR)
        return path
    try:
        details = path.stat(follow_symlinks=False)
    except OSError:
        raise ValueError(ERROR) from None
    if (
        path.is_symlink()
        or not stat.S_ISREG(details.st_mode)
        or details.st_size > MAX_RECEIPT_BYTES
        or (os.name != "nt" and stat.S_IMODE(details.st_mode) != 0o600)
    ):
        raise ValueError(ERROR)
    return path


def _write(path: Path, state: dict[str, object], *, existing: bool) -> None:
    validate(state)
    path = _checked_path(path, existing=existing)
    payload = (json.dumps(state, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "ascii"
    )
    if len(payload) > MAX_RECEIPT_BYTES:
        raise ValueError(ERROR)
    temporary: Path | None = None
    try:
        descriptor, name = tempfile.mkstemp(
            dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
        )
        temporary = Path(name)
        os.chmod(temporary, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if existing:
            _checked_path(path, existing=True)
        os.replace(temporary, path)
        temporary = None
        os.chmod(path, 0o600)
        _checked_path(path, existing=True)
    except (OSError, ValueError):
        raise ValueError(ERROR) from None
    finally:
        if temporary is not None:
            try:
                temporary.unlink()
            except OSError:
                pass


def initialize(path: Path) -> None:
    _write(path, initial_state(), existing=False)


def load(path: Path) -> dict[str, object]:
    path = _checked_path(path, existing=True)
    try:
        raw = path.read_bytes()
        if len(raw) > MAX_RECEIPT_BYTES:
            raise ValueError(ERROR)
        state = json.loads(raw.decode("ascii"), object_pairs_hook=_unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError(ERROR) from None
    return validate(state)


def advance(path: Path, phase: str) -> None:
    if phase not in PHASES or phase == PHASES[0]:
        raise ValueError(ERROR)
    state = load(path)
    expected = int(state["phase_index"]) + 1
    if (
        state["primary_result"] != "running"
        or state["cleanup"] != "not_started"
        or expected >= len(PHASES)
        or PHASES[expected] != phase
    ):
        raise ValueError(ERROR)
    state["phase"] = phase
    state["phase_index"] = expected
    _write(path, state, existing=True)


def set_primary_result(path: Path, result: str) -> None:
    if result not in ("failed", "passed"):
        raise ValueError(ERROR)
    state = load(path)
    if state["primary_result"] != "running" or state["cleanup"] != "not_started":
        raise ValueError(ERROR)
    if result == "passed" and state["phase"] != PHASES[-1]:
        raise ValueError(ERROR)
    state["primary_result"] = result
    _write(path, state, existing=True)


def set_cleanup(path: Path, result: str) -> None:
    if result not in CLEANUP_RESULTS[1:]:
        raise ValueError(ERROR)
    state = load(path)
    if state["primary_result"] == "running" or state["cleanup"] != "not_started":
        raise ValueError(ERROR)
    state["cleanup"] = result
    _write(path, state, existing=True)


def advance_from_environment(phase: str) -> None:
    value = os.environ.get("ADAM_SIGNING_RECEIPT")
    if value:
        advance(Path(value), phase)


def summary_line(path: Path) -> str:
    state = load(path)
    return (
        "ADAM_SIGNING_DIAGNOSTIC "
        f"phase={state['phase']} "
        f"predicate={state['primary_result']} "
        f"count={state['phase_index']} "
        f"cleanup={state['cleanup']}"
    )


def summarize(path: Path, summary: Path | None = None) -> int:
    try:
        line = summary_line(path)
        status = 0
    except ValueError:
        line = (
            "ADAM_SIGNING_DIAGNOSTIC "
            "phase=invalid predicate=invalid count=0 cleanup=invalid"
        )
        status = 1
    print(line)
    if summary is not None:
        try:
            with summary.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(line + "\n")
        except OSError:
            return 1
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("initialize", "phase", "result", "cleanup", "summarize"):
        child = subparsers.add_parser(command)
        child.add_argument("receipt", type=Path)
        if command == "phase":
            child.add_argument("value", choices=PHASES[1:])
        elif command == "result":
            child.add_argument("value", choices=("failed", "passed"))
        elif command == "cleanup":
            child.add_argument("value", choices=CLEANUP_RESULTS[1:])
        elif command == "summarize":
            child.add_argument("--summary", type=Path)
    arguments = parser.parse_args()
    try:
        if arguments.command == "initialize":
            initialize(arguments.receipt)
        elif arguments.command == "phase":
            advance(arguments.receipt, arguments.value)
        elif arguments.command == "result":
            set_primary_result(arguments.receipt, arguments.value)
        elif arguments.command == "cleanup":
            set_cleanup(arguments.receipt, arguments.value)
        else:
            return summarize(arguments.receipt, arguments.summary)
    except ValueError:
        print(ERROR, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
