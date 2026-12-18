"""Portable Studio files. No services, controllers, running clocks or playback state."""

import json
import stat
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from uuid import uuid4

from . import calibrationlog
from .presets import _checksum, _save_json, _unique
from .scenes import Member, Scene, validate
from .studio import MAX_ROOMS, Studio, _array, _fields, _Levels
from .timeline import MAX_CUES, Cue, validate_cues

FORMAT = "adamaudio-controller/studio-project"
MAX_SCENES = 64
MAX_BYTES = 2 * 1024 * 1024


def _location(path):
    """Reject shares and links before reading or replacing a destination."""
    try:
        path = Path(path)
        if str(path).replace("\\", "/").startswith("//"):
            raise ValueError
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return path, False
    except (OSError, ValueError, TypeError):
        raise ValueError("Choose a local Studio project file.") from None
    if not stat.S_ISREG(mode):
        raise ValueError("Choose a regular local file, without links.")
    return path, True


def _read_scene(item):
    _fields(item, "id name target_id members")
    members = []
    for row in _array(item["members"], 2 * MAX_ROOMS):
        _fields(row, "pair_id model levels")
        members.append(Member(row["pair_id"], row["model"], _Levels(**row["levels"])))
    return Scene(item["id"], item["name"], item["target_id"], tuple(members))


@dataclass
class Project:
    studio: Studio
    scenes: tuple[Scene, ...] = ()
    cues: tuple[Cue, ...] = ()
    calibrations: tuple[calibrationlog.Calibration, ...] = ()

    def __post_init__(self):
        self._check(self.scenes, self.cues)

    @classmethod
    def from_studio(cls, studio):
        """Copy even the undo histories, leaving the active Studio independent."""
        if type(studio) is not Studio:
            raise ValueError("Choose a Demo Studio.")
        return cls(Studio._decode(studio.document()))

    def _check(self, scenes, cues):
        if type(self.studio) is not Studio:
            raise ValueError("Choose a Demo Studio.")
        if type(scenes) is not tuple or len(scenes) > MAX_SCENES:
            raise ValueError(f"Keep at most {MAX_SCENES} scenes per Studio project.")
        ids = {item.id for item in (*self.studio.rooms, *self.studio.groups)}
        ids.update(pair.id for room in self.studio.rooms for pair in room.pairs)
        names = set()
        for scene in scenes:
            validate(self.studio, scene)
            if scene.id in ids or scene.name.casefold() in names:
                raise ValueError("Each scene needs a distinct ID and name.")
            names.add(scene.name.casefold())
            ids.add(scene.id)
        validate_cues(scenes, cues)
        calibrationlog.validate(self.studio, self.calibrations)

    def scene(self, scene_id):
        for scene in self.scenes:
            if scene.id == scene_id:
                return scene
        raise ValueError("Choose an existing scene.")

    def add(self, scene):
        proposed = (*self.scenes, scene)
        self._check(proposed, self.cues)
        self.scenes = proposed

    def remove(self, scene_id):
        self.scene(scene_id)
        if any(cue.scene_id == scene_id for cue in self.cues):
            raise ValueError("Remove cues using this scene before deleting it.")
        proposed = tuple(scene for scene in self.scenes if scene.id != scene_id)
        self._check(proposed, self.cues)
        self.scenes = proposed

    def set_cues(self, cues):
        self._check(self.scenes, cues)
        self.cues = cues

    def record_calibration(self, pair_id, report, plan=None, *, apply=False):
        """Attach only reviewed scenes to this project. A history-only entry never writes levels."""
        from .matchplan import apply_plan, validate_plan

        pair = self.studio.pair(pair_id)
        entry = calibrationlog.summarize(pair, report, apply)
        new_scenes = self.scenes
        if plan is not None:
            validate_plan(self.studio, plan)
            if (
                plan.before.target_id != pair_id
                or plan.balance_key != entry.balance_key
                or entry.blocked
                or (plan.left_db, plan.right_db) != (entry.left_db, entry.right_db)
            ):
                raise ValueError("This review belongs to a different pair or measurement.")
            names = {s.name.casefold() for s in self.scenes}
            suffix = ""
            index = 1
            while any((name + suffix).casefold() in names for name in ("Original", "Matched")):
                index += 1
                suffix = f" {index}"
            new_scenes += tuple(
                replace(scene, id=uuid4().hex, name=name + suffix)
                for scene, name in ((plan.before, "Original"), (plan.matched, "Matched"))
            )
        elif apply:
            raise ValueError("Review a correction before applying it.")
        # Validate capacity, identity and the complete scene pair before applying anything.
        candidate = Project(self.studio, new_scenes, self.cues, (*self.calibrations, entry))
        if any(
            getattr(entry, key) != report.get(key)
            for key in ("worst_db", "predicted_worst_db", "after_worst_db")
        ):
            raise ValueError("The measurement summary changed. Repeat the review.")
        candidate.document()
        if apply:
            # The new undo checkpoint can grow a project near the file limit.
            previous = pair.current, pair.checkpoints.copy()
            try:
                apply_plan(self.studio, plan)
                candidate.document()
            except Exception:
                pair.current, pair.checkpoints[:] = previous
                raise
        self.scenes, self.calibrations = candidate.scenes, candidate.calibrations
        return entry

    def document(self):
        """Return the validated project payload, without a checksum."""
        self._check(self.scenes, self.cues)
        doc = {
            "format": FORMAT,
            "schema": 1,
            "studio": self.studio.document(),
            "scenes": [asdict(s) for s in self.scenes],
            "cues": [asdict(c) for c in self.cues],
        }
        if self.calibrations:
            doc.update(schema=2, calibrations=[asdict(c) for c in self.calibrations])
            # Match the exact pretty-printed, checksummed payload _save_json writes.
            if len(json.dumps(dict(doc, sha256=_checksum(doc)), indent=2)) + 1 > MAX_BYTES:
                raise ValueError("Studio projects must be at most 2 MiB.")
        return doc

    def save(self, path):
        doc = self.document()
        path, exists = _location(path)
        if exists:
            try:
                self.load(path)
            except ValueError:
                raise ValueError(
                    "Choose a new filename. Only intact Studio projects can be replaced."
                ) from None
        try:
            _save_json(path, doc)
        except OSError:
            raise ValueError("Could not save the Studio project. Check the folder.") from None

    @classmethod
    def load(cls, path):
        path, _ = _location(path)
        try:
            with path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
        except OSError:
            raise ValueError("Could not read the Studio project.") from None
        if len(raw) > MAX_BYTES:
            raise ValueError("Studio projects must be at most 2 MiB.")
        try:
            doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
            with_log = type(doc) is dict and doc.get("schema") == 2
            _fields(
                doc,
                "format schema studio scenes cues sha256" + (" calibrations" if with_log else ""),
            )
            if (
                doc["format"] != FORMAT
                or type(doc["schema"]) is not int
                or doc["schema"] not in (1, 2)
                or doc.pop("sha256") != _checksum(doc)
            ):
                raise ValueError
            studio = Studio._decode(doc["studio"])
            scenes = tuple(_read_scene(s) for s in _array(doc["scenes"], MAX_SCENES))
            cues = tuple(Cue(**c) for c in _array(doc["cues"], MAX_CUES))
            log = calibrationlog.decode(doc["calibrations"]) if with_log else ()
            return cls(studio, scenes, cues, log)
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise ValueError(
                "Invalid or damaged Studio project. Open an intact schema 1 or 2 copy."
            ) from None
