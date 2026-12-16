"""Observe an A Series backplate. No setters, subscriptions or test signals."""

from datetime import datetime, timezone
from math import isfinite
from time import monotonic, sleep

from .explorer import CONTROLS, control_value
from .models import active_model

# Fixed objects only. Keep the gain as a raw value, with no assumed relation
# between Ext trim and the physical level control in Pure or UNR.
_EQ = (0x03010065, 0x03010066, 0x03010067, 0x03010068)


def _sample(device):
    mode = device.voicing()
    values = {"Voicing": mode, "Raw gain": device.level(), "Input": device.input()}
    for ono in _EQ:
        label, level, _, _ = CONTROLS[ono]
        count, data = device._call(ono, level, 1)
        values[label] = control_value(ono, count, data)
    # Discard mixed samples collected across a voicing change.
    return values if mode == device.voicing() else None


def watch(device, seconds, on_change=None):
    """Poll one verified monitor. Emit only value changes, never identifiers."""
    if not isfinite(seconds) or not 1 <= seconds <= 300:
        raise ValueError("Choose 1 to 300 seconds.")
    identity = device.identity()
    if not active_model(identity[0]) or not identity[1].strip():
        raise ValueError("This test requires a verified A Series monitor with a serial number.")

    def verify():
        if device.identity() != identity:
            raise RuntimeError("The device changed during this test. Discard this run.")

    events = []
    start = monotonic()
    deadline = start + seconds
    check_at = start + 3
    utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    samples = skipped = 0
    while (tick := monotonic()) < deadline:
        if tick >= check_at:
            verify()
            check_at = tick + 3
        values = _sample(device)
        if values is None:
            skipped += 1
        else:
            samples += 1
            if not events or events[-1]["settings"] != values:
                event = {"elapsed_s": round(tick - start, 3), "settings": values}
                events.append(event)
                if on_change:
                    on_change(event)
        sleep(max(0, min(deadline, tick + 0.35) - monotonic()))
    verify()
    if not samples:
        raise RuntimeError("No stable readings received.")
    initial, final = events[0]["settings"], events[-1]["settings"]
    return {
        "started_utc": utc,
        "samples": samples,
        "transition_samples_discarded": skipped,
        "observed_voicings": sorted({x["settings"]["Voicing"] for x in events}),
        "raw_gain_values": sorted({x["settings"]["Raw gain"] for x in events}),
        "changes": events,
        "different_at_end": {k: [v, final[k]] for k, v in initial.items() if v != final[k]},
    }
