"""Strict offline interchange for an external 2x4 DSP.

This is a semantic planning format, not a shared device protocol.  ADAM LAN
AES70/OCP.1 and a t.racks DSP management link remain unrelated.  Schema 1 is
permanently non-applying and opens neither transport.
"""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy

from . import __version__
from .correction import Filter

FORMAT = "adamaudio-controller/external-dsp-plan"
SCHEMA = 1
MODE = "offline-preview"
TOPOLOGIES = ("transparent-front-end", "active-2x4")
_OWNERS = (
    "main_high_pass",
    "sub_low_pass_primary",
    "main_room_eq",
    "sub_room_eq",
    "relative_delay",
    "polarity",
    "trim",
    "protection",
)
_ROOT = {
    "format",
    "schema",
    "mode",
    "producer",
    "processor_profile",
    "topology",
    "equipment",
    "routes",
    "ownership",
    "input_stages",
    "outputs",
    "downstream_stages",
    "evidence",
    "mapping",
    "warning_codes",
    "source_digest",
    "sha256",
}
_WARNINGS = {
    "offline-only": "Preview only; no device can apply this schema.",
    "unrelated-management-protocols": (
        "ADAM LAN AES70/OCP.1 and DSP204 USB/Ethernet management are unrelated."
    ),
    "a7v-advanced-filters-unknown": (
        "A7V advanced PEQ and calibration state is unknown and may overlap this plan."
    ),
    "dsp204-capabilities-unverified": (
        "DSP204 mapping is not physically qualified for applying settings."
    ),
    "legacy-sub8-manual-stage": (
        "Legacy Sub8 low-pass, satellite high-pass, gain and phase remain manual stages."
    ),
    "active-sub8-secondary-low-pass": (
        "Active 2x4 retains the Sub8 non-bypassable low-pass as a secondary analogue stage."
    ),
    "duplicate-sub-summing-risk": (
        "Sub L and R must remain separate; duplicating a stereo sum can change level."
    ),
    "no-measurement": "Microphone and playback validation were not run.",
}
_INVALID = "Choose an intact external-DSP interchange file exported by ADAM Controller."
_VERSION_TOKEN = re.compile(r"[0-9A-Za-z]+(?:[.+-][0-9A-Za-z]+)*\Z")


def _require(condition):
    if not condition:
        raise ValueError(_INVALID)


def _number(value, low, high):
    _require(type(value) in (int, float) and low <= value <= high)


def _digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _source(topology, crossover_hz, main_filters, sub_filters):
    """Return the schema-1 source whose digest is shared with the adapter."""
    return {
        "equipment": ["adam-a7v", "adam-a7v", "adam-sub8-legacy-analog"],
        "topology": topology,
        "crossover_hz": float(crossover_hz),
        "main_filters": list(main_filters),
        "sub_filters": list(sub_filters),
    }


def _peq(filters):
    rows = []
    for band in filters:
        if not isinstance(band, Filter):
            raise ValueError("Use ADAM Controller peaking-filter previews.")
        _number(band.frequency, 20, 20000)
        _number(band.gain, -6, -0.5)
        _number(band.q, 0.7, 4)
        rows.append(
            {
                "kind": "peaking",
                "frequency_hz": float(band.frequency),
                "gain_db": float(band.gain),
                "q": float(band.q),
            }
        )
    if len(rows) > 6:
        raise ValueError("Use no more than six cut-only filters per linked output pair.")
    return rows


def _bypass():
    return "bypass"


def _crossover(hz):
    _number(hz, 50, 150)
    return {"family": "linkwitz-riley", "order": 4, "frequency_hz": float(hz)}


def _output(port, source, role, *, enabled=True, high="bypass", low="bypass", peq=()):
    return {
        "port": port,
        "source": source,
        "role": role,
        "enabled": enabled,
        "high_pass": high,
        "low_pass": low,
        "peq": list(peq),
        "gain_db": 0.0,
        "mute": not enabled,
        "compressor": "bypass",
        "limiter": "bypass",
        "polarity": "normal",
        "delay_ms": 0.0,
    }


