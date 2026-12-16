"""Hardware profiles selected from OcaModelDescription, never a user-edited name."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    model: str
    family: str

    @property
    def a7v(self):
        return self.model == "A7V"

    @property
    def support(self):
        if self.a7v:
            return "A7V controls"
        if self.family == A_SERIES:
            return "Active UDP controls (experimental)"
        return "Read-only AES70 preview"


A_SERIES = "A Series"
SUB_PRO = "Sub PRO"
PROFILES = (
    *(Profile(model, A_SERIES) for model in ("A4V", "A44H", "A7V", "A77H", "A8H")),
    Profile("Sub8 PRO", SUB_PRO),
    Profile("Sub10 PRO", SUB_PRO),
)
_BY_MODEL = {p.model.casefold(): p for p in PROFILES}
for _side in ("l", "r", "left", "right"):
    for _sep in ("", " ", "-"):
        _BY_MODEL[f"a8h{_sep}{_side}"] = _BY_MODEL["a8h"]
for _size in ("8", "10"):
    for _prefix in ("subpro", "sub pro ", "subpro "):
        _BY_MODEL[f"{_prefix}{_size}"] = _BY_MODEL[f"sub{_size} pro"]
    for _prefix in ("sub", "sub "):
        for _sep in ("", " ", "-"):
            _BY_MODEL[f"{_prefix}{_size}{_sep}pro"] = _BY_MODEL[f"sub{_size} pro"]


def profile_for(fields, *, simulated=False):
    maker = fields.get("Manufacturer", "").strip().casefold()
    if maker != "adam audio" and not (simulated and maker == "simulation"):
        return None
    model = " ".join(fields.get("Model", "").casefold().split())
    return _BY_MODEL.get(model)


def active_model(name):
    """Return a canonical control profile for a verified hardware model only."""
    if not isinstance(name, str):
        return None
    key = " ".join(name.casefold().split())
    if key == "adam audio a7v":
        key = "a7v"
    profile = _BY_MODEL.get(key)
    return profile.model if profile and profile.family == A_SERIES else None
