"""Generate reviewed Inno Setup inputs for the v3.9.1 Windows upgrade."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
from pathlib import Path, PurePosixPath

_MAX_JSON = 2 * 1024 * 1024
_MAX_FILES = 128
_MAX_CANDIDATE_FILES = 4096
_MAX_TOTAL = 1024**3
_FROM_VERSION = "3.9.1"
_FROM_COMMIT = "b021823e04c5931d33a347e4defe899075311f97"
_REQUIRED_CANDIDATE = {
    "ADAM Controller.exe",
    "adamctl.exe",
    "_internal/LICENSE",
    "_internal/licenses/Versions.txt",
}
_EXPECTED = {
    "x86_64": {
        "count": 27,
        "manifest": "7f12b53467ef73cec3942f19efe5ede768a1ae02a4246e73a0de9fbd58bc02cc",
        "records": "b67b7d07b7028f1d239e147c6db299c7435f71030b3c7c4da462e730a09d389b",
    },
    "arm64": {
        "count": 26,
        "manifest": "96fc882acf9696ee170f46d779c6b7edb899e2abe6bc6849f4301ae6c2eea3eb",
        "records": "34d16c5058f68a3fe5a5723aa25952a8da3429092ee4cb43456462c742b0adc5",
    },
}
_SHA256 = re.compile(r"[0-9a-f]{64}")
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_SAFE = re.compile(r"[A-Za-z0-9 ._+/-]+")
_RESERVED = re.compile(
    r"con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³]", re.IGNORECASE
)


class UpgradeInputError(ValueError):
    """A reviewed upgrade input is malformed or incompatible."""


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise UpgradeInputError("Duplicate JSON key.")
    return result


def _read(path: Path) -> dict:
    try:
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or path.is_symlink()
            or info.st_size > _MAX_JSON
        ):
            raise UpgradeInputError("Upgrade input is not a plain bounded file.")
        with path.open("rb") as stream:
            data = stream.read(_MAX_JSON + 1)
        if len(data) != info.st_size:
            raise UpgradeInputError("Upgrade input size changed while reading.")
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except UpgradeInputError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError, TypeError) as exc:
        raise UpgradeInputError("Upgrade input could not be read.") from exc
    if not isinstance(value, dict):
        raise UpgradeInputError("Upgrade input must be an object.")
    return value


def _safe_path(name: object, *, obsolete: bool) -> str:
    if (
        not isinstance(name, str)
        or len(name) > 512
        or not _SAFE.fullmatch(name)
        or "\\" in name
        or name.startswith("/")
    ):
        raise UpgradeInputError("Unsafe Windows payload path.")
    path = PurePosixPath(name)
    parts = path.parts
    if not parts or path.as_posix() != name or (obsolete and parts[0] != "_internal"):
        raise UpgradeInputError("Unexpected Windows payload path.")
    for part in parts:
        if (
            part in ("", ".", "..")
            or part.endswith((" ", "."))
            or _RESERVED.fullmatch(part.partition(".")[0])
        ):
            raise UpgradeInputError("Unsafe Windows payload component.")
    if obsolete and len(parts) < 2:
        raise UpgradeInputError("Obsolete path is outside the private runtime.")
    return name


def _file_record(value: object) -> tuple[int, str]:
    if not isinstance(value, dict) or set(value) != {"size", "sha256"}:
        raise UpgradeInputError("Invalid payload file record.")
    size, digest = value["size"], value["sha256"]
    if (
        type(size) is not int
        or size < 0
        or size > _MAX_TOTAL
        or not isinstance(digest, str)
        or not _SHA256.fullmatch(digest)
    ):
        raise UpgradeInputError("Invalid payload file metadata.")
    return size, digest


def _content_hash(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def load_upgrade(path: Path) -> dict:
    value = _read(path)
    if set(value) != {
        "schema",
        "architecture",
        "from_version",
        "from_commit",
        "installation_manifest_sha256",
        "files",
    }:
        raise UpgradeInputError("Unsupported upgrade manifest.")
    architecture = value["architecture"]
    expected = _EXPECTED.get(architecture)
    files = value["files"]
    if (
        type(value["schema"]) is not int
        or value["schema"] != 1
        or expected is None
        or value["from_version"] != _FROM_VERSION
        or value["from_commit"] != _FROM_COMMIT
        or value["installation_manifest_sha256"] != expected["manifest"]
        or not isinstance(files, list)
        or len(files) != expected["count"]
        or len(files) > _MAX_FILES
    ):
        raise UpgradeInputError("Upgrade manifest identity does not match the review.")
    seen = set()
    normalized = []
    total = 0
    for record in files:
        if not isinstance(record, dict) or set(record) != {"path", "size", "sha256"}:
            raise UpgradeInputError("Invalid obsolete-file record.")
        name = _safe_path(record["path"], obsolete=True)
        size, digest = _file_record({"size": record["size"], "sha256": record["sha256"]})
        key = name.casefold()
        if key in seen:
            raise UpgradeInputError("Duplicate or case-colliding obsolete path.")
        seen.add(key)
        total += size
        if total > _MAX_TOTAL:
            raise UpgradeInputError("Obsolete payload exceeds its size bound.")
        normalized.append({"path": name, "size": size, "sha256": digest})
    if [item["path"] for item in normalized] != sorted(
        (item["path"] for item in normalized), key=str.casefold
    ):
        raise UpgradeInputError("Obsolete paths are not in deterministic order.")
    if _content_hash(normalized) != expected["records"]:
        raise UpgradeInputError("Obsolete-file records do not match the review.")
    return {**value, "files": normalized}


def load_candidate(path: Path, expected_version: str | None = None) -> dict:
    value = _read(path)
    if set(value) != {"schema", "version", "platform", "files", "sha256"}:
        raise UpgradeInputError("Unsupported candidate inventory.")
    files = value["files"]
    if (
        type(value["schema"]) is not int
        or value["schema"] != 1
        or not isinstance(value["version"], str)
        or not _VERSION.fullmatch(value["version"])
        or (expected_version is not None and value["version"] != expected_version)
        or value["platform"] != "windows"
        or not isinstance(files, dict)
        or not 1 <= len(files) <= _MAX_CANDIDATE_FILES
        or not _REQUIRED_CANDIDATE <= files.keys()
        or not isinstance(value["sha256"], str)
        or not _SHA256.fullmatch(value["sha256"])
    ):
        raise UpgradeInputError("Invalid candidate inventory identity.")
    normalized = {}
    seen = set()
    total = 0
    for name, record in files.items():
        name = _safe_path(name, obsolete=False)
        key = name.casefold()
        if key in seen:
            raise UpgradeInputError("Candidate inventory has a case collision.")
        seen.add(key)
        size, digest = _file_record(record)
        total += size
        if total > _MAX_TOTAL:
            raise UpgradeInputError("Candidate inventory exceeds its size bound.")
        normalized[name] = {"size": size, "sha256": digest}
    if _content_hash(normalized) != value["sha256"]:
        raise UpgradeInputError("Candidate inventory digest does not match.")
    return {**value, "files": normalized}


def render(upgrade: dict, candidate: dict) -> tuple[str, str]:
    candidate_names = {name.casefold() for name in candidate["files"]}
    files = upgrade["files"]
    if any(item["path"].casefold() in candidate_names for item in files):
        raise UpgradeInputError("An obsolete path is still present in the candidate.")
    delete_lines = []
    parents = set()
    for item in files:
        windows = item["path"].replace("/", "\\")
        delete_lines.append(
            f'Type: files; Name: "{{app}}\\{windows}"; Check: CleanupV391'
        )
        parent = PurePosixPath(item["path"]).parent
        while parent.as_posix() != "_internal":
            parents.add(parent.as_posix())
            parent = parent.parent
    for parent in sorted(parents, key=lambda value: (-value.count("/"), value)):
        windows = parent.replace("/", "\\")
        delete_lines.append(
            f'Type: dirifempty; Name: "{{app}}\\{windows}"; Check: CleanupV391'
        )

    code_lines = [
        "function V391ExpectedManifestSHA256: String;",
        "begin",
        f"  Result := '{upgrade['installation_manifest_sha256']}';",
        "end;",
        "",
        "procedure PopulateV391ObsoleteFiles(Files: TStringList);",
        "begin",
    ]
    for item in files:
        windows = item["path"].replace("/", "\\")
        code_lines.append(
            f"  Files.Add('{windows}|{item['size']}|{item['sha256']}');"
        )
    code_lines.extend(("end;", ""))
    return "\n".join(delete_lines) + "\n", "\n".join(code_lines)


def _write_new(path: Path, content: str) -> None:
    try:
        parent = path.parent
        info = parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or parent.is_symlink() or path.exists():
            raise UpgradeInputError("Generated include target is not fresh.")
        data = content.encode("utf-8")
        with path.open("xb") as stream:
            if stream.write(data) != len(data):
                raise OSError("short write")
    except UpgradeInputError:
        raise
    except OSError as exc:
        raise UpgradeInputError("Generated include could not be written.") from exc


def generate(
    manifest: Path,
    candidate: Path,
    expected_version: str,
    delete_include: Path,
    code_include: Path,
) -> None:
    upgrade = load_upgrade(manifest)
    if not _VERSION.fullmatch(expected_version):
        raise UpgradeInputError("Expected candidate version is invalid.")
    current = load_candidate(candidate, expected_version)
    delete_text, code_text = render(upgrade, current)
    _write_new(delete_include, delete_text)
    try:
        _write_new(code_include, code_text)
    except BaseException:
        try:
            delete_include.unlink()
        except OSError:
            pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("expected_version")
    parser.add_argument("delete_include", type=Path)
    parser.add_argument("code_include", type=Path)
    args = parser.parse_args(argv)
    try:
        generate(
            args.manifest,
            args.candidate,
            args.expected_version,
            args.delete_include,
            args.code_include,
        )
    except UpgradeInputError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
