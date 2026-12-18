"""Local .adamproject exchange. No external paths, executable entries or implicit recall."""

import hashlib
import io
import json
import stat
import tempfile
import zipfile
from dataclasses import replace
from pathlib import Path

from . import librarydata
from .library import MAX_BYTES, MAX_GROUP_BYTES, MAX_LINKS, _local, _text

FORMAT = "adamproject-1"
LIMIT = MAX_GROUP_BYTES + 2 * 1024**2
MANIFEST = "manifest.json"


def _json(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, allow_nan=False).encode()


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate archive field.")
    return result


def _archive_file(path):
    path = _local(path)
    if path.suffix.lower() != ".adamproject":
        raise ValueError("Choose a .adamproject file.")
    return path


def _payload(n):
    return f"files/{n:02d}.json"


def export_archive(lib, uid, destination, *, private=True):
    """Include the selected revision and direct links. Privacy mode is report only."""
    path = _archive_file(destination)
    if type(private) is not bool:
        raise ValueError("Choose a report or a full backup.")
    main = lib.get(uid)
    entries = [main] + [lib.get(other) for other in main.links]
    if len(entries) > MAX_LINKS + 1:
        raise ValueError("Too many linked files.")
    rows = []
    remaining = MAX_GROUP_BYTES
    with tempfile.TemporaryFile() as tmp:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as z:
            for n, item in enumerate(entries):
                src = lib.path(item.uid, item.revision)
                if private:
                    # Use only controlled templates. Even a filename or an annotation can identify a user.
                    data = _json(librarydata.public_summary(src))
                else:
                    with src.open("rb") as f:
                        data = f.read(min(remaining, MAX_BYTES) + 1)
                if len(data) > min(remaining, MAX_BYTES):
                    raise ValueError("Archive data exceeds the size limit.")
                remaining -= len(data)
                row = {"size": len(data), "sha256": _hash(data)}
                if not private:
                    row["title"] = item.title
                rows.append(row)
                z.writestr(_payload(n), data)
            manifest = {"format": FORMAT, "report": private, "items": rows}
            z.writestr(MANIFEST, _json(dict(manifest, sha256=_hash(_json(manifest)))))
        if tmp.tell() > LIMIT:
            raise ValueError("The archive is too large.")
        tmp.seek(0)
        with path.open("xb") as dest:
            try:
                while buf := tmp.read(1024 * 1024):
                    dest.write(buf)
                dest.flush()
            except OSError:
                dest.close()
                path.unlink(missing_ok=True)
                raise
    return path


def _members(z):
    entries = z.infolist()
    if not 2 <= len(entries) <= MAX_LINKS + 2:
        raise ValueError("Unexpected archive size.")
    names = [_payload(n) for n in range(len(entries) - 1)] + [MANIFEST]
    if [e.orig_filename for e in entries] != names or z.comment:
        raise ValueError("Unexpected or duplicate archive names.")
    for e in entries:
        if (
            e.compress_type != zipfile.ZIP_STORED
            or e.compress_size != e.file_size
            or e.file_size > MAX_BYTES
            or e.flag_bits
            or e.extra
            or e.comment
            or stat.S_IFMT(e.external_attr >> 16) not in (0, stat.S_IFREG)
        ):
            raise ValueError("Unsupported archive member.")
    if (
        entries[-1].file_size > 128 * 1024
        or sum(e.file_size for e in entries[:-1]) > MAX_GROUP_BYTES
    ):
        raise ValueError("Archive exceeds its size limit.")
    meta = json.loads(z.read(MANIFEST), object_pairs_hook=_unique)
    if not isinstance(meta, dict) or set(meta) != {"format", "sha256", "report", "items"}:
        raise ValueError("Invalid archive manifest.")
    digest = meta.pop("sha256")
    if digest != _hash(_json(meta)) or meta["format"] != FORMAT or type(meta["report"]) is not bool:
        raise ValueError("Incorrect archive version or manifest checksum.")
    if not isinstance(meta["items"], list) or len(meta["items"]) != len(entries) - 1:
        raise ValueError("Missing archive data.")
    return meta


