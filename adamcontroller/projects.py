"""Portable Studio files. No services, controllers, running clocks or playback state."""

import json
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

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

    def document(self):
        """Return the validated project payload, without a checksum."""
        self._check(self.scenes, self.cues)
        return {
            "format": FORMAT,
            "schema": 1,
            "studio": self.studio.document(),
            "scenes": [asdict(s) for s in self.scenes],
            "cues": [asdict(c) for c in self.cues],
        }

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
            _fields(doc, "format schema studio scenes cues sha256")
            if (
                doc["format"] != FORMAT
                or type(doc["schema"]) is not int
                or doc["schema"] != 1
                or doc.pop("sha256") != _checksum(doc)
            ):
                raise ValueError
            studio = Studio._decode(doc["studio"])
            scenes = tuple(_read_scene(s) for s in _array(doc["scenes"], MAX_SCENES))
            cues = tuple(Cue(**c) for c in _array(doc["cues"], MAX_CUES))
            return cls(studio, scenes, cues)
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise ValueError(
                "Invalid or damaged Studio project. Open an intact schema 1 copy."
            ) from None
