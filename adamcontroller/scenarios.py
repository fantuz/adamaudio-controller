"""Bounded, repeatable controller failure checks using disposable UDP loopback peers."""

import json
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from .lab import HOST, LabServer
from .models import A_SERIES, PROFILES
from .protocol import Speaker
from .stereo import Stereo, StereoError

FORMAT = "adam-controller/scenarios-1"
MODELS = tuple(p.model for p in PROFILES if p.family == A_SERIES)


class _Mismatch(RuntimeError):
    pass


def _require(ok, message):
    if not ok:
        raise _Mismatch(message)


@contextmanager
def _blocked(reason):
    try:
        yield
    except StereoError as error:
        _require(reason in str(error), "Unexpected controller error. Check the pair again.")
    else:
        raise _Mismatch("The controller accepted a command or reading that should have failed.")


def _connect(server):
    # Neither the host nor the port comes from the scenario file or the controller.
    return closing(Speaker(HOST, server.port, timeout=0.35))


def _writes(left, right):
    return left.snapshot()["writes"], right.snapshot()["writes"]


def _lost_ack(pair, left, right, delay):
    right.configure(lose_ack=True)
    with _blocked("Right level"):
        pair.step(-1)
    _require(_writes(left, right) == (1, 1), "Expected a single trim write on each side.")
    _require(right.snapshot()["dropped"] == 1, "The fault did not consume exactly one reply.")
    _require(pair.levels(pair.read()) == (-19, -19), "Readback did not confirm both changes.")
    return "Right reply lost. Both trims read -9.5 dB after one write per side."


def _partial(pair, left, right, delay):
    # Deterministic cut point after both preflight reads. No timing race with Left.
    right.configure(disconnect_on_write=True)
    with _blocked("Right level"):
        pair.step(-1)
    _require(right.snapshot()["faults"].offline, "Right did not disconnect at its write.")
    right.configure(offline=False)
    _require(_writes(left, right) == (1, 0), "Unexpected writes during a partial step.")
    _require(pair.levels(pair.read()) == (-19, -18), "Readback missed the partial change.")
    return "Partial step reported. After reconnect, Left reads -9.5 dB and Right -9 dB."


def _restart(pair, left, right, delay):
    pair.set_dim(True, 2)
    _require(pair.dimmed, "Dim did not arm before the outage.")
    right.configure(offline=True)
    with _blocked("Right identification failed"):
        pair.read()
    _require(not pair.dimmed, "The outage left a stale Dim restore armed.")
    right.reboot()
    _require(pair.levels(pair.read()) == (-20, -20), "Settings changed during restart.")
    _require(_writes(left, right) == (1, 1), "Unexpected writes after reboot.")
    return "The outage invalidated Dim. Both stored trims read -10 dB after restart."


def _replace(pair, left, right, delay):
    right.replace_identity()
    with _blocked("identity changed"):
        pair.set_mute(True)
    _require(_writes(left, right) == (0, 0), "A command reached the wrong pair.")
    return "New serial at the same endpoint. Mute was blocked before either write."


def _move(pair, left, right, delay):
    right.external("level", -17)
    with right.relocate() as moved, _connect(moved) as client:
        with _blocked("Right identification failed"):
            pair.read()
        model, serial = client.identity()
        _require(pair.matches(1, model, serial), "The new endpoint has the wrong identity.")
        _require(client.level() == -17, "The new endpoint has the wrong trim.")
        _require(not moved.snapshot()["writes"], "Unexpected write at the new endpoint.")
    _require(_writes(left, right) == (0, 0), "Unexpected write while verifying the move.")
    return "Old port timed out. Model, serial and trim matched at the new port."


def _stale(pair, left, right, delay):
    pair.set_dim(True, 2)
    right.external("level", -24)
    pair.set_dim(False)
    _require(not pair.dimmed, "A stale restore is still armed.")
    _require(_writes(left, right) == (1, 1), "An obsolete Dim restore sent a write.")
    _require(pair.levels(pair.read()) == (-20, -24), "The external change was lost.")
    return "An external trim change invalidated restore. Left reads -10 dB and Right -12 dB."


def _missing(pair, left, right, delay):
    right.configure(unsupported="level")
    _require(pair.read()[1].level is None, "Unavailable trim was given a numeric value.")
    with _blocked("supported level"):
        pair.step(-1)
    _require(_writes(left, right) == (0, 0), "Trim changed despite incomplete readings.")
    return "Right trim stayed unknown. The linked step was blocked."


def _latency(pair, left, right, delay):
    times = []
    for ms in (0, delay, 0):
        right.configure(latency_ms=ms)
        start = perf_counter()
        pair.identities()  # Model and serial are separate reads on each side.
        times.append((perf_counter() - start) * 1000)
    _require(times[1] >= delay * 1.8, "Both delayed replies were expected.")
    _require(_writes(left, right) == (0, 0), "Identity checks should never send writes.")
    return "Pair identity reads in ms: " + " / ".join(f"{v:.1f}" for v in times) + "."


