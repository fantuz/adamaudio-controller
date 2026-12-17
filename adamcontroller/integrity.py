"""Offline damage checks for desktop bundles. Local hashes do not authenticate an installer."""

import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

from . import __version__

MANIFEST = "installation.json"
_MAX_INDEX = 2 * 1024 * 1024
_MAX_FILES = 4096
_MAX_TOTAL = 1024**3
_EXECUTABLES = {
    "windows": {"ADAM Controller.exe", "adamctl.exe"},
    "linux": {"ADAM Controller", "adamctl"},
}
_NOTICES = {"_internal/LICENSE", "_internal/licenses/Versions.txt"}
_RECOVERY = (
    "Close ADAM Controller. Verify the matching download against the release SHA256SUMS, "
    "then rerun Windows Setup in the same folder or extract a fresh portable copy. Check again."
)


def desktop_folder() -> Path | None:
    """Never infer an installation from a source checkout or a macOS app bundle."""
    if getattr(sys, "frozen", False) and sys.platform in ("win32", "linux"):
        return Path(sys.executable).parent
    return None


def _plain(path: Path, *, directory=False) -> os.stat_result:
    info = path.lstat()
    allowed = stat.S_ISDIR if directory else stat.S_ISREG
    if (
        not allowed(info.st_mode)
        or (not directory and info.st_nlink > 1)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("Expected a plain payload file or directory.")
    return info


def _open(path: Path, info: os.stat_result):
    stream = path.open("rb")
    if not os.path.samestat(info, os.fstat(stream.fileno())):
        stream.close()
        raise ValueError("File replaced while checking.")
    return stream


def _digest(path: Path, info: os.stat_result) -> str:
    digest = hashlib.sha256()
    with _open(path, info) as stream:
        remaining = info.st_size
        while remaining:
            block = stream.read(min(1024 * 1024, remaining))
            if not block:
                raise ValueError("File shortened while checking.")
            digest.update(block)
            remaining -= len(block)
        if stream.read(1):
            raise ValueError("File grew while checking.")
    return digest.hexdigest()


def _validate_path(name: str, system: str) -> None:
    if name in _EXECUTABLES[system]:
        return
    if not name.startswith("_internal/") or len(name) > 512 or name.count("/") > 24:
        raise ValueError("Unexpected payload path.")
    for part in name.split("/"):
        # Linux wheels can include directories such as python_rtmidi.
        # Windows normalizes trailing periods, even for a Linux inventory.
        if (
            part in ("", ".", "..")
            or part.endswith(" ")
            or (part.endswith(".") and (system == "windows" or os.name == "nt"))
            or len(part) > 255
            or not part.isprintable()
            or re.search(r'[\\:*?"<>|]', part)
            or re.fullmatch(
                r"con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³]",
                part.partition(".")[0].rstrip(),
                re.I,
            )
        ):
            raise ValueError("Unsafe payload path.")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate inventory keys.")
    return result


def _index_hash(files: dict) -> str:
    # Detect accidental truncation or edits to the list itself.
    encoded = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _validate(index: dict) -> None:
    if (
        not isinstance(index, dict)
        or set(index) != {"schema", "version", "platform", "files", "sha256"}
        or type(index["schema"]) is not int
        or index["schema"] != 1
        or index["version"] != __version__
        or index["platform"] not in _EXECUTABLES
    ):
        raise ValueError("Unsupported inventory.")
    system, files = index["platform"], index["files"]
    if (
        not isinstance(files, dict)
        or len(files) > _MAX_FILES
        or not (_EXECUTABLES[system] | _NOTICES) <= files.keys()
    ):
        raise ValueError("Incomplete inventory.")
    total = 0
    seen = set()
    for name, item in files.items():
        _validate_path(name, system)
        key = name.casefold() if system == "windows" or os.name == "nt" else name
        if (
            key in seen
            or not isinstance(item, dict)
            or set(item) != {"size", "sha256"}
            or type(item["size"]) is not int
            or item["size"] < 0
            or not isinstance(item["sha256"], str)
            or not re.fullmatch("[0-9a-f]{64}", item["sha256"])
        ):
            raise ValueError("Invalid file entry.")
        seen.add(key)
        total += item["size"]
    if total > _MAX_TOTAL or index["sha256"] != _index_hash(files):
        raise ValueError("Invalid inventory size or digest.")


def write_manifest(root: Path, system: str) -> None:
    """Build-time only. Linux tarballs also contain runtime links outside this inventory."""
    _plain(root, directory=True)
    files = {}
    total = 0
    for path in sorted(root.rglob("*")):
        if system == "linux" and path.is_symlink():
            continue
        if stat.S_ISDIR(path.lstat().st_mode):
            _plain(path, directory=True)
            continue
        name = path.relative_to(root).as_posix()
        _validate_path(name, system)
        info = _plain(path)
        total += info.st_size
        if len(files) >= _MAX_FILES or total > _MAX_TOTAL:
            raise ValueError("Desktop payload exceeds inventory limits.")
        files[name] = {"size": info.st_size, "sha256": _digest(path, info)}
    index = {
        "schema": 1,
        "version": __version__,
        "platform": system,
        "files": files,
        "sha256": _index_hash(files),
    }
    _validate(index)
    data = json.dumps(index, sort_keys=True).encode("ascii")
    if len(data) > _MAX_INDEX:
        raise ValueError("Inventory is too large.")
    with (root / MANIFEST).open("xb") as output:
        output.write(data)


def verify_installation(root: Path | None = None) -> dict:
    """Check a bounded list of regular files. Do not follow links or report host paths."""
    result = {
        "status": "unavailable",
        "version": __version__,
        "platform": None,
        "checked": 0,
        "missing": [],
        "changed": [],
        "unreadable": [],
        "advice": "Choose a matching Windows or Linux desktop folder with installation.json.",
    }
    if root is None:
        root = desktop_folder()
    if root is None:
        return result
    try:
        root = Path(root)
        if root.drive.startswith("\\\\"):
            raise ValueError("Network and device paths are unsupported.")
        _plain(root, directory=True)
        manifest = root / MANIFEST
        info = _plain(manifest)
        if info.st_size > _MAX_INDEX:
            raise ValueError("Inventory is too large.")
        with _open(manifest, info) as stream:
            data = stream.read(_MAX_INDEX + 1)
        if len(data) != info.st_size:
            raise ValueError("Inventory size changed.")
        index = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        _validate(index)
    except FileNotFoundError:
        result["advice"] += " " + _RECOVERY
        return result
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        result.update(status="invalid", advice="Invalid or incompatible inventory. " + _RECOVERY)
        return result

    result["platform"] = index["platform"]
    for name, expected in index["files"].items():
        result["checked"] += 1
        try:
            path = root
            *parents, leaf = name.split("/")
            for part in parents:
                path /= part
                _plain(path, directory=True)
            path /= leaf
            info = _plain(path)
            if info.st_size != expected["size"] or _digest(path, info) != expected["sha256"]:
                result["changed"].append(name)
        except FileNotFoundError:
            result["missing"].append(name)
        except (OSError, ValueError):
            result["unreadable"].append(name)
    if result["missing"] or result["changed"] or result["unreadable"]:
        result.update(status="damaged", advice=_RECOVERY)
    else:
        result.update(
            status="ok",
            advice="Listed files match. Extra files and Linux links are outside this check.",
        )
    return result
