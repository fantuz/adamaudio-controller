"""Opt-in, single-survey checkpoints. Never save a recording or a monitor snapshot."""

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import survey, surveyio

FORMAT = "adamaudio-controller/survey-draft"


@dataclass(frozen=True)
class Snapshot:
    rows: list
    target: dict
    changed: bool


def _snapshot(rows, target, changed):
    if (
        not isinstance(target, dict)
        or set(target) != {"mode", "stage", "zone", "side"}
        or not all(isinstance(v, str) for v in target.values())
        or type(changed) is not bool
    ):
        raise ValueError("Invalid draft selection.")
    return Snapshot(survey.validate(rows), surveyio.target(**target), changed)


def _path(path):
    path = survey._path(path)
    if (
        not path.is_absolute()
        or path.suffix.lower() != ".adamdraft"
        or path.is_symlink()
        or str(path.resolve()).replace("\\", "/").startswith("//")
    ):
        raise ValueError("Choose a local .adamdraft file.")
    return path


def _read(path):
    if not path.is_file():
        raise ValueError("Missing draft.")
    with path.open("rb") as stream:
        data = stream.read(survey.MAX_BYTES + 1)
    if len(data) > survey.MAX_BYTES:
        raise ValueError("Oversized draft.")
    return data


def recover(path):
    """Read into detached values before asking to discard any current work."""
    try:
        obj = json.loads(_read(_path(path)).decode("utf8"), object_pairs_hook=survey._unique)
        if (
            not isinstance(obj, dict)
            or set(obj) != {"format", "schema", "rows", "target", "changed", "checksum"}
            or obj["format"] != FORMAT
            or type(obj["schema"]) is not int
            or obj["schema"] != 1
            or obj.pop("checksum") != survey._checksum(obj)
        ):
            raise ValueError
        return _snapshot(obj["rows"], obj["target"], obj["changed"])
    except (ValueError, TypeError, RecursionError, OSError, RuntimeError, OverflowError):
        raise ValueError("Cannot recover this draft. Check its format and checksum.") from None


class Draft:
    """Only update a file created by this session and still at our last revision."""

    def __init__(self, path):
        self.path = Path(path)
        self.revision = None

    def save(self, rows, target, changed):
        state = _snapshot(rows, target, changed)
        obj = dict(format=FORMAT, schema=1, rows=state.rows, target=state.target, changed=changed)
        obj["checksum"] = survey._checksum(obj)
        data = json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()
        if len(data) > survey.MAX_BYTES:
            raise ValueError("Draft exceeds 1 MiB.")
        try:
            path = _path(self.path)
            with tempfile.TemporaryDirectory(dir=path.parent, prefix=".draft-") as folder:
                staged = Path(folder) / "pending.adamdraft"
                with staged.open("xb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                if recover(staged) != state:
                    raise ValueError("Draft check failed.")
                if self.revision is None:
                    # Only Windows rename refuses an existing destination.
                    if os.name == "nt":
                        os.rename(staged, path)
                    else:
                        os.link(staged, path)
                else:
                    if hashlib.sha256(_read(path)).digest() != self.revision:
                        raise ValueError("Draft changed elsewhere. Choose a new draft.")
                    os.replace(staged, path)
                self.revision = hashlib.sha256(data).digest()
        except FileExistsError:
            raise ValueError("Choose a new draft name. Existing files are preserved.") from None
        except (OSError, RuntimeError):
            raise ValueError("Cannot save the draft. Check the local folder.") from None
