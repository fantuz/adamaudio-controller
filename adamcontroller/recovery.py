"""Demo-only stereo recovery checkpoints and portable, data-only recovery packages."""

import errno
import json
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import uuid4

from .models import active_model
from .presets import Preset, _checksum, _save_json, _unique

_FORMAT = "adamaudio-controller/demo-recovery"
_LIMIT = 16384
_PHASES = ("prepared", "left", "verified")
DAMAGED_NOTICE = "Check the Demo recovery file under Tools → Stereo presets."
INTERRUPTED_NOTICE = "Interrupted Demo operation. Review recovery under Tools → Stereo presets."


def journal_path(root, model):
    if not model or active_model(model) != model:
        raise ValueError("Choose an A Series Demo model for recovery.")
    return Path(root) / f"{model}.json"


@dataclass(frozen=True)
class Journal:
    """Measured checkpoints, never executable actions or connection details."""

    before: Preset
    target: Preset
    phase: str
    recovering: bool
    started: int

    @classmethod
    def begin(cls, before, target, *, recovering):
        return cls(
            before.copy("Before recovery" if recovering else "Before recall"),
            target.copy("Requested pair"),
            "prepared",
            recovering,
            int(time.time()),
        )

    def __post_init__(self):
        if (
            self.phase not in _PHASES
            or type(self.recovering) is not bool
            or type(self.started) is not int
            or not 0 < self.started < 253402300800
        ):
            raise ValueError("Invalid Demo recovery checkpoint.")
        for pair in (self.before, self.target):
            for side in pair.sides:
                if side["model"] != self.model or side["level"] is None:
                    raise ValueError("Demo recovery requires matching models and known trims.")

    @property
    def model(self):
        return self.before.sides[0]["model"]

    @property
    def pending(self):
        return self.phase != "verified"

    @property
    def backup(self):
        # If another interruption occurs during recovery keep the original target.
        if self.pending and self.recovering:
            return self.target.copy("Before recall")
        return self.before.copy()

    @property
    def checkpoint(self):
        if self.phase == "prepared":
            return self.before.copy()
        if self.phase == "left":
            return Preset(
                "Left verified", (self.target.sides[0].copy(), self.before.sides[1].copy())
            )
        return self.target.copy("Both verified")

    @property
    def status(self):
        operation = "Recovery" if self.recovering else "Recall"
        status = {
            "prepared": "pair backed up, final values unverified",
            "left": "Left verified, Right unconfirmed",
            "verified": "both channels verified",
        }
        return f"{operation} · {status[self.phase]}"

    def advance(self, observed):
        if not self.pending:
            raise ValueError("Recovery checkpoint already complete.")
        next_entry = replace(self, phase="left" if self.phase == "prepared" else "verified")
        if observed.sides != next_entry.checkpoint.sides:
            raise RuntimeError("Pair readback differs from the expected checkpoint.")
        return next_entry


def save_journal(path, entry):
    # Preset names can identify a studio. Keep only validated channel values.
    entry = replace(entry, before=entry.before.copy(), target=entry.target.copy())
    doc = {
        "format": _FORMAT,
        "schema": 1,
        "started": entry.started,
        "phase": entry.phase,
        "recovering": entry.recovering,
        "before": entry.before.sides,
        "target": entry.target.sides,
    }
    _save_json(path, doc)
    if os.name == "posix":
        descriptor = os.open(Path(path).parent, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        except OSError as exc:
            # Some filesystems allow file fsync and atomic rename only.
            if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
                raise
        finally:
            os.close(descriptor)


def load_package(path, model):
    with Path(path).open("rb") as stream:
        raw = stream.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise ValueError("Demo recovery file exceeds 16 KiB.")
    try:
        doc = json.loads(raw, object_pairs_hook=_unique)
        if (
            type(doc) is not dict
            or doc.keys()
            != {"format", "schema", "started", "phase", "recovering", "before", "target", "sha256"}
            or doc["format"] != _FORMAT
            or type(doc["schema"]) is not int
            or doc["schema"] != 1
            or type(doc["before"]) is not list
            or type(doc["target"]) is not list
        ):
            raise ValueError
        expected = doc.pop("sha256")
        if expected != _checksum(doc):
            raise ValueError
        entry = Journal(
            Preset(
                "Before recovery" if doc["recovering"] else "Before recall", tuple(doc["before"])
            ),
            Preset("Requested pair", tuple(doc["target"])),
            doc["phase"],
            doc["recovering"],
            doc["started"],
        )
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError("Invalid Demo recovery data or checksum.") from exc
    if entry.model != model:
        raise ValueError(f"Choose the matching {entry.model} Demo pair.")
    return entry


def read_journal(path, model):
    try:
        return load_package(path, model)
    except FileNotFoundError:
        return None


def startup_notice(root, model):
    try:
        entry = read_journal(journal_path(root, model), model)
    except (OSError, ValueError):
        return DAMAGED_NOTICE
    if entry and entry.pending:
        return INTERRUPTED_NOTICE
    return ""


@contextmanager
def writer_lock(path):
    # QLockFile detects dead app processes. Never evict an active writer on a timeout.
    from PySide6.QtCore import QLockFile

    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = QLockFile(str(path) + ".lock")
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        raise OSError("Demo recovery storage is busy or unavailable. Refresh and try again.")
    try:
        yield
    finally:
        lock.unlock()


def quarantine(root, model):
    """Preserve a broken file only after explicit confirmation in the UI."""
    path = journal_path(root, model)
    with writer_lock(path):
        try:
            load_package(path, model)
        except ValueError:
            destination = path.with_suffix(f".{uuid4().hex}.damaged")
            path.rename(destination)
            return destination
        raise ValueError("The journal is valid. Refresh to review the available backup.")