def _inspect(path, lib=None, expected=None):
    path = _archive_file(path)
    if not stat.S_ISREG(path.lstat().st_mode) or path.stat().st_size > LIMIT:
        raise ValueError("Choose a regular local archive up to 130 MiB.")
    with path.open("rb") as f:
        raw = f.read(LIMIT + 1)
    digest = _hash(raw)
    if expected is not None and digest != expected:
        raise ValueError("The archive changed after preview. Inspect it again.")
    if len(raw) > LIMIT or not raw.startswith(b"PK\x03\x04"):
        raise ValueError("Invalid project archive.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z, tempfile.TemporaryDirectory() as folder:
            meta = _members(z)
            report = meta["report"]
            if report and lib is not None:
                raise ValueError("Report only. A full archive is required for import.")
            lines = [
                "Report only · no project data" if report else "Restorable · full project data",
                digest,
            ]
            paths, titles = [], []
            for n, row in enumerate(meta["items"]):
                keys = {"size", "sha256"} if report else {"size", "sha256", "title"}
                if not isinstance(row, dict) or set(row) != keys or type(row["size"]) is not int:
                    raise ValueError("Invalid file description.")
                data = z.read(_payload(n))
                if len(data) != row["size"] or _hash(data) != row["sha256"]:
                    raise ValueError("Damaged project archive. No items imported.")
                if report:
                    if len(data) > 64 * 1024:
                        raise ValueError("Oversized report.")
                    summary = json.loads(data, object_pairs_hook=_unique)
                    if not isinstance(summary, dict) or set(summary) != {
                        "kind",
                        "models",
                        "summary",
                    }:
                        raise ValueError("Invalid report.")
                    lines.append(_text(summary["kind"]) + " · " + _text(summary["summary"], 2000))
                else:
                    # Generate a local name. No extraction using archive-provided paths.
                    p = Path(folder) / f"snapshot{n}.json"
                    p.write_bytes(data)
                    paths.append(p)
                    titles.append(_text(row["title"]))
                    info = librarydata.inspect_file(p)
                    lines.append(f"{titles[-1]} · {info.kind} · {info.summary}")
            if lib is not None:
                return lib.import_group(paths, titles=titles)
            return lines
    except (
        zipfile.BadZipFile,
        NotImplementedError,
        UnicodeError,
        RecursionError,
        OverflowError,
        TypeError,
    ) as exc:
        raise ValueError("Invalid or incomplete project archive.") from exc


def preview_archive(path):
    return _inspect(path)


def import_archive(lib, path, *, expected=None):
    return _inspect(path, lib, expected)


def load_example(lib):
    """Explicit opt-in. Nothing here touches the active Studio or recovery data."""
    from . import bassio, survey, surveyio
    from .bass import Layout, Sub
    from .projects import Project
    from .scenes import capture
    from .studio import Studio

    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        paths = [base / f"{name}.json" for name in ("Desk bass", "Guided seat", "Studio pair")]
        layout = Layout(subs=(Sub(),))
        bassio.save(paths[0], bassio.Workspace(layout))
        survey.save(
            paths[1], [surveyio.example({"mode": "Guided", "side": s}) for s in ("Left", "Right")]
        )
        studio = Studio()
        project = Project.from_studio(studio)
        project.add(capture(studio, studio.rooms[0].pairs[0].id, "Reference"))
        project.save(paths[2])
        updated = base / "alternate.json"
        bassio.save(updated, bassio.Workspace(replace(layout, hp_hz=100, lp_hz=100)))
        entries = lib.import_group(paths)
        uid = entries[0].uid
        lib.checkpoint(uid, "100 Hz crossover", path=updated, detached=True)
        entries[0] = lib.get(uid)
        return entries