def _expected_mapping(topology):
    common = [
        {"field": "input-processing", "status": "exact", "reason": "identity-required"},
        {"field": "output-routing", "status": "exact", "reason": "fixed-template"},
    ]
    if topology == "transparent-front-end":
        return common + [
            {"field": "crossover", "status": "omitted", "reason": "manual-sub8"},
            {"field": "room-eq", "status": "omitted", "reason": "manual-a7v"},
            {
                "field": "delay-trim",
                "status": "conflict",
                "reason": "downstream-state-unknown",
            },
        ]
    return common + [
        {
            "field": "crossover",
            "status": "conflict",
            "reason": "secondary-sub8-low-pass",
        },
        {"field": "room-eq", "status": "conflict", "reason": "downstream-state-unknown"},
        {
            "field": "delay-trim",
            "status": "conflict",
            "reason": "downstream-state-unknown",
        },
    ]


def _expected_warnings(topology):
    values = [
        "offline-only",
        "unrelated-management-protocols",
        "a7v-advanced-filters-unknown",
        "dsp204-capabilities-unverified",
        "legacy-sub8-manual-stage",
    ]
    if topology == "active-2x4":
        values.extend(("active-sub8-secondary-low-pass", "duplicate-sub-summing-risk"))
    values.append("no-measurement")
    return values


def _unknown_downstream():
    return [
        {
            "equipment": "adam-sub8-legacy-analog",
            "path": "sub",
            "stage": "gain",
            "state": "unknown",
            "value": None,
            "unit": "dB",
            "bypass_available": False,
        },
        {
            "equipment": "adam-sub8-legacy-analog",
            "path": "sub",
            "stage": "phase",
            "state": "unknown",
            "value": None,
            "unit": "degrees",
            "bypass_available": False,
        },
        {
            "equipment": "adam-a7v-pair",
            "path": "mains",
            "stage": "advanced-eq",
            "state": "unknown",
            "value": None,
            "unit": "none",
            "bypass_available": False,
        },
        {
            "equipment": "adam-a7v-pair",
            "path": "mains",
            "stage": "delay",
            "state": "unknown",
            "value": None,
            "unit": "ms",
            "bypass_available": False,
        },
    ]


