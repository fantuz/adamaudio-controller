"""Synthetic OCA replies for previewing the explorer without network access."""

from struct import pack

from .backplate import SPECS
from .explorer import CONTROLS, ROOT
from .firmware import APPLICATION_METHOD, APPLICATION_OBJECT, APPLICATION_SELECTOR
from .protocol import StatusError


def _text(value):
    return pack("!H", len(value)) + value.encode()


def _class(identifier):
    parts = [int(s) for s in identifier.split(".")]
    return pack(f"!H{len(parts)}HH", len(parts), *parts, 1)


class SubSample:
    """Illustrative standard classes only. No assumptions about real subwoofer mappings."""

    def _call(self, ono, level, index):
        members = {
            501: ("1.1.1.5", "Example gain", pack("!fff", -6.5, -24, 6)),
            502: ("1.1.1.3", "Example polarity", b"\x01"),
            503: ("1.1.1.7", "Example delay", pack("!fff", 0.003, 0, 0.02)),
            504: ("1.1.1.2", "Example mute", b"\x02"),
        }
        if ono == 1 and level == 3:
            return 1, {
                1: pack("!H", 1),
                3: _text("DEMO-SUB"),
                4: _text("Demo subwoofer"),
                6: _text("Simulation") + _text("Sub8 PRO") + _text("Example"),
                20: _text("Sample"),
            }[index]
        if (ono, level, index) == (ROOT, 1, 1):
            return 1, _class("1.1.3")
        if (ono, level, index) == (ROOT, 3, 6):
            return 1, pack("!H", len(members)) + b"".join(
                pack("!I", key) + _class(cid) + pack("!I", ROOT)
                for key, (cid, _, _) in members.items()
            )
        if ono in members:
            _, role, value = members[ono]
            if (level, index) == (1, 5):
                return 1, _text(role)
            if (level, index) == (4, 1):
                return (1 if len(value) == 1 else 3), value
        raise StatusError(8)


class Sample:
    """Illustrative data only. The sample deliberately includes some unsupported queries."""

    def __init__(self, monitor):
        self.monitor = monitor

    def _call(self, ono, level, index, arg=b""):
        if ono == APPLICATION_OBJECT and (level, index) == APPLICATION_METHOD:
            if arg == APPLICATION_SELECTOR:
                return 4, pack("!IIII", 0x80000000, 1, 0x15A49780, 4)
            raise StatusError(6)
        if arg:
            raise StatusError(6)
        v = self.monitor
        members = {
            401: ("1.1.3", "Example signal path", ROOT),
            402: ("1.1.2.2.1", "Example input meter", 401),
            403: ("1.1.2.5", "Example temperature", 401),
            404: ("1.1.2.1.1", "Example activity flag", 401),
            405: ("1.1.99", "Vendor extension", 401),
            0x01010002: ("1.1.1.1.2", "Ext trim", 401),
            0x0101000B: ("1.1.1.4", "Input", 401),
            **{spec.ono: (spec.class_id, spec.role, 401) for spec in SPECS.values()},
        }
        if ono == 1 and level == 3:
            return 1, {
                1: pack("!H", 1),
                3: _text(v.serial),
                4: _text("Demo " + v.serial[-1]),
                6: _text("Simulation") + _text(v.model) + _text("Example"),
                20: _text("Sample"),
            }[index]
        if ono == ROOT and (level, index) == (1, 1):
            return 1, _class("1.1.3")
        if ono == ROOT and (level, index) == (3, 6):
            return 1, pack("!H", len(members)) + b"".join(
                pack("!I", key) + _class(cid) + pack("!I", parent)
                for key, (cid, _, parent) in members.items()
            )
        if ono in members and (level, index) == (1, 5):
            return 1, _text(members[ono][1])
        for key, spec in SPECS.items():
            if (ono, level, index) == (spec.ono, spec.level, 1):
                return 3, pack("!3" + spec.fmt, v.panel[key], spec.minimum, spec.maximum)
        if ono in CONTROLS and index == 1:
            readings = {
                "Ext trim": v.level(),
                "Mute": 5 if v.mute() else 1,
                "Input": int(v.input() == "XLR"),
                "Sleep": int(v.sleep()),
                "Voicing": ("Pure", "UNR", "Ext").index(v.voicing()),
            }
            name, _, fmt, _ = CONTROLS[ono]
            return 1, pack("!" + fmt, readings.get(name, 0))
        if ono in (402, 403, 404) and index == 1:
            if level == 3:
                return 1, pack("!B", 1)
            if level == 5:
                return 1, pack("!B", 6 if ono == 402 else 0)
            if level == 4:
                return 3, pack("!fff", *(-24, -96, 0) if ono == 402 else (32, 0, 100))
        raise StatusError(8)
