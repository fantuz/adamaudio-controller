"""Sub PRO research views. The block list selects getters, never the role or address."""

from dataclasses import dataclass
from math import isfinite
from struct import unpack

from .actuators import setting_method
from .models import SUB_PRO

FREQUENCY = "1.1.1.8"
CLASSICAL = "1.1.1.9"
_TYPES = {
    "1.1.1.2": "Mute",
    "1.1.1.3": "Polarity",
    "1.1.1.4": "Switch index",
    "1.1.1.5": "Gain",
    "1.1.1.7": "Delay",
}


def _limits(count, data, *, order=False):
    if count != 3:
        raise ValueError("Expected a value and both limits")
    value, low, high = unpack("!3H" if order else "!3f", data)
    if not all(isfinite(n) for n in (value, low, high)) or not 0 <= low <= value <= high:
        raise ValueError("Invalid filter value or limits")
    unit = "" if order else " Hz"
    return f"{value:.7g}{unit} (range {low:.7g} to {high:.7g})"


@dataclass(frozen=True)
class Property:
    name: str
    method: tuple[int, int]
    choices: tuple[str, ...] = ()

    def decode(self, count, data):
        if not self.choices:
            return _limits(count, data, order=self.name == "Order")
        if (
            count != 1
            or len(data) != 1
            or data[0] >= len(self.choices)
            or not self.choices[data[0]]
        ):
            raise ValueError(f"Unknown {self.name.lower()} state")
        return self.choices[data[0]]


# OcaFrequencyActuator and OcaFilterClassical, including OcaWorker.GetEnabled.
# Every method below takes zero arguments. See docs/SUBWOOFERS.md for references.
_FREQ = Property("Frequency", (4, 1))
_GETTERS = {
    FREQUENCY: (_FREQ,),
    CLASSICAL: (
        _FREQ,
        Property(
            "Passband",
            (4, 3),
            ("", "High-pass", "Low-pass", "Band-pass", "Band-reject", "All-pass"),
        ),
        Property("Shape", (4, 5), ("", "Butterworth", "Bessel", "Chebyshev", "Linkwitz-Riley")),
        Property("Order", (4, 7)),
        Property("Filter worker", (2, 1), ("Disabled", "Enabled")),
    ),
}


def properties(class_id, version):
    """Leave unrecognized revisions and vendor subclasses in the inventory only."""
    return _GETTERS.get(class_id, ()) if version == 3 else ()


def capabilities(snapshot):
    """Summarize exact, non-reserved actuators without serials, roles or reply bytes."""
    profile = snapshot.profile
    if not profile or profile.family != SUB_PRO:
        return None
    replies = {(r.ono, r.getter, r.method): r for r in snapshot.requests}
    rows = []
    filters = 0
    for node in snapshot.objects:
        if node.ono <= 100 or not node.class_id.startswith("1.1.1."):
            continue
        props = properties(node.class_id, node.version)
        if node.class_id == CLASSICAL:
            filters += 1
        if props:
            queries = [(p.name, p.name, p.method) for p in props]
        else:
            method = setting_method(node.class_id)
            name = _TYPES.get(node.class_id, "Basic setting" if method else "Metadata only")
            queries = [(name, "Actuator setting", method)]
        for name, getter, method in queries:
            code = f"{method[0]}.{method[1]}" if method else None
            reply = replies.get((node.ono, getter, code))
            result = reply.result if reply else "Not read" if method else "No decoder"
            rows.append(
                dict(
                    ono=node.ono,
                    class_id=node.class_id,
                    version=node.version,
                    property=name,
                    method=code,
                    result=result,
                    value=reply.detail if reply and result == "OK" else None,
                )
            )
    return dict(
        read_only=True,
        enumeration=snapshot.enumeration,
        classical_filters=filters,
        decoded=sum(r["result"] == "OK" for r in rows),
        rows=rows,
    )
