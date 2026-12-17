"""One-shot Demo scene cues. The caller supplies elapsed whole seconds."""

import re
from dataclasses import dataclass, replace

from .scenes import Scene, apply, preview
from .studio import Studio

MAX_CUES = 128
MAX_SECONDS = 86_400


@dataclass(frozen=True)
class Cue:
    seconds: int
    scene_id: str

    def __post_init__(self):
        if type(self.seconds) is not int or not 0 <= self.seconds <= MAX_SECONDS:
            raise ValueError("Choose a whole second from 0 to 86,400.")
        if type(self.scene_id) is not str or not re.fullmatch("[a-f0-9]{32}", self.scene_id):
            raise ValueError("Invalid scene ID in the timeline.")


def validate_cues(scenes: tuple[Scene, ...], cues: tuple[Cue, ...]) -> None:
    """Check a saved definition, including an empty draft, without arming a run."""
    if type(scenes) is not tuple or type(cues) is not tuple or len(cues) > MAX_CUES:
        raise ValueError(f"Use a list of up to {MAX_CUES} cues.")
    ids = set()
    for scene in scenes:
        if type(scene) is not Scene or type(scene.id) is not str or scene.id in ids:
            raise ValueError("Each scene must have a unique ID.")
        ids.add(scene.id)
    previous = -1
    for cue in cues:
        if type(cue) is not Cue or cue.scene_id not in ids:
            raise ValueError("Each cue must reference a scene in this project.")
        if cue.seconds <= previous:
            raise ValueError("Put cues in time order with only one cue per second.")
        previous = cue.seconds


class Timeline:
    """An explicitly started run bound to immutable cues and their Demo targets.

    No timers or device handles live here. Starting only takes a snapshot. A
    stopped run cannot resume, so late callbacks cannot replay an old cue.
    """

    def __init__(self, studio: Studio, scenes: tuple[Scene, ...], cues: tuple[Cue, ...]):
        validate_cues(scenes, cues)
        if not cues:
            raise ValueError("Add a cue before starting the timeline.")
        by_id = {scene.id: scene for scene in scenes}
        self._scenes = {cue.scene_id: by_id[cue.scene_id] for cue in cues}
        self._studio = studio
        self._cues = cues
        # Pairs can occur in more than one scene, including overlapping groups.
        self._expected = {
            member.pair_id: member
            for scene in self._scenes.values()
            for member in preview(studio, scene).members
        }
        self._elapsed = 0
        self._index = 0
        self._running = True

    @property
    def running(self):
        return self._running

    @property
    def index(self):
        """Number of cues already applied, including any with no changes."""
        return self._index

    def stop(self):
        self._running = False

    def _before(self, scene):
        return replace(scene, members=tuple(self._expected[m.pair_id] for m in scene.members))

    def _fire(self, scene):
        apply(self._studio, scene, self._before(scene))
        for member in scene.members:
            ceiling = self._expected[member.pair_id].levels.ceiling
            levels = replace(member.levels, ceiling=ceiling)
            self._expected[member.pair_id] = replace(member, levels=levels)
        if preview(self._studio, scene) != self._before(scene):
            raise ValueError("Timeline stopped. The Demo result did not match the scene.")

    def advance(self, elapsed: int) -> list[Cue]:
        """Fire each newly due cue once, in order, even after a delayed tick."""
        if not self.running:
            return []
        try:
            if type(elapsed) is not int or elapsed < self._elapsed:
                raise ValueError("Timeline stopped. Use nondecreasing whole seconds.")
            self._elapsed = elapsed
            if elapsed < self._cues[self.index].seconds:
                return []

            # Validate the whole run before the first write, including later targets.
            for scene in self._scenes.values():
                if preview(self._studio, scene) != self._before(scene):
                    raise ValueError("Timeline stopped. A scheduled pair changed since start.")
            first = self.index
            while self.index < len(self._cues):
                cue = self._cues[self.index]
                if cue.seconds > elapsed:
                    break
                self._fire(self._scenes[cue.scene_id])
                self._index += 1
            if self.index == len(self._cues):
                self.stop()
            return list(self._cues[first : self.index])
        except Exception:
            self.stop()
            raise