def build_plan(
    topology="transparent-front-end", *, crossover_hz=100.0, main_filters=(), sub_filters=()
):
    """Build an anonymous, deterministic A7V + legacy Sub8 rehearsal plan.

    The active template records the unavoidable Sub8 analogue low-pass and is
    still non-applying.  The transparent template requires identity DSP
    processing because the processor sits before the Sub8 split.
    """
    if topology not in TOPOLOGIES:
        raise ValueError("Choose transparent-front-end or active-2x4.")
    _number(crossover_hz, 50, 150)
    main_peq, sub_peq = _peq(tuple(main_filters)), _peq(tuple(sub_filters))
    transparent = topology == "transparent-front-end"
    if main_peq or sub_peq:
        raise ValueError(
            "Schema 1 keeps external DSP EQ at identity until downstream state is verified."
        )
    if transparent:
        routes = [
            {"input": "left", "output": 1, "role": "shared-left"},
            {"input": "right", "output": 2, "role": "shared-right"},
        ]
        ownership = {
            "main_high_pass": "sub8-manual",
            "sub_low_pass_primary": "sub8-manual",
            "main_room_eq": "a7v",
            "sub_room_eq": "none",
            "relative_delay": "unknown",
            "polarity": "sub8-manual",
            "trim": "unknown",
            "protection": "none",
        }
        outputs = [
            _output(1, "left", "shared-left"),
            _output(2, "right", "shared-right"),
            _output(3, "none", "disabled", enabled=False),
            _output(4, "none", "disabled", enabled=False),
        ]
        downstream = [
            {
                "equipment": "adam-sub8-legacy-analog",
                "path": "sub",
                "stage": "low-pass",
                "state": "manual",
                "value": float(crossover_hz),
                "unit": "Hz",
                "bypass_available": False,
            },
            {
                "equipment": "adam-sub8-legacy-analog",
                "path": "satellite",
                "stage": "high-pass",
                "state": "85-hz",
                "value": 85.0,
                "unit": "Hz",
                "bypass_available": True,
            },
            {
                "equipment": "adam-sub8-legacy-analog",
                "path": "sub",
                "stage": "gain",
                "state": "unknown",
                "value": None,
                "unit": "dB",
                "bypass_available": False,
            },
            {
                "equipment": "adam-sub8-legacy-analog",
                "path": "sub",
                "stage": "phase",
                "state": "unknown",
                "value": None,
                "unit": "degrees",
                "bypass_available": False,
            },
            {
                "equipment": "adam-a7v-pair",
                "path": "mains",
                "stage": "advanced-eq",
                "state": "unknown",
                "value": None,
                "unit": "none",
                "bypass_available": False,
            },
            {
                "equipment": "adam-a7v-pair",
                "path": "mains",
                "stage": "delay",
                "state": "unknown",
                "value": None,
                "unit": "ms",
                "bypass_available": False,
            },
        ]
        mapping = _expected_mapping(topology)
        warning_codes = _expected_warnings(topology)
    else:
        cross = _crossover(crossover_hz)
        routes = [
            {"input": "left", "output": 1, "role": "main-left"},
            {"input": "right", "output": 2, "role": "main-right"},
            {"input": "left", "output": 3, "role": "sub-left"},
            {"input": "right", "output": 4, "role": "sub-right"},
        ]
        ownership = {
            "main_high_pass": "dsp204-output",
            "sub_low_pass_primary": "dsp204-output",
            "main_room_eq": "unknown",
            "sub_room_eq": "none",
            "relative_delay": "unknown",
            "polarity": "sub8-manual",
            "trim": "unknown",
            "protection": "none",
        }
        outputs = [
            _output(1, "left", "main-left", high=cross),
            _output(2, "right", "main-right", high=cross),
            _output(3, "left", "sub-left", low=cross),
            _output(4, "right", "sub-right", low=cross),
        ]
        downstream = [
            {
                "equipment": "adam-sub8-legacy-analog",
                "path": "sub",
                "stage": "low-pass",
                "state": "manual",
                "value": 150.0,
                "unit": "Hz",
                "bypass_available": False,
            },
            {
                "equipment": "adam-sub8-legacy-analog",
                "path": "satellite",
                "stage": "high-pass",
                "state": "unused",
                "value": None,
                "unit": "Hz",
                "bypass_available": True,
            },
            {
                "equipment": "adam-sub8-legacy-analog",
                "path": "sub",
                "stage": "gain",
                "state": "unknown",
                "value": None,
                "unit": "dB",
                "bypass_available": False,
            },
            {
                "equipment": "adam-sub8-legacy-analog",
                "path": "sub",
                "stage": "phase",
                "state": "unknown",
                "value": None,
                "unit": "degrees",
                "bypass_available": False,
            },
            {
                "equipment": "adam-a7v-pair",
                "path": "mains",
                "stage": "advanced-eq",
                "state": "unknown",
                "value": None,
                "unit": "none",
                "bypass_available": False,
            },
            {
                "equipment": "adam-a7v-pair",
                "path": "mains",
                "stage": "delay",
                "state": "unknown",
                "value": None,
                "unit": "ms",
                "bypass_available": False,
            },
        ]
        mapping = _expected_mapping(topology)
        warning_codes = _expected_warnings(topology)
    source = _source(topology, crossover_hz, main_peq, sub_peq)
    body = {
        "format": FORMAT,
        "schema": SCHEMA,
        "mode": MODE,
        "producer": {"application": "ADAM Controller", "version": __version__},
        "processor_profile": "the-t-racks-dsp204-manual-v1",
        "topology": topology,
        "equipment": {"mains": "adam-a7v", "sub": "adam-sub8-legacy-analog"},
        "routes": routes,
        "ownership": ownership,
        "input_stages": {
            "gain_db": 0.0,
            "gate": "bypass",
            "mute": False,
            "high_pass": "bypass",
            "low_pass": "bypass",
            "graphic_eq": "bypass",
            "parametric_eq": [],
            "polarity": "normal",
            "delay_ms": 0.0,
        },
        "outputs": outputs,
        "downstream_stages": downstream,
        "evidence": {
            "kind": "simulation",
            "a7v_advanced_filters": "unknown",
            "dsp204_snapshot": "not-used",
            "hardware": "not-run",
        },
        "mapping": mapping,
        "warning_codes": list(warning_codes),
        "source_digest": _digest(source),
    }
    return validate({**body, "sha256": _digest(body)})


