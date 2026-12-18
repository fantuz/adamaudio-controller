"""Run the same bass planner and exports as the desktop without importing Qt."""

import json
from pathlib import Path


def add_bass_command(commands):
    cmd = commands.add_parser(
        "bass", allow_abbrev=False, help="Compare simulated bass layouts offline."
    )
    source = cmd.add_mutually_exclusive_group(required=True)
    source.add_argument("--example", choices=("2.0", "2.1", "2.2", "shared", "desk"))
    source.add_argument("--session", type=Path, help="Bass workspace or legacy Room planner JSON.")
    cmd.add_argument(
        "--priority",
        choices=("Reference seat", "Balanced listening area", "Maximum consistency"),
        default="Balanced listening area",
    )
    cmd.add_argument(
        "--optimise",
        action="store_true",
        help="Compare the best candidate with the starting layout.",
    )
    cmd.add_argument(
        "--move", action="store_true", help="Allow placement changes during optimisation."
    )
    cmd.add_argument(
        "--output", type=Path, help="New .json workspace, .html comparison or .csv curves."
    )
    cmd.add_argument(
        "--json", action="store_true", help="Print computed metrics and response traces."
    )
    cmd.set_defaults(run=_run)


def _run(args):
    from . import bassio, bassopt

    if args.move and not args.optimise:
        raise ValueError("Use --move with --optimise.")
    if args.session:
        workspace = bassio.load(args.session)
    else:
        examples = dict(
            zip(("2.0", "2.1", "2.2", "shared", "desk"), bassio.EXAMPLES.values(), strict=True)
        )
        workspace = bassio.Workspace(examples[args.example])
    if args.optimise:
        name = "Starting layout"
        used = {s.casefold() for s in workspace.plans}
        for number in range(2, bassio.LIMIT + 2):
            if name.casefold() not in used:
                break
            name = f"Starting layout {number}"
        workspace.pin(name)
        best = bassopt.optimise(workspace.current, args.priority, args.move)[0]
        workspace.change(best.layout)
    if args.output:
        bassio.export(args.output, workspace, args.priority)
    if args.json:
        print(json.dumps(bassio.report(workspace, args.priority), allow_nan=False))
    else:
        print(bassio.SCOPE)
        print(args.priority)
        for name, plan, result, reason in bassio.comparison(workspace, args.priority):
            summary = (
                f"score {result.value:.2f}, worst {result.worst:.2f} dB, spread {result.spread:.2f} dB"
                if result
                else reason
            )
            print(f"{name} (2.{len(plan.subs)})  {summary}")
    return 0
