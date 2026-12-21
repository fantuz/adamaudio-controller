"""Version the last known-good Studio state before replacement under the Studio lock."""

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .presets import _checksum
from .studio import Studio

RETAIN = 24
_VERSION = re.compile(r"(\d{8}T\d{12}Z)-([a-f0-9]{64})\.json")


def _folder(path):
    return path.with_name(path.name + ".backups")


def _candidates(path):
    folder = _folder(path)
    if folder.is_symlink() or (hasattr(folder, "is_junction") and folder.is_junction()):
        raise ValueError("Studio backup storage must be a local directory, not a link.")
    if not folder.exists():
        return []
    return sorted(
        (p for p in folder.iterdir() if _VERSION.fullmatch(p.name)),
        reverse=True,
    )


def has_history(path):
    # Even damaged backups indicate that this is not a first run.
    return bool(_candidates(path))


def version_time(path):
    return datetime.strptime(path.name.split("-")[0], "%Y%m%dT%H%M%S%fZ")


def _verified(paths):
    for item in paths:
        try:
            version_time(item)
            _read(item)
        except (ValueError, OSError):
            continue
        yield item


def versions(path):
    return list(_verified(_candidates(path)))


def _read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Choose an ordinary Studio file.")
    studio = Studio.load(path)
    if match := _VERSION.fullmatch(path.name):
        if match[2] != _checksum(studio.document()):
            raise ValueError("The saved version changed. Choose another backup.")
    return studio


def _new_copy(studio, destination, *, automatic=False):
    """Publish a verified file without replacing an existing path, even after a race."""
    if destination.suffix.lower() != ".json" or (
        not automatic
        and (_VERSION.fullmatch(destination.name) or destination.parent.name.endswith(".backups"))
    ):
        raise ValueError("Use a new .json filename outside the backup history.")
    with TemporaryDirectory(dir=destination.parent) as temp:
        candidate = Path(temp) / "checked.json"
        studio.save(candidate)
        if _read(candidate).document() != studio.document():
            raise ValueError("The saved copy did not verify.")
        try:
            if os.name == "nt":
                # Windows rename refuses an existing destination, including on FAT.
                os.rename(candidate, destination)
            else:
                os.link(candidate, destination)
        except FileExistsError as exc:
            raise ValueError("Choose a new filename. Existing files are protected.") from exc
        except OSError as exc:
            raise ValueError("Choose a writable local folder and a new file name.") from exc


def _snapshot(path, previous):
    folder = _folder(path)
    folder.mkdir(mode=0o700, exist_ok=True)
    history = _candidates(path)
    digest = _checksum(previous.document())
    # A failed commit may already have saved a verified copy of this exact state.
    latest = next(_verified(history), None)
    if latest and latest.name.endswith(digest + ".json"):
        return latest, history
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    destination = folder / f"{stamp}-{digest}.json"
    _new_copy(previous, destination, automatic=True)
    if _read(destination).document() != previous.document():
        raise ValueError("Could not verify the automatic backup.")
    return destination, history


def _prune(snapshot, history):
    # Always keep the fresh checkpoint, even after a clock adjustment. A failed
    # cleanup must not turn a committed save into an apparent unsaved edit.
    others = [p for p in history if p != snapshot]
    if len(others) >= RETAIN:
        for index, item in enumerate(_verified(others), 1):
            if index >= RETAIN:
                try:
                    item.unlink()
                except OSError:
                    pass  # Retry on the next successful save.


def protected_save(studio, path, expected):
    """Refuse to overwrite external edits, invalid data or an unprotected last version."""
    try:
        previous = _read(path)
        if _checksum(previous.document()) != expected:
            raise ValueError("Studio changed on disk. Reopen it before saving.")
        document = studio.document()
        if document == previous.document():
            return expected
        snapshot, history = _snapshot(path, previous)
        if _checksum(_read(path).document()) != expected:
            raise ValueError("Studio changed during backup. Reopen it before saving.")
        studio.save(path)
        _prune(snapshot, history)
        return _checksum(document)
    except OSError as exc:
        raise ValueError("Check the Studio backup folder and available storage.") from exc


def _describe_room(room):
    pairs = []
    for pair in room.pairs:
        flags = " muted" if pair.muted else ""
        if pair.dimmed:
            flags += f" dimmed (restore +{pair.current.restore / 2:.1f} dB)"
        pairs.append(
            f"{pair.model} {pair.left / 2:+.1f}/{pair.right / 2:+.1f} dB"
            f" (limit {pair.ceiling / 2:+.1f}){flags}"
        )
    return " · ".join([room.name, *pairs, *room.subs])


def _inventory(studio):
    if studio is None:
        return {}
    entries = {r.id: ("Room", r, _describe_room(r)) for r in studio.rooms}
    members = {p.id: f"{r.name} {chr(65 + i)}" for r in studio.rooms for i, p in enumerate(r.pairs)}
    for group in studio.groups:
        detail = " · ".join([group.name, *(members[x] for x in group.members)])
        entries[group.id] = ("Group", group, detail)
    return entries


@dataclass(frozen=True)
class Preview:
    source: Path
    digest: str
    rows: tuple

    def recover(self, destination):
        snapshot = _read(self.source)
        if _checksum(snapshot.document()) != self.digest:
            raise ValueError("Backup changed since preview. Check it again.")
        _new_copy(snapshot, Path(destination))


def preview(source, current=None):
    source = Path(source)
    copy = _read(source)
    before, after = _inventory(current), _inventory(copy)
    rows = []
    for key in dict.fromkeys((*before, *after)):
        left, right = before.get(key), after.get(key)
        kind = (right or left)[0]
        if not left:
            state = "Recovered" if current is None else "Added"
        elif not right:
            state = "Removed"
        elif left[0] != right[0]:
            state = "Replaced"
        elif left[1] == right[1]:
            state = "Unchanged"
        elif left[2] == right[2]:
            state = "History or ID"
        else:
            state = "Changed"
        rows.append((state, kind, left[2] if left else "—", right[2] if right else "—"))
    rows.sort(key=lambda row: row[0] == "Unchanged")
    return Preview(source, _checksum(copy.document()), tuple(rows))