# The file selects checks by ID only. Never execute supplied actions or load destinations.
CASES = {
    "lost-ack": (
        "Lost acknowledgement",
        "Verify a lost Right reply without repeating the step.",
        _lost_ack,
    ),
    "partial": (
        "Right disconnects",
        "Report partial attenuation. Never raise Left to undo it.",
        _partial,
    ),
    "reboot": ("Restart during Dim", "A failed poll must discard the old Dim restore.", _restart),
    "identity": ("Replaced speaker", "Reject a new serial at the same endpoint.", _replace),
    "move": ("Address change", "Require matching identity at a new loopback port.", _move),
    "stale": ("Stale restore", "Preserve a new external trim when leaving Dim.", _stale),
    "unsupported": ("Missing trim", "Block a linked step when one trim is unknown.", _missing),
    "latency": (
        "Changing latency",
        "Read both identities before, during and after a Right delay.",
        _latency,
    ),
}


@dataclass(frozen=True)
class Plan:
    model: str = "A7V"
    cases: tuple[str, ...] = tuple(CASES)
    latency_ms: int = 25

    def __post_init__(self):
        if self.model not in MODELS:
            raise ValueError("Choose an A Series lab model.")
        if (
            type(self.cases) is not tuple
            or not 1 <= len(self.cases) <= len(CASES)
            or any(type(key) is not str or key not in CASES for key in self.cases)
            or len(set(self.cases)) != len(self.cases)
        ):
            raise ValueError("Choose at least one known scenario and no duplicates.")
        if type(self.latency_ms) is not int or not 5 <= self.latency_ms <= 100:
            raise ValueError("Choose a delay from 5 to 100 ms.")

    def export(self):
        return dict(
            format=FORMAT, model=self.model, cases=list(self.cases), latency_ms=self.latency_ms
        )


def _unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("Repeated field in scenario file.")
    return result


def _local(path):
    if str(path).replace("\\", "/").startswith("//"):
        raise ValueError("Choose a local file.")
    return Path(path)


def load_plan(path):
    with _local(path).open("rb") as src:
        raw = src.read(4097)
    if len(raw) > 4096:
        raise ValueError("A scenario file must fit in 4 KiB.")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid scenario JSON.") from exc
    if (
        not isinstance(data, dict)
        or data.keys() != {"format", "model", "cases", "latency_ms"}
        or data["format"] != FORMAT
        or type(data["cases"]) is not list
    ):
        raise ValueError("Choose a saved scenario plan, not a results file.")
    return Plan(data["model"], tuple(data["cases"]), data["latency_ms"])


def save_json(path, data):
    payload = json.dumps(data, indent=2, allow_nan=False) + "\n"
    with _local(path).open("x", encoding="utf-8") as output:
        output.write(payload)


def _trial(plan, key):
    name, expected, probe = CASES[key]
    line = dict(case=key, name=name, expected=expected, passed=False, writes=None, dropped=None)
    start = perf_counter()
    try:
        with (
            LabServer(plan.model) as left,
            LabServer(plan.model) as right,
            _connect(left) as a,
            _connect(right) as b,
        ):
            try:
                pair = Stereo(a, b)
                _require(pair.levels(pair.read()) == (-18, -18), "Unexpected starting trims.")
                line["detail"] = probe(pair, left, right, plan.latency_ms)
            finally:
                line["writes"] = list(_writes(left, right))
                line["dropped"] = left.snapshot()["dropped"] + right.snapshot()["dropped"]
        line["passed"] = True
    except _Mismatch as exc:
        line["detail"] = str(exc)
    except (StereoError, OSError):
        line["detail"] = "Unexpected loopback error. Check local socket availability and retry."
    line["elapsed_ms"] = round(1000 * (perf_counter() - start), 2)
    return line


def run_plan(plan, *, cancel=None, on_result=None):
    """Each check uses fresh peers. Finish the in-flight check before stopping."""
    results = []
    for key in plan.cases:
        if cancel is not None and cancel.is_set():
            break
        line = _trial(plan, key)
        results.append(line)
        if on_result:
            on_result(line)
    status = "passed" if all(item["passed"] for item in results) else "failed"
    if len(results) != len(plan.cases):
        status = "cancelled"
    return dict(
        format="adam-controller/scenario-report-1",
        plan=plan.export(),
        status=status,
        results=results,
    )


def add_scenario_command(commands):
    parser = commands.add_parser(
        "scenarios", help="Run fault checks on isolated loopback pairs.", allow_abbrev=False
    )
    parser.add_argument("--open", metavar="FILE", help="Run a saved scenario plan.")
    parser.add_argument("--model", choices=MODELS, help="Model on both sides. Default A7V.")
    parser.add_argument(
        "--case",
        choices=CASES,
        action="append",
        help="Repeat to choose checks in order. Default all.",
    )
    parser.add_argument(
        "--latency-ms", type=int, help="Right reply delay for latency, 5 to 100 ms."
    )
    parser.add_argument(
        "--save", metavar="FILE", help="Save this plan to a new local file before running."
    )
    parser.add_argument("--json", action="store_true", help="Print a JSON results report.")
    parser.set_defaults(run=_cli)


def _cli(args):
    if args.open is not None:
        if args.case or args.model or args.latency_ms is not None:
            raise ValueError("Open a saved plan or select options for a new plan.")
        plan = load_plan(args.open)
    else:
        plan = Plan(
            args.model or "A7V",
            tuple(args.case or CASES),
            25 if args.latency_ms is None else args.latency_ms,
        )
    if args.save is not None:
        save_json(args.save, plan.export())
    report = run_plan(plan)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Loopback scenarios | {plan.model} | {report['status']}")
        for item in report["results"]:
            outcome = "PASS" if item["passed"] else "FAIL"
            print(f"{outcome}  {item['case']}  {item['elapsed_ms']:.1f} ms  {item['detail']}")
    return 0 if report["status"] == "passed" else 1
