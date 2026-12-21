"""Local A Series history, keyed by model and serial with legacy A7V compatibility."""

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .backplate import validate_mode, validate_values
from .models import active_model

HistorySerial = str | tuple[str, str]


@dataclass(frozen=True)
class Entry:
    id: int
    created: str
    reason: str
    mode: str
    values: dict[str, int]


def _default_path() -> Path:
    fallback = Path.home() / ".adamaudio-controller" / "history.sqlite3"
    try:
        from PySide6.QtCore import QCoreApplication, QStandardPaths
    except ImportError:
        return fallback

    if QCoreApplication.instance() is not None:
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        if Path(base).is_absolute():
            return Path(base) / "history.sqlite3"
    return fallback


def history_serial(model: str, serial: str) -> HistorySerial:
    """Keep the original A7V key. Partition other devices by canonical model."""
    model = active_model(model)
    if not model:
        raise ValueError("History requires a supported A Series model.")
    if not isinstance(serial, str) or not serial.strip() or not serial.isprintable():
        raise ValueError("A monitor serial number is required for history.")
    return serial if model == "A7V" else (model, serial)


def _monitor_key(serial: HistorySerial) -> str:
    if isinstance(serial, tuple) and len(serial) == 2:
        identity = history_serial(*serial)
    else:
        identity = history_serial("A7V", serial)
    # The separator cannot occur in a printable serial, including a legacy A7V key.
    material = identity if isinstance(identity, str) else "\0".join(identity)
    return hashlib.sha256(material.encode()).hexdigest()


def _positive(value: int) -> bool:
    return type(value) is int and 0 < value < 2**63


def _validate(mode, values, reason):
    validate_mode(mode, {})
    validate_values(values)
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("A history reason is required.")


def _checksum(key, fields):
    # Bind the complete row to the selected device and id, including the raw JSON.
    return hashlib.sha256(json.dumps([key, *fields]).encode()).hexdigest()


def _entry(key, row) -> Entry:
    try:
        identifier, created, reason, mode, settings, checksum = row
        if not _positive(identifier) or checksum != _checksum(key, row[:-1]):
            raise ValueError
        if datetime.fromisoformat(created).tzinfo != timezone.utc:
            raise ValueError
        values = json.loads(settings)
        _validate(mode, values, reason)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError("Damaged monitor history entry. Restore was blocked.") from exc
    return Entry(identifier, created, reason, mode, values)


Snapshot = tuple[HistorySerial, str, dict[str, int], str]


def _prepare(serial, mode, values, reason):
    key = _monitor_key(serial)
    _validate(mode, values, reason)
    return key, mode, json.dumps(values, sort_keys=True), reason


def _insert(db, key, mode, settings, reason):
    # The write lock protects the id included in each row's checksum.
    identifier = db.execute("SELECT coalesce(max(id), 0) FROM history").fetchone()[0] + 1
    fields = (identifier, datetime.now(timezone.utc).isoformat(), reason, mode, settings)
    row = (*fields, _checksum(key, fields))
    entry = _entry(key, row)
    result = db.execute(
        "INSERT INTO history(id, created, reason, mode, settings, checksum, monitor) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (*row, key),
    )
    if result.rowcount != 1:
        raise OSError("Monitor history entry was not saved.")
    return entry


class History:
    """Each operation owns and closes its connection, including on a failed commit."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else _default_path()
        if str(self.path) == ":memory:":
            raise ValueError("Use a temporary database file for demo history.")

    @contextmanager
    def _database(self, *, write=False):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("PRAGMA synchronous = FULL")
                db.execute("PRAGMA fullfsync = ON")
                # Include creation of a fresh schema in the first durable write.
                # Otherwise SQLite commits the table and index separately.
                if write:
                    db.execute("BEGIN IMMEDIATE")
                db.execute(
                    """CREATE TABLE IF NOT EXISTS history (
                        id INTEGER PRIMARY KEY, monitor TEXT NOT NULL, created TEXT NOT NULL,
                        reason TEXT NOT NULL, mode TEXT NOT NULL, settings TEXT NOT NULL,
                        checksum TEXT NOT NULL
                    )"""
                )
                db.execute("CREATE INDEX IF NOT EXISTS by_monitor ON history(monitor, id)")
                yield db
        except sqlite3.Error as exc:
            raise OSError(f"Could not access monitor history. {exc}") from exc

    def record(
        self, serial: HistorySerial, mode: str, values: dict[str, int], reason: str
    ) -> Entry:
        """Save a full snapshot with an app-supplied label free of device identifiers."""
        row = _prepare(serial, mode, values, reason)
        with self._database(write=True) as db:
            return _insert(db, *row)

    def record_pair(self, left: Snapshot, right: Snapshot) -> tuple[Entry, Entry]:
        """Commit both baseline snapshots together before starting a Demo recall."""
        first, second = _prepare(*left), _prepare(*right)
        if first[0] == second[0]:
            raise ValueError("A stereo backup requires two different monitors.")
        with self._database(write=True) as db:
            return _insert(db, *first), _insert(db, *second)

    def list(self, serial: HistorySerial, limit: int = 100) -> list[Entry]:
        key = _monitor_key(serial)
        if not _positive(limit):
            raise ValueError("History limit must be a positive integer.")
        with self._database() as db:
            rows = db.execute(
                "SELECT id, created, reason, mode, settings, checksum FROM history "
                "WHERE monitor = ? ORDER BY id DESC LIMIT ?",
                (key, limit),
            )
            return [_entry(key, row) for row in rows]

    def get(self, serial: HistorySerial, id: int) -> Entry:
        key = _monitor_key(serial)
        if not _positive(id):
            raise ValueError("Invalid monitor history id.")
        with self._database() as db:
            row = db.execute(
                "SELECT id, created, reason, mode, settings, checksum FROM history "
                "WHERE monitor = ? AND id = ?",
                (key, id),
            ).fetchone()
        if row is None:
            raise ValueError("History entry unavailable for this monitor.")
        return _entry(key, row)
