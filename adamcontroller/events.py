"""A7V session subscriptions and OCP.1 EV1 PropertyChanged notifications.

Only use an event as a hint to refresh. The serial-bound poll is authoritative.
"""

from struct import Struct

# ADAM Control subscribes to these seven PropertyChanged emitters on connection.
EMITTERS = {
    0x03010069: "voicing",
    0x0101000B: "input",
    0x0301006C: "filters",
    0x02010015: "mute",
    0x01010002: "level",
    0x03010063: "delay",
    0x0303006C: "sleep",
}
MANAGER = 4
_HEADER = Struct("!BHIBH")
_EVENT_SUBSCRIBER = Struct("!IHHQ")
_NOTIFICATION = Struct("!IQBHIHHHH")


def subscription(emitter: int, *, remove: bool = False) -> bytes:
    """OcaEvent 1.1 and the null subscriber method used by the A7V controller."""
    if emitter not in EMITTERS:
        raise ValueError("Unsupported event source")
    args = _EVENT_SUBSCRIBER.pack(emitter, 1, 1, 0)
    if remove:
        return args
    # Zero-length context, normal delivery, empty destination on this session.
    return args + b"\0\0\x01\0\0"


def notification_sources(data: bytes) -> set[int]:
    """Return known emitters in a complete EV1 datagram with our callback format."""
    if len(data) < _HEADER.size:
        return set()
    sync, version, size, kind, count = _HEADER.unpack_from(data)
    if (sync, version, size, kind) != (0x3B, 1, len(data) - 1, 2):
        return set()
    pos = _HEADER.size
    sources = set()
    for _ in range(count):
        # Size, subscriber, argument count, context length, event, property ID,
        # then at least one byte of property data and the change type.
        if len(data) - pos < _NOTIFICATION.size:
            return set()
        n, sub, argc, context, ono, level, event, p_level, prop = _NOTIFICATION.unpack_from(
            data, pos
        )
        if not _NOTIFICATION.size + 2 <= n <= len(data) - pos:
            return set()
        if (
            (sub, argc, context, level, event) == (0, 2, 0, 1, 1)
            and p_level
            and prop
            and ono in EMITTERS
        ):
            sources.add(ono)
        pos += n
    return sources if pos == len(data) else set()
