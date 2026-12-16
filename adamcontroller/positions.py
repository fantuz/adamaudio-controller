"""Local speaker positions are bound to verified serials, never network addresses."""

import re
from dataclasses import dataclass
from hashlib import sha256

SIDES = ("Left", "Right")


def key(serial):
    if not isinstance(serial, str) or not serial.strip():
        raise ValueError("Missing speaker serial.")
    return sha256(serial.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Positions:
    left: str = ""
    right: str = ""

    def __post_init__(self):
        if self.left and self.left == self.right:
            raise ValueError("Choose different speakers for Left and Right.")
        if any(v and not re.fullmatch("[0-9a-f]{64}", v) for v in self.keys):
            raise ValueError("Invalid saved speaker position.")

    @property
    def keys(self):
        return self.left, self.right

    @classmethod
    def load(cls, settings):
        data = settings.value("layout/positions", "", str)
        if data and data.count("/") == 1:
            try:
                return cls(*data.split("/"))
            except ValueError:
                pass
        return cls()

    def save(self, settings):
        if self == Positions():
            settings.remove("layout/positions")
        else:
            settings.setValue("layout/positions", "/".join(self.keys))
        settings.sync()
        if settings.status() != settings.Status.NoError:
            raise OSError("Could not save positions to local preferences.")

    @classmethod
    def from_layout(cls, layout):
        if not layout:
            return cls()
        return cls(*(key(layout.devices[s].serial) if s in layout.devices else "" for s in SIDES))

    def assign(self, side, serial):
        digest = key(serial)
        values = [v if v != digest else "" for v in self.keys]
        values[SIDES.index(side)] = digest
        return Positions(*values)

    def side(self, serial):
        digest = key(serial)
        return SIDES[self.keys.index(digest)] if digest in self.keys else "Monitor"

    def order(self, serials):
        # Partial matches cannot identify a replacement in a stereo pair.
        if len(serials) == 2 and tuple(key(s) for s in serials) == self.keys[::-1]:
            return (1, 0)
        return tuple(range(len(serials)))

    def matches(self, serials):
        return (len(serials) == 1 and self.side(serials[0]) in SIDES) or (
            len(serials) == 2 and {key(s) for s in serials} == set(self.keys)
        )
