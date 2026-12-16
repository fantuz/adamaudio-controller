"""A Series backplate controls with verified scalar metadata and integer settings."""

from dataclasses import dataclass
from struct import Struct, pack

from .models import active_model
from .oca import decode_class, decode_model, decode_string
from .protocol import ProtocolError, Speaker


@dataclass(frozen=True)
class Spec:
    label: str
    ono: int
    role: str
    fmt: str
    minimum: int
    maximum: int
    scale: float = 1
    unit: str = ""

    @property
    def class_id(self) -> str:
        return {"b": "1.1.1.1.2", "B": "1.1.1.1.6", "H": "1.1.1.4"}[self.fmt]

    @property
    def level(self) -> int:
        # OcaSwitch uses Get/SetPosition (4.1/4.2), numeric actuators use 5.1/5.2.
        return 4 if self.fmt == "H" else 5

    def display(self, raw: int) -> str:
        if self.unit == "dB":
            return f"{raw * self.scale:+g} dB" if raw else "0 dB"
        if self.unit == "ms":
            return f"{raw * self.scale:.1f} ms"
        if self.maximum == 1 and self.minimum == 0:
            return ("Off", "On")[raw]
        return str(raw)


# Object numbers, class IDs, roles and raw limits from an A7V HW v1.5.
# EQ and delay increments: https://www.adam-audio.com/en/a-series/a7v/
SPECS = {
    "bass": Spec("Bass", 0x03010065, "EQ Bass", "b", -2, 1, 2, "dB"),
    "desk": Spec("Desk", 0x03010066, "EQ Desk", "b", -2, 0, 2, "dB"),
    "presence": Spec("Presence", 0x03010067, "EQ Presence", "b", -1, 1, 1, "dB"),
    "treble": Spec("Treble", 0x03010068, "EQ Treble", "b", -1, 1, 1.5, "dB"),
    "delay": Spec("Delay", 0x03010063, "Delay", "B", 0, 100, 0.1, "ms"),
    "brightness": Spec("Front brightness", 0x03030079, "Front LED Brightness", "H", 0, 255),
    "rear_leds": Spec("Rear LEDs", 0x0303007A, "Enable Rear Panel LEDs", "H", 0, 1),
    "alternate": Spec("Alternate colours", 0x0303007B, "Front LED alternative colours", "H", 0, 1),
}
EQ_KEYS = frozenset(("bass", "desk", "presence", "treble"))


def demo_defaults() -> dict[str, int]:
    return {**dict.fromkeys(SPECS, 0), "brightness": 128, "rear_leds": 1}


def validate_values(values: dict, *, partial: bool = False) -> None:
    """Reject missing, unknown, non-integer and out-of-profile values before I/O."""
    if not isinstance(values, dict) or values.keys() - SPECS.keys():
        raise ValueError("Unknown A Series setting or invalid settings object.")
    if not partial and values.keys() != SPECS.keys():
        raise ValueError("Incomplete A Series settings.")
    for key, value in values.items():
        spec = SPECS[key]
        if type(value) is not int or not spec.minimum <= value <= spec.maximum:
            raise ValueError(
                f"{spec.label} requires an integer from {spec.minimum} to {spec.maximum}."
            )


def validate_mode(voicing: str, changes: dict) -> None:
    """Validate only the settings that would actually change, never switch modes."""
    validate_values(changes, partial=True)
    if voicing not in ("Pure", "UNR", "Ext"):
        raise ValueError("Unknown A Series voicing.")
    if voicing == "Ext" and EQ_KEYS.intersection(changes):
        raise ValueError("Backplate EQ changes require Pure or UNR.")
    if voicing != "Ext" and "delay" in changes:
        raise ValueError("Delay changes require Ext.")


def _verify(speaker: Speaker, expected=None) -> tuple[str, str]:
    model, serial = speaker.identity()
    if not active_model(model) or not isinstance(serial, str) or not serial.strip():
        raise ProtocolError("A verified A Series model and serial number are required.")
    if expected is not None and (model, serial) != expected:
        raise ProtocolError("Monitor identity changed. Reconnect and check the model and serial.")
    return model, serial


