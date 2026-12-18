"""Offline Project Library. Private originals stay outside the library.

Each checkpoint references an immutable, content-addressed copy. A transaction
commits the revision and catalog metadata together, after the copy is durable.
The search index is disposable. It can be rebuilt without any original files.
"""

import errno
import hashlib
import json
import os
import re
import sqlite3
import stat
import tempfile
from contextlib import ExitStack, closing, contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .librarydata import inspect_file

MAX_ENTRIES = 10_000
MAX_VERSIONS = 1_000
MAX_LINKS = 32
MAX_BYTES = 48 * 1024 * 1024
MAX_GROUP_BYTES = 128 * 1024 * 1024


@dataclass(frozen=True)
class Entry:
    uid: str
    title: str
    kind: str
    models: tuple[str, ...]
    created: str
    tags: tuple[str, ...]
    favorite: bool
    summary: str
    thumbnail: tuple[float, ...]
    links: tuple[str, ...]
    revision: int
    source: str | None


@dataclass(frozen=True)
class Version:
    rev: int
    label: str
    created: str
    sha256: str


def _now():
    return datetime.now(timezone.utc).isoformat()


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _text(value, limit=120):
    if (
        not isinstance(value, str)
        or not value.isprintable()
        or not 1 <= len(value.strip()) <= limit
    ):
        raise ValueError(f"Enter 1 to {limit} printable characters.")
    return value.strip()


def _metadata(title, tags, favorite):
    if type(favorite) is not bool or not isinstance(tags, (list, tuple)) or len(tags) > 16:
        raise ValueError("Use up to 16 tags and a favorite flag.")
    tags = tuple(_text(tag, 32) for tag in tags)
    if len({tag.casefold() for tag in tags}) != len(tags):
        raise ValueError("Use each tag only once.")
    return _text(title), tags, favorite


def _local(path):
    """Reject network names, device paths and links before reading the selected file."""
    if not isinstance(path, (Path, str)) or str(path).replace("\\", "/").startswith("//"):
        raise ValueError("Choose a local file.")
    path = Path(os.path.abspath(path))
    if os.name == "nt" and (":" in str(path)[len(path.drive) :] or path.is_reserved()):
        raise ValueError("Choose a regular local file.")
    if os.name == "nt":
        for item in (*reversed(path.parents), path):
            try:
                if item.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise ValueError("Choose a local file without links or junctions.")
            except FileNotFoundError:
                break
    elif path.is_symlink():
        raise ValueError("Choose the actual file rather than a link.")
    return path


