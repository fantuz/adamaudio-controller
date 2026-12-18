"""Offline bass workspaces. Imported recordings and REW traces never enter the draft."""

import csv
import hashlib
import io
import json
import os
import tempfile
from collections import deque
from dataclasses import asdict, fields
from functools import lru_cache
from html import escape
from pathlib import Path
from types import MappingProxyType

from .bass import Layout, Sub, db, from_plan, response
from .bassopt import PRIORITIES, SEATS, score
from .placement import Plan, load_plan

FORMAT = "adam-bass-1"
LIMIT = 8
MAX_BYTES = 128 * 1024
EXAMPLES = {
    "2.0 · Stereo": Layout(),
    "2.1 · Front centre": Layout(subs=(Sub(x=2, model="Sub8 PRO"),)),
    "2.2 · Opposite walls": Layout(
        subs=(Sub(gain=-6, model="Sub10 PRO"), Sub(x=3, y=4.55, gain=-6, model="Sub10 PRO"))
    ),
    "2.2 · Shared front": Layout(subs=(Sub(gain=-6), Sub(x=3, gain=-6)), shared=True),
    "2.0 · Small desk": Layout(
        room=Plan(width=3, length=3.7, left=0.8, right=0.8, seat_x=1.5, seat_y=1.55)
    ),
}
SCOPE = "Simulation only. Relative levels at ear height. No measured SPL or device settings."
CURRENT = "Current"


def _name(text):
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 40 or not text.isprintable():
        raise ValueError("Use a plan name with 1 to 40 printable characters.")
    name = text.strip()
    if name.casefold() == CURRENT.casefold() or name[0] in "=+-@":
        raise ValueError("Use a distinct name beginning with a word or number.")
    return name


def _state(current, plans):
    if len(plans) > LIMIT or not all(isinstance(v, Layout) for v in [current, *plans.values()]):
        raise ValueError("Use a valid layout and at most eight named plans.")
    named = {}
    for name, plan in plans.items():
        key = _name(name)
        if key.casefold() in {k.casefold() for k in named}:
            raise ValueError("Choose another name. Plan names must be unique.")
        named[key] = plan
    return current, MappingProxyType(named)


class Workspace:
    """Undo records both the layout and the comparison shelf, bounded to 64 actions."""

    def __init__(self, current=Layout(), plans=None):
        self._state = _state(current, {} if plans is None else plans)
        self._past = deque(maxlen=64)
        self._next = deque(maxlen=64)

    @property
    def current(self):
        return self._state[0]

    @property
    def plans(self):
        return self._state[1]

    @property
    def can_undo(self):
        return bool(self._past)

    @property
    def can_redo(self):
        return bool(self._next)

    def _commit(self, current, plans):
        state = _state(current, plans)
        if state != self._state:
            self._past.append(self._state)
            self._state = state
            self._next.clear()

    def change(self, layout):
        self._commit(layout, self.plans)

    def pin(self, name):
        name = _name(name)
        if name in self.plans:
            raise ValueError("Choose another name. That plan already exists.")
        self._commit(self.current, {**self.plans, name: self.current})

    def recall(self, name):
        if name not in self.plans:
            raise ValueError("Choose a saved comparison.")
        self.change(self.plans[name])

    def remove(self, name):
        if name not in self.plans:
            raise ValueError("Choose a saved comparison.")
        self._commit(self.current, {k: v for k, v in self.plans.items() if k != name})

    def undo(self):
        if self._past:
            self._next.append(self._state)
            self._state = self._past.pop()

    def redo(self):
        if self._next:
            self._past.append(self._state)
            self._state = self._next.pop()

    def items(self):
        return [(CURRENT, self.current), *self.plans.items()]