def _filter(value):
    _require(
        type(value) is dict
        and value.keys() == {"family", "order", "frequency_hz"}
        and value["family"] == "linkwitz-riley"
        and type(value["order"]) is int
        and value["order"] == 4
    )
    _number(value["frequency_hz"], 50, 150)


def _peq_row(value):
    _require(type(value) is dict and value.keys() == {"kind", "frequency_hz", "gain_db", "q"})
    _require(value["kind"] == "peaking")
    _number(value["frequency_hz"], 20, 20000)
    _number(value["gain_db"], -6, -0.5)
    _number(value["q"], 0.7, 4)


def _identity_input(value):
    expected = {
        "gain_db": 0.0,
        "gate": "bypass",
        "mute": False,
        "high_pass": "bypass",
        "low_pass": "bypass",
        "graphic_eq": "bypass",
        "parametric_eq": [],
        "polarity": "normal",
        "delay_ms": 0.0,
    }
    _require(type(value) is dict and value.keys() == expected.keys())
    _require(all(type(value[key]) is type(item) and value[key] == item for key, item in expected.items()))


def _check_output(row, port):
    _require(
        type(row) is dict
        and row.keys()
        == {
            "port",
            "source",
            "role",
            "enabled",
            "high_pass",
            "low_pass",
            "peq",
            "gain_db",
            "mute",
            "compressor",
            "limiter",
            "polarity",
            "delay_ms",
        }
    )
    _require(type(row["port"]) is int and row["port"] == port)
    _require(type(row["source"]) is str and row["source"] in ("left", "right", "none"))
    _require(type(row["role"]) is str and type(row["enabled"]) is bool)
    _require(type(row["mute"]) is bool and row["mute"] is (not row["enabled"]))
    _require(row["compressor"] == row["limiter"] == "bypass")
    _require(row["polarity"] == "normal")
    _number(row["gain_db"], -60, 12)
    _number(row["delay_ms"], 0, 680)
    for name in ("high_pass", "low_pass"):
        if row[name] != "bypass":
            _filter(row[name])
    _require(type(row["peq"]) is list and len(row["peq"]) <= 6)
    for band in row["peq"]:
        _peq_row(band)


def _same_processing(a, b):
    return all(
        a[key] == b[key]
        for key in (
            "high_pass",
            "low_pass",
            "peq",
            "gain_db",
            "mute",
            "compressor",
            "limiter",
            "polarity",
            "delay_ms",
        )
    )