def _read(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Choose a regular file.")
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        if size > MAX_BYTES:
            raise ValueError("The largest supported library file is 48 MiB.")
        data = stream.read(size + 1)
    if size != len(data):
        raise ValueError("The file changed while reading. Try again.")
    return data


@contextmanager
def _staged(folder, data):
    with tempfile.NamedTemporaryFile(dir=folder, suffix=".json", delete=False) as tmp:
        path = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            yield path
        finally:
            tmp.close()
            path.unlink(missing_ok=True)


def _sync_folder(path):
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        except OSError as exc:
            if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
                raise
        finally:
            os.close(fd)


def _entry(row):
    if row is None:
        raise ValueError("Select an existing library item.")
    uid, raw, checksum = row
    try:
        if _digest(raw.encode()) != checksum:
            raise ValueError
        fields = json.loads(raw)
        if fields["uid"] != uid:
            raise ValueError
        for key in ("models", "tags", "thumbnail", "links"):
            fields[key] = tuple(fields[key])
        return Entry(**fields)
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        raise ValueError("Damaged library metadata. Preserve the catalog and copies.") from None


def _version(uid, row):
    if row is None:
        raise ValueError("Select an existing version.")
    rev, label, created, sha, checksum = row
    if checksum != _digest(json.dumps([uid, rev, label, created, sha]).encode()):
        raise ValueError("Damaged version metadata. Choose another version.")
    return Version(rev, label, created, sha)


def _get(db, uid):
    if not isinstance(uid, str) or not re.fullmatch("[0-9a-f]{32}", uid):
        raise ValueError("Invalid library selection.")
    return _entry(db.execute("SELECT * FROM items WHERE uid=?", (uid,)).fetchone())


def _lookup(db, uid, rev):
    entry = _get(db, uid)
    if rev is None:
        rev = entry.revision
    if type(rev) is not int or not 1 <= rev <= entry.revision:
        raise ValueError("Choose an existing version.")
    row = db.execute(
        "SELECT rev, label, created, sha, checksum FROM versions WHERE uid=? AND rev=?", (uid, rev)
    ).fetchone()
    return _version(uid, row)


def _index_row(item):
    terms = [item.title, item.summary, item.kind, *item.models, *item.tags]
    return item.uid, item.created, " ".join(terms).casefold()


def _save(db, item):
    raw = json.dumps(asdict(item), allow_nan=False)
    db.execute(
        "INSERT INTO items VALUES (?, ?, ?) ON CONFLICT(uid) DO UPDATE SET "
        "data=excluded.data, checksum=excluded.checksum",
        (item.uid, raw, _digest(raw.encode())),
    )
    db.execute("INSERT OR REPLACE INTO idx.search VALUES (?, ?, ?)", _index_row(item))
    return item


def _attach(db, path):
    db.execute("ATTACH DATABASE ? AS idx", (str(path),))
    if not db.execute("SELECT 1 FROM idx.sqlite_master WHERE name='search'").fetchone():
        db.execute("CREATE TABLE idx.search(uid TEXT PRIMARY KEY, created TEXT, terms TEXT)")
        rows = db.execute("SELECT * FROM items")
        db.executemany(
            "INSERT INTO idx.search VALUES (?, ?, ?)", (_index_row(_entry(r)) for r in rows)
        )


class Library:
    def __init__(self, root=None):
        self.root = _local(
            root if root is not None else Path.home() / ".adamcontroller" / "library"
        )
        self.index_path = self.root / "index.sqlite3"
        self._records = self.root / "records.sqlite3"
        self._copies = self.root / "copies"

    @contextmanager
    def _db(self, *, indexed=False):
        # Acquire the catalog lock before touching the rebuildable search file.
        # No connection survives the operation or crosses threads.
        _local(self.root).mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            with closing(sqlite3.connect(_local(self._records), timeout=2)) as db, db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("PRAGMA fullfsync=ON")
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS items(uid TEXT PRIMARY KEY, data, checksum)")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS versions("
                    "uid TEXT, rev INTEGER, label TEXT, created TEXT, sha TEXT, checksum TEXT, "
                    "PRIMARY KEY(uid, rev))"
                )
                db.execute("CREATE INDEX IF NOT EXISTS by_sha ON versions(sha)")
                if indexed:
                    _attach(db, _local(self.index_path))
                yield db
        except sqlite3.Error as exc:
            raise OSError("Library unavailable. Retry or rebuild the search index.") from exc

    def rebuild(self):
        """Keep the previous index until the replacement has been fully built."""
        with self._db() as db:
            with tempfile.TemporaryDirectory(dir=self.root) as temporary:
                index = Path(temporary) / "index.sqlite3"
                with closing(sqlite3.connect(index)) as fresh, fresh:
                    fresh.execute(
                        "CREATE TABLE search(uid TEXT PRIMARY KEY, created TEXT, terms TEXT)"
                    )
                    count = 0
                    for row in db.execute("SELECT * FROM items"):
                        item = _entry(row)
                        fresh.execute("INSERT INTO search VALUES (?, ?, ?)", _index_row(item))
                        count += 1
                os.replace(index, _local(self.index_path))
                return count

    def entries(self, query="", *, kind="", model="", favorite=False):
        if not isinstance(query, str) or len(query) > 512:
            raise ValueError("Use a shorter search term.")
        with self._db(indexed=True) as db:
            rows = db.execute(
                "SELECT items.* FROM idx.search JOIN items USING(uid) "
                "WHERE instr(terms, ?) ORDER BY created DESC, items.rowid DESC",
                (query.strip().casefold(),),
            )
            return [
                item
                for item in map(_entry, rows)
                if (not kind or item.kind == kind)
                and (not model or model in item.models)
                and (not favorite or item.favorite)
            ]

    def get(self, uid):
        with self._db() as db:
            return _get(db, uid)

    def update(self, uid, *, title, tags, favorite):
        title, tags, favorite = _metadata(title, tags, favorite)
        with self._db(indexed=True) as db:
            item = _get(db, uid)
            return _save(db, replace(item, title=title, tags=tags, favorite=favorite))

    def link(self, uid, other_uid):
        with self._db(indexed=True) as db:
            item = _get(db, uid)
            _get(db, other_uid)
            if other_uid == uid or other_uid in item.links or len(item.links) >= MAX_LINKS:
                raise ValueError("Link up to 32 different items to this one.")
            return _save(db, replace(item, links=(*item.links, other_uid)))

    def unlink(self, uid, other_uid):
        with self._db(indexed=True) as db:
            item = _get(db, uid)
            if other_uid not in item.links:
                raise ValueError("Choose a linked item.")
            return _save(db, replace(item, links=tuple(i for i in item.links if i != other_uid)))

    def _copy(self, sha):
        if not isinstance(sha, str) or not re.fullmatch("[a-f0-9]{64}", sha):
            raise ValueError("Invalid checkpoint checksum.")
        return _local(_local(self._copies) / (sha + ".json"))

    def _verified(self, version):
        path = self._copy(version.sha256)
        if _digest(_read(path)) != version.sha256:
            raise ValueError("Damaged checkpoint. Choose another version.")
        return path

    @contextmanager
    def _saving(self):
        # Roll back new copies on a rejected batch before releasing the catalog lock.
        # A forced process exit can leave an unreferenced copy, never a partial entry.
        with self._db(indexed=True) as db, ExitStack() as cleanup:
            yield db, cleanup
            _sync_folder(self._copies)
            cleanup.pop_all()

    def _capture(self, source, cleanup, *, limit=MAX_BYTES):
        """Validate the exact bytes retained, even if the user edits the original."""
        path = _local(source)
        if path.stat().st_size > limit:
            raise ValueError("Reduce the total size of the selected files.")
        data = _read(path)
        if len(data) > limit:
            raise ValueError("Reduce the total size of the selected files.")
        sha = _digest(data)
        dest = self._copy(sha)
        dest.parent.mkdir(mode=0o700, exist_ok=True)
        if dest.exists():
            if _digest(_read(dest)) != sha:
                raise ValueError("The stored copy is damaged. Keep the original.")
            info = inspect_file(dest)
        else:
            with _staged(dest.parent, data) as tmp:
                info = inspect_file(tmp)
                os.replace(tmp, dest)
                cleanup.callback(dest.unlink, missing_ok=True)
        return sha, info, len(data)

    @staticmethod
    def _append(db, item, label, sha):
        version = Version(item.revision, label, _now(), sha)
        row = (item.uid, version.rev, label, version.created, sha)
        db.execute(
            "INSERT INTO versions VALUES(?, ?, ?, ?, ?, ?)",
            (*row, _digest(json.dumps(row).encode())),
        )
        _save(db, item)
        return version

    def _insert(self, paths, *, detached, titles=None, tags=(), favorite=False):
        if not isinstance(paths, (tuple, list)) or not 1 <= len(paths) <= MAX_LINKS + 1:
            raise ValueError("Select a project and at most 32 linked files.")
        if titles is None:
            titles = ("",) * len(paths)
        if not isinstance(titles, (list, tuple)) or len(titles) != len(paths):
            raise ValueError("Provide one title per library item.")
        ids = tuple(uuid4().hex for _ in paths)
        entries = []
        remaining = MAX_GROUP_BYTES
        with self._saving() as (db, cleanup):
            if db.execute("SELECT count(*) FROM items").fetchone()[0] + len(paths) > MAX_ENTRIES:
                raise ValueError("A library holds at most 10,000 items.")
            for uid, path, title in zip(ids, paths, titles):
                src = _local(path)
                name, keywords, star = _metadata(
                    src.stem[:120] if title == "" else title, tags, favorite
                )
                sha, info, size = self._capture(src, cleanup, limit=remaining)
                remaining -= size
                item = Entry(
                    uid,
                    name,
                    info.kind,
                    info.models,
                    _now(),
                    keywords,
                    star,
                    info.summary,
                    info.thumbnail,
                    ids[1:] if not entries else (),
                    1,
                    None if detached else str(src),
                )
                self._append(db, item, "Original", sha)
                entries.append(item)
        return entries

    def add(self, path, *, title="", tags=(), favorite=False):
        """Capture the initial checkpoint now, before subsequent outside edits."""
        return self._insert([path], detached=False, titles=(title,), tags=tags, favorite=favorite)[
            0
        ]

    def import_group(self, paths, *, titles=None):
        """All members and links appear in one commit. Discard temporary source paths."""
        return self._insert(paths, detached=True, titles=titles)

    def duplicate(self, uid, rev=None, title=""):
        item = self.get(uid)
        return self._insert(
            [self.path(uid, rev)],
            detached=True,
            tags=item.tags,
            titles=(item.title[:113] + " (copy)" if title == "" else title,),
        )[0]

    def checkpoint(self, uid, label, *, path=None, detached=False):
        label = _text(label)
        if type(detached) is not bool:
            raise ValueError("Use a boolean detach flag.")
        with self._saving() as (db, cleanup):
            item = _get(db, uid)
            count = db.execute("SELECT count(*) FROM versions WHERE uid=?", (uid,)).fetchone()[0]
            if count >= MAX_VERSIONS:
                raise ValueError("Keep up to 1,000 checkpoints. Review older versions first.")
            source = item.source if path is None else str(_local(path))
            previous = self._verified(_lookup(db, uid, None))
            sha, info, _ = self._capture(source or previous, cleanup)
            if info.kind != item.kind:
                raise ValueError("Checkpoint files must be the same kind as the original.")
            updated = replace(
                item,
                revision=item.revision + 1,
                source=None if detached else source,
                models=info.models,
                summary=info.summary,
                thumbnail=info.thumbnail,
            )
            return self._append(db, updated, label, sha)

    def versions(self, uid):
        with self._db() as db:
            item = _get(db, uid)
            rows = db.execute(
                "SELECT rev, label, created, sha, checksum FROM versions "
                "WHERE uid=? ORDER BY rev DESC",
                (uid,),
            )
            result = [_version(uid, row) for row in rows]
            if not result or result[0].rev != item.revision:
                raise ValueError("Missing latest checkpoint.")
            return result

    def status(self, uid):
        item = self.get(uid)
        try:
            with self._db() as db:
                version = _lookup(db, uid, item.revision)
                self._verified(version)
        except (ValueError, FileNotFoundError):
            return "Damaged"
        if item.source is None:
            return "Detached"
        try:
            return "Current" if _digest(_read(_local(item.source))) == version.sha256 else "Changed"
        except FileNotFoundError:
            return "Missing"
        except (OSError, ValueError):
            return "Unavailable"

    def relink(self, uid, path):
        path = _local(path)
        with self._db(indexed=True) as db:
            version = _lookup(db, uid, None)
            if _digest(_read(path)) != version.sha256:
                raise ValueError("Different contents. Choose a matching copy or add a checkpoint.")
            self._verified(version)
            return _save(db, replace(_get(db, uid), source=str(path)))

    def path(self, uid, rev=None):
        """Return a verified, managed copy for read-only use by the application."""
        with self._db() as db:
            return self._verified(_lookup(db, uid, rev))

    def restore(self, uid, rev, destination):
        """Write a new local file without replacing even a concurrently created file."""
        dest = _local(destination)
        if dest.resolve().is_relative_to(self.root.resolve()) or dest.exists():
            raise ValueError("Choose a new filename outside the library.")
        with self._db() as db:
            version = _lookup(db, uid, rev)
            data = _read(self._copy(version.sha256))
            if _digest(data) != version.sha256:
                raise ValueError("Damaged checkpoint. Choose another version.")
        with _staged(dest.parent, data) as tmp:
            inspect_file(tmp)
            if os.name == "nt":
                tmp.rename(dest)  # Windows refuses to replace an existing file.
            else:
                os.link(tmp, dest)
        return dest

    def prune(self, uid, keep, *, expected=None):
        """Keep the newest N versions. Retained revision numbers never change."""
        if type(keep) is not int or not 1 <= keep <= MAX_VERSIONS:
            raise ValueError("Keep between 1 and 1,000 versions.")
        with self._db() as db:
            latest = _lookup(db, uid, None)
            if expected is not None and (type(expected) is not int or latest.rev != expected):
                raise ValueError("Another checkpoint was added. Review the versions again.")
            self._verified(latest)
            args = uid, latest.rev - keep
            rows = db.execute(
                "SELECT rev, label, created, sha, checksum FROM versions WHERE uid=? AND rev<=?",
                args,
            )
            removed = [_version(uid, row).sha256 for row in rows]
            db.execute("DELETE FROM versions WHERE uid=? AND rev<=?", args)
        # Only reclaim after the deletion committed, and check every other item.
        with self._db() as db:
            for sha in set(removed):
                if not db.execute("SELECT 1 FROM versions WHERE sha=?", (sha,)).fetchone():
                    self._copy(sha).unlink(missing_ok=True)
        return len(removed)