def _hardware_model(speaker: Speaker, expected_model: str) -> None:
    # Independently confirm the descriptor before accepting a panel write.
    count, data = speaker._call(1, 3, 6)
    try:
        maker, model, _ = decode_model(data)
    except ValueError as exc:
        raise ProtocolError("Invalid A Series model description.") from exc
    if count != 1 or maker.strip().casefold() != "adam audio" or model.strip() != expected_model:
        raise ProtocolError("The hardware model does not match the selected ADAM Audio monitor.")


def _metadata(speaker: Speaker, spec: Spec) -> None:
    try:
        n, data = speaker._call(spec.ono, 1, 1)
        if n != 1 or decode_class(data) != (spec.class_id, 1):
            raise ProtocolError(f"{spec.label} reported an unexpected class or version.")
        n, data = speaker._call(spec.ono, 1, 5)
        if n != 1 or decode_string(data).strip() != spec.role:
            raise ProtocolError(f"{spec.label} reported an unexpected role.")
    except ValueError as exc:
        raise ProtocolError(f"Invalid metadata for {spec.label}.") from exc


def _get(speaker: Speaker, spec: Spec) -> int:
    n, data = speaker._call(spec.ono, spec.level, 1)
    codec = Struct("!3" + spec.fmt)
    if n != 3 or len(data) != codec.size:
        raise ProtocolError(f"{spec.label} must include a value, minimum and maximum.")
    value, low, high = codec.unpack(data)
    if (low, high) != (spec.minimum, spec.maximum) or not low <= value <= high:
        raise ProtocolError(f"Unexpected {spec.label} value or range.")
    return value


def read(speaker: Speaker, *, validate: bool = True) -> dict[str, int]:
    """Use validate=False only for polling a previously verified, serial-bound monitor."""
    if validate:
        identity = _verify(speaker)
        for spec in SPECS.values():
            _metadata(speaker, spec)
    values = {key: _get(speaker, spec) for key, spec in SPECS.items()}
    if validate:
        _verify(speaker, identity)
    return values


def apply(
    speaker: Speaker,
    serial: str,
    before: dict[str, int],
    changes: dict[str, int],
    *,
    expected_mode: str | None = None,
    expected_model: str = "A7V",
) -> dict[str, int]:
    """Preflight all fields before the first write and stop on any uncertainty.

    Independent UDP writes cannot form a transaction. An automatic rollback could
    undo a physical adjustment made while this operation was in progress.
    """
    if not isinstance(serial, str) or not serial.strip():
        raise ValueError("A serial number is required.")
    validate_values(before)
    validate_values(changes, partial=True)
    expected = before.copy()
    pending = {k: changes[k] for k in SPECS if k in changes and changes[k] != expected[k]}
    identity = expected_model, serial
    _verify(speaker, identity)
    _hardware_model(speaker, expected_model)
    if read(speaker) != expected:
        raise ProtocolError("Monitor settings changed. Refresh before applying changes.")
    if not pending:
        return expected
    mode = speaker.voicing()
    if expected_mode is not None and mode != expected_mode:
        raise ProtocolError("Voicing changed after the preview. Read the monitor again.")
    validate_mode(mode, pending)
    attempted = []
    try:
        for key, value in pending.items():
            spec = SPECS[key]
            _verify(speaker, identity)
            if speaker.voicing() != mode or _get(speaker, spec) != expected[key]:
                raise ProtocolError("Voicing or setting changed during apply.")
            attempted.append(spec.label)
            ack = speaker._call(spec.ono, spec.level, 2, pack("!" + spec.fmt, value))
            if ack != (0, b""):
                raise ProtocolError(f"Unexpected acknowledgement for {spec.label}.")
            if _get(speaker, spec) != value:
                raise ProtocolError(f"{spec.label} readback mismatch.")
            expected[key] = value
        final = read(speaker, validate=False)
        _verify(speaker, identity)
        if speaker.voicing() != mode or final != expected:
            raise ProtocolError("Final monitor state differs from the requested settings.")
        return final
    except OSError as exc:
        if not attempted:
            raise
        raise ProtocolError(
            f"{exc} Possible partial update ({', '.join(attempted)}). Read the monitor again."
        ) from exc