def validate(value):
    """Validate and clone one bounded, non-applying schema-1 interchange document."""
    _require(type(value) is dict and value.keys() == _ROOT)
    _require(
        value["format"] == FORMAT
        and type(value["schema"]) is int
        and value["schema"] == SCHEMA
        and value["mode"] == MODE
    )
    producer = value["producer"]
    _require(
        type(producer) is dict
        and producer.keys() == {"application", "version"}
        and producer["application"] == "ADAM Controller"
        and type(producer["version"]) is str
        and 0 < len(producer["version"]) <= 32
        and _VERSION_TOKEN.fullmatch(producer["version"]) is not None
    )
    _require(value["processor_profile"] == "the-t-racks-dsp204-manual-v1")
    topology = value["topology"]
    _require(topology in TOPOLOGIES)
    _require(value["equipment"] == {"mains": "adam-a7v", "sub": "adam-sub8-legacy-analog"})
    routes = value["routes"]
    expected_routes = (
        [
            {"input": "left", "output": 1, "role": "shared-left"},
            {"input": "right", "output": 2, "role": "shared-right"},
        ]
        if topology == "transparent-front-end"
        else [
            {"input": "left", "output": 1, "role": "main-left"},
            {"input": "right", "output": 2, "role": "main-right"},
            {"input": "left", "output": 3, "role": "sub-left"},
            {"input": "right", "output": 4, "role": "sub-right"},
        ]
    )
    _require(type(routes) is list)
    for row in routes:
        _require(
            type(row) is dict
            and row.keys() == {"input", "output", "role"}
            and type(row["input"]) is str
            and type(row["output"]) is int
            and type(row["role"]) is str
        )
    _require(routes == expected_routes)
    ownership = value["ownership"]
    _require(type(ownership) is dict and ownership.keys() == set(_OWNERS))
    _require(all(type(owner) is str for owner in ownership.values()))
    if topology == "transparent-front-end":
        _require(
            ownership
            == {
                "main_high_pass": "sub8-manual",
                "sub_low_pass_primary": "sub8-manual",
                "main_room_eq": "a7v",
                "sub_room_eq": "none",
                "relative_delay": "unknown",
                "polarity": "sub8-manual",
                "trim": "unknown",
                "protection": "none",
            }
        )
    else:
        _require(
            ownership
            == {
                "main_high_pass": "dsp204-output",
                "sub_low_pass_primary": "dsp204-output",
                "main_room_eq": "unknown",
                "sub_room_eq": "none",
                "relative_delay": "unknown",
                "polarity": "sub8-manual",
                "trim": "unknown",
                "protection": "none",
            }
        )
    _identity_input(value["input_stages"])

    outputs = value["outputs"]
    _require(type(outputs) is list and len(outputs) == 4)
    for port, row in enumerate(outputs, 1):
        _check_output(row, port)
    if topology == "transparent-front-end":
        _require(
            [(r["source"], r["role"], r["enabled"]) for r in outputs]
            == [
                ("left", "shared-left", True),
                ("right", "shared-right", True),
                ("none", "disabled", False),
                ("none", "disabled", False),
            ]
        )
        for row in outputs:
            _require(
                row["high_pass"] == row["low_pass"] == "bypass"
                and not row["peq"]
                and row["gain_db"] == row["delay_ms"] == 0
            )
    else:
        _require(
            [(r["source"], r["role"], r["enabled"]) for r in outputs]
            == [
                ("left", "main-left", True),
                ("right", "main-right", True),
                ("left", "sub-left", True),
                ("right", "sub-right", True),
            ]
        )
        _require(_same_processing(outputs[0], outputs[1]) and _same_processing(outputs[2], outputs[3]))
        _require(outputs[0]["high_pass"] != "bypass" and outputs[0]["low_pass"] == "bypass")
        _require(outputs[2]["high_pass"] == "bypass" and outputs[2]["low_pass"] != "bypass")
        _require(outputs[0]["high_pass"] == outputs[2]["low_pass"])
        _require(all(not row["peq"] for row in outputs))
        _require(all(row["gain_db"] == row["delay_ms"] == 0 for row in outputs))

    downstream = value["downstream_stages"]
    _require(type(downstream) is list and len(downstream) == 6)
    for row in downstream:
        _require(
            type(row) is dict
            and row.keys()
            == {"equipment", "path", "stage", "state", "value", "unit", "bypass_available"}
            and type(row["bypass_available"]) is bool
        )
    low, satellite, *_ = downstream
    _require(
        low["equipment"] == "adam-sub8-legacy-analog"
        and low["path"] == "sub"
        and low["stage"] == "low-pass"
        and low["state"] == "manual"
        and low["unit"] == "Hz"
        and low["bypass_available"] is False
    )
    _number(low["value"], 50, 150)
    _require(
        satellite["equipment"] == "adam-sub8-legacy-analog"
        and satellite["path"] == "satellite"
        and satellite["stage"] == "high-pass"
        and satellite["unit"] == "Hz"
        and satellite["bypass_available"] is True
    )
    if topology == "transparent-front-end":
        _require(
            (satellite["state"], satellite["value"])
            in (("flat", None), ("85-hz", 85.0))
        )
    else:
        _require(low["value"] == 150.0)
        _require(satellite["state"] == "unused" and satellite["value"] is None)
    _require(downstream[2:] == _unknown_downstream())

    _require(
        value["evidence"]
        == {
            "kind": "simulation",
            "a7v_advanced_filters": "unknown",
            "dsp204_snapshot": "not-used",
            "hardware": "not-run",
        }
    )
    _require(value["mapping"] == _expected_mapping(topology))
    _require(value["warning_codes"] == _expected_warnings(topology))
    for name in ("source_digest", "sha256"):
        token = value[name]
        _require(type(token) is str and len(token) == 64 and all(c in "0123456789abcdef" for c in token))
    source_crossover = (
        low["value"]
        if topology == "transparent-front-end"
        else outputs[0]["high_pass"]["frequency_hz"]
    )
    source = _source(topology, source_crossover, (), ())
    _require(value["source_digest"] == _digest(source))
    body = {key: value[key] for key in value if key != "sha256"}
    _require(value["sha256"] == _digest(body))
    return deepcopy(value)