def _checksum(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _pack(workspace):
    body = dict(
        format=FORMAT,
        layouts=[dict(name=name, layout=asdict(plan)) for name, plan in workspace.items()],
    )
    return json.dumps(dict(body, sha256=_checksum(body)), indent=2, allow_nan=False).encode()


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated fields in bass file.")
    return result


def _fields(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise ValueError("Missing or unexpected bass workspace fields.")
    return obj


def _read_layout(layout):
    def checked(obj, kind):
        return _fields(obj, [f.name for f in fields(kind)])

    data = checked(layout, Layout).copy()
    data["room"] = Plan(**checked(data["room"], Plan))
    if not isinstance(data["subs"], list) or len(data["subs"]) > 2:
        raise ValueError("Expected up to two subwoofers.")
    data["subs"] = tuple(Sub(**checked(s, Sub)) for s in data["subs"])
    return Layout(**data)


def _local(path):
    path = Path(path)
    if str(path).replace("\\", "/").startswith("//") or ":" in path.name:
        raise ValueError("Choose a local plan file.")
    return path


def load(path):
    path = _local(path)
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Choose a plan no larger than 128 KiB.")
    try:
        payload = json.loads(raw, object_pairs_hook=_unique)
        if isinstance(payload, dict) and payload.get("format") == "adam-placement-1":
            return Workspace(from_plan(load_plan(path)))
        _fields(payload, ("format", "layouts", "sha256"))
        if payload.pop("sha256") != _checksum(payload) or payload["format"] != FORMAT:
            raise ValueError("Choose an intact Bass Management workspace.")
        rows = payload["layouts"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= LIMIT + 1:
            raise ValueError("Expected a current layout and up to eight alternatives.")
        current = None
        plans = {}
        for index, item in enumerate(rows):
            _fields(item, ("name", "layout"))
            if index == 0 and item["name"] == CURRENT:
                current = _read_layout(item["layout"])
            else:
                name = _name(item["name"])
                if name in plans:
                    raise ValueError("Duplicate comparison name.")
                plans[name] = _read_layout(item["layout"])
        return Workspace(current, plans)
    except (json.JSONDecodeError, UnicodeError, RecursionError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid bass workspace.") from exc


def _write_new(path, data):
    path = _local(path)
    if path.resolve() == _draft().resolve():
        raise ValueError("The recovery file is reserved. Choose another file.")
    with path.open("xb") as file:
        file.write(data)


def save(path, workspace):
    if Path(path).suffix.lower() != ".json":
        raise ValueError("Use a new .json file for the workspace.")
    _write_new(path, _pack(workspace))


def _draft():
    # Independent of desktop version, project, device or Demo preferences.
    return Path.home() / ".adamcontroller" / "bass-recovery.json"


def has_recovery():
    return _draft().is_file()


def recover():
    return load(_draft()) if has_recovery() else None


def clear_recovery():
    _draft().unlink(missing_ok=True)


def autosave(workspace):
    data = _pack(workspace)
    path = _draft()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".bass-", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


@lru_cache(maxsize=64)
def metrics(plan, priority):
    try:
        return score(plan, priority), ""
    except ValueError as exc:
        return None, str(exc)


def comparison(workspace, priority=PRIORITIES[1]):
    rows = []
    for name, plan in workspace.items():
        result, reason = metrics(plan, priority)
        rows.append((name, plan, result, reason))
    return sorted(rows, key=lambda r: (r[2] is None, r[2].value if r[2] else 0))


def report(workspace, priority=PRIORITIES[1]):
    plans = []
    for name, plan in workspace.items():
        result, reason = metrics(plan, priority)
        values = None
        if result:
            values = asdict(result)
            del values["layout"]
        trace = response(plan)
        plans.append(
            dict(
                name=name,
                layout=asdict(plan),
                metrics=values,
                warning=reason,
                headroom_db=trace.headroom,
                frequency_hz=trace.hz.tolist(),
                level_db=trace.db.tolist(),
                phase_deg=trace.phase.tolist(),
                group_delay_ms=trace.group_ms.tolist(),
                cancellation_db=trace.loss.tolist(),
                main_db=db(trace.main).tolist(),
                subs_db=[db(sub).tolist() for sub in trace.subs],
            )
        )
    return dict(
        format="adam-bass-report-1", scope=SCOPE, priority=priority, seats=SEATS, plans=plans
    )


def _csv(data):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(
        [
            "plan",
            "priority",
            "system",
            "hz",
            "main_db",
            "sub_a_db",
            "sub_b_db",
            "total_db",
            "phase_deg",
            "group_delay_ms",
            "cancellation_db",
            "headroom_db",
            "score",
            "warning",
            "scope",
        ]
    )
    for p in data["plans"]:
        subs = p["subs_db"]
        for j, f in enumerate(p["frequency_hz"]):
            writer.writerow(
                [
                    p["name"],
                    data["priority"],
                    f"2.{len(subs)}",
                    f,
                    p["main_db"][j],
                    *(subs[i][j] if i < len(subs) else None for i in range(2)),
                    p["level_db"][j],
                    p["phase_deg"][j],
                    p["group_delay_ms"][j],
                    p["cancellation_db"][j],
                    p["headroom_db"],
                    p["metrics"]["value"] if p["metrics"] else None,
                    p["warning"],
                    SCOPE,
                ]
            )
    return out.getvalue()


def _html(data):
    parts = [
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Bass comparison</title>',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">""",
        "<style>body{font:16px system-ui;color:#18262b;margin:4% auto;padding:0 3%;max-width:940px}section{break-inside:avoid;border-top:1px solid #789;margin-top:2rem}h2{color:#17645b}th,td{padding:.45em;text-align:left}th{background:#e2f3f1}svg{width:100%}table{font-size:92%}</style>",
        "<h1>Bass comparison</h1>",
        f"<p>{SCOPE}</p><p>{escape(data['priority'])} · Lower scores are better. All five seats share a single matching offset. Check the worst seat and cancellation before choosing.</p>",
    ]
    for p in sorted(
        data["plans"], key=lambda row: row["metrics"]["value"] if row["metrics"] else float("inf")
    ):
        info = p["layout"]
        subs = info["subs"]
        r = info["room"]
        main = f"Mains at {r['left']:g} / {r['right']:g} m from the sides, {r['front']:g} m from front, height {r['tweeter']:g} m"
        parts.append(
            f"<section><h2>{escape(p['name'])} · 2.{len(subs)}</h2><p>Room {r['width']:g} × {r['length']:g} × {r['height']:g} m · Seat ({r['seat_x']:g}, {r['seat_y']:g}, {r['ear']:g}) m · Reflection {r['reflection']:g}<br>{main}</p>"
        )
        if subs:
            parts.append(
                f"<p>HP {info['hp']} {info['hp_hz']:g} Hz · LP {info['lp']} {info['lp_hz']:g} Hz · {'Shared' if info['shared'] else 'Independent'} output</p>"
            )
            for i, s in enumerate(subs):
                parts.append(
                    f"<p>Sub {i + 1} · {s['model']} · ({s['x']:g}, {s['y']:g}, {s['z']:g}) m · {s['gain']:+g} dB · {s['delay']:g} ms · {'Inverted' if s['invert'] else 'Normal'}</p>"
                )
        m = p["metrics"]
        if m:
            parts.append(
                f"<p>Score {m['value']:.2f} · Worst {m['worst']:.2f} dB · Spread {m['spread']:.2f} dB · Cancellation {m['loss']:.2f} dB · Offset {m['offset']:+.2f} dB</p>"
            )
            parts.append(
                "<table><tr>"
                + "".join(f"<th>{s}</th>" for s in SEATS)
                + "</tr><tr>"
                + "".join(f"<td>{v:.2f} dB</td>" for v in m["rms"])
                + "</tr></table>"
            )
        else:
            parts.append(f"<p>Ranking unavailable. {escape(p['warning'])}</p>")
        points = " ".join(
            f"{j * 800 / (len(p['level_db']) - 1):.2f},{60 - 5 * max(-24, min(12, v)):.2f}"
            for j, v in enumerate(p["level_db"])
        )
        parts.append(
            f'<p>Seat response · 20–300 Hz (log) · +12 to −24 dB · Peak above reference {p["headroom_db"]:.2f} dB</p><svg viewBox="0 0 800 180" role="img" aria-label="Seat response in dB"><path stroke="#789" d="M0,60H800"/><polyline fill="none" stroke="#17645b" stroke-width="2" points="{points}"/></svg></section>'
        )
    return "".join(parts) + "</html>"


def export(path, workspace, priority=PRIORITIES[1]):
    path = Path(path)
    if path.suffix.lower() == ".json":
        return save(path, workspace)
    data = report(workspace, priority)
    if path.suffix.lower() == ".csv":
        content = _csv(data)
    elif path.suffix.lower() == ".html":
        content = _html(data)
    else:
        raise ValueError("Choose a new .json, .csv or .html file.")
    _write_new(path, content.encode("utf-8"))
