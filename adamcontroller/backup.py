"""Portable A Series profiles. Parsing never contacts a device."""

import hashlib
import json
import os
import tempfile
from pathlib import Path

from .backplate import validate_values
from .models import active_model

_FORMAT = "adamaudio-controller/backplate"
_MAX_BYTES = 16384


class Profile(dict):
    """Settings with their source model and voicing retained for review."""

    def __init__(self, settings, mode, model="A7V"):
        super().__init__(settings)
        self.mode = mode
        self.model = model


def _digest(payload):
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _model(name):
    model = active_model(name)
    if not model:
        raise ValueError("Panel backups require a supported A Series monitor.")
    return model


def _validated(settings, mode, model):
    if isinstance(settings, Profile) and settings.model != model:
        raise ValueError("A backup cannot be relabeled for a different model.")
    if mode not in (None, "Pure", "UNR", "Ext"):
        raise ValueError("Unexpected source voicing in backup.")
    validate_values(settings)
    return Profile(settings, mode, model)


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate field in backup.")
    return data


def save_backup(path, settings, *, mode=None, model="A7V"):
    """Atomically replace an explicitly selected file after validating every setting."""
    model = _model(model)
    payload = {
        "format": _FORMAT,
        "schema": 1,
        "model": model,
        "voicing": mode,
        "settings": _validated(settings, mode, model),
    }
    payload["sha256"] = _digest(payload)
    dest = Path(path)
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(temp, dest)
        finally:
            f.close()
            temp.unlink(missing_ok=True)


def load_backup(path, *, model="A7V"):
    """Reject unexpected shapes, invalid values, duplicate fields and damaged files."""
    model = _model(model)
    with Path(path).open("rb") as stream:
        raw = stream.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ValueError("This file exceeds the panel backup size limit.")
    try:
        doc = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid panel backup JSON.") from exc
    if (
        type(doc) is not dict
        or doc.keys() != {"format", "schema", "model", "voicing", "settings", "sha256"}
        or doc["format"] != _FORMAT
        or type(doc["schema"]) is not int
        or doc["schema"] != 1
    ):
        raise ValueError(
            f"Choose an {model} panel backup, schema 1. Explorer snapshots cannot be applied."
        )
    if doc["model"] != model:
        raise ValueError(f"This backup is for a different model. Choose an {model} backup.")
    profile = _validated(doc["settings"], doc["voicing"], model)
    digest = doc.pop("sha256")
    if digest != _digest(doc):
        raise ValueError("Backup checksum mismatch. Select an intact file.")
    return profile