def describe(plan):
    """Render a redacted preview; warning text is generated from bounded codes."""
    plan = validate(plan)

    def shape(value):
        if value == "bypass":
            return "bypass"
        return f"LR{value['order']} {value['frequency_hz']:.1f} Hz"

    def stage(row):
        value = "unknown" if row["value"] is None else f"{row['value']:g} {row['unit']}"
        return (
            f"{row['equipment']} · {row['path']} {row['stage']} · "
            f"{row['state']} · {value} · "
            f"bypass {'available' if row['bypass_available'] else 'unavailable'}"
        )

    lines = [
        "ADAM Controller · External DSP semantic interchange",
        f"Topology · {plan['topology']}",
        "Mode · offline preview · apply unavailable",
        "Hardware · NOT RUN",
        "",
        "Fixed routes",
    ]
    lines.extend(
        f"Input {row['input']} → output {row['output']} → {row['role']}"
        for row in plan["routes"]
    )
    lines.extend(("", "DSP output preview"))
    lines.extend(
        f"Out {row['port']} · {row['role']} · HP {shape(row['high_pass'])} · "
        f"LP {shape(row['low_pass'])} · PEQ {len(row['peq'])} · "
        f"gain {row['gain_db']:+.1f} dB · delay {row['delay_ms']:.1f} ms · "
        f"polarity {row['polarity']}"
        for row in plan["outputs"]
    )
    lines.extend(("", "Downstream manual and unknown stages"))
    lines.extend(stage(row) for row in plan["downstream_stages"])
    lines.extend(("", "Processing ownership"))
    lines.extend(f"{key.replace('_', ' ')} · {owner}" for key, owner in plan["ownership"].items())
    lines.extend(("", "Mapping"))
    lines.extend(f"{row['field']} · {row['status']} · {row['reason']}" for row in plan["mapping"])
    lines.extend(("", "Warnings"))
    lines.extend(f"- {_WARNINGS[code]}" for code in plan["warning_codes"])
    return "\n".join(lines)
