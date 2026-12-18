"""File-only entry point for multi-position balance and reversible Demo projects."""

import json
from dataclasses import replace
from pathlib import Path

from .studio import PAIR_MODELS, Studio


def correct(samples, correction):
    if correction is None:
        return samples
    return tuple(replace(s, pair=s.pair.correct(correction)) for s in samples)


def read_pairs(entries):
    from . import balance
    from .stereoreview import file_pair

    if len(entries) > 60:
        raise ValueError("Use at most 60 pairs.")
    return tuple(balance.Sample(seat, file_pair(left, right)) for seat, left, right in entries)


def _balance(args):
    from . import balance
    from .balancereport import save_report
    from .matchplan import build_balance_plan
    from .meter import microphone_curve
    from .presets import _checksum
    from .projects import Project
    from .stereoreview import local
    from .workflow import _save_new, rehearse

    imported = args.session or args.pair
    if imported and not args.same_reference:
        raise ValueError(
            "Confirm the same microphone, gain and source level with --same-reference."
        )
    if (args.after_pair or args.after_session or args.mic or args.correction) and not imported:
        raise ValueError("Provide baseline measurements first.")
    if imported and args.example_after:
        raise ValueError("Do not combine imported readings with the generated example.")
    samples = (
        balance.from_session(args.session)
        if args.session
        else read_pairs(args.pair)
        if args.pair
        else balance.example()
    )
    after = (
        balance.example_after()
        if args.example_after
        else balance.from_session(args.after_session)
        if args.after_session
        else read_pairs(args.after_pair or [])
    )
    if args.mic or args.correction:
        correction = microphone_curve(local(args.mic or args.correction), response=bool(args.mic))
        samples, after = correct(samples, correction), correct(after, correction)
    report = balance.analyze(samples, after)
    if not report["blocked"]:
        project = Project(Studio())
        target = next(p.id for r in project.studio.rooms for p in r.pairs if p.model == args.model)
        plan = build_balance_plan(project.studio, target, samples, after)
        rehearse(project.studio, plan)
        if args.project_out:
            project.record_calibration(target, report, plan)
            doc = project.document()
            _save_new(dict(doc, sha256=_checksum(doc)), args.project_out)
    elif args.project_out:
        raise ValueError(report["blocked"])
    if args.output:
        save_report(report, args.output)
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print(
            f"Demo {args.model} | {len(report['seats'])} positions | Confidence {report['confidence']}"
        )
        for seat in report["seats"]:
            print(
                seat["seat"],
                " | ".join(f"{b['name']} {b['gap_db']:+.2f} dB" for b in seat["bands"]),
            )
        if report["blocked"]:
            print("No recommendation.", report["blocked"])
        else:
            cut = report["suggested_db"]
            print(
                f"Trim L {cut['left']:+.1f}, R {cut['right']:+.1f} dB. Worst gap {report['worst_db']:.2f} dB, predicted {report['predicted_worst_db']:.2f} dB."
            )
        if after:
            print(f"Follow-up worst gap {report['after_worst_db']:.2f} dB.")
        for note in report["warnings"]:
            print(note)
    return 1 if report["blocked"] else 0


def add_balance_command(commands):
    cmd = commands.add_parser(
        "balance",
        allow_abbrev=False,
        help="Compare positions and three bands offline. Defaults to a generated example.",
    )
    cmd.set_defaults(run=_balance)
    cmd.add_argument("--json", action="store_true")
    cmd.add_argument(
        "--model", choices=PAIR_MODELS, default="A7V", help="Private Demo rehearsal model"
    )
    cmd.add_argument(
        "--same-reference",
        action="store_true",
        help="Confirm fixed microphone setup, voicing and gain across inputs.",
    )
    for before in (True, False):
        group = cmd.add_mutually_exclusive_group()
        prefix = "--" if before else "--after-"
        group.add_argument(
            prefix + "session", type=Path, help="Saved room session, selected voicing"
        )
        group.add_argument(
            prefix + "pair",
            metavar=("SEAT", "LEFT", "RIGHT"),
            nargs=3,
            action="append",
            help="Repeat per seat or take. Use Seat or Seat 1 to Seat 12.",
        )
        if not before:
            group.add_argument(
                "--example-after",
                action="store_true",
                help="Include a separate simulated follow-up",
            )
    mic = cmd.add_mutually_exclusive_group()
    mic.add_argument("--mic", type=Path, help="Measured mic response (subtract)")
    mic.add_argument("--correction", type=Path, help="Additive mic corrections")
    dest = cmd.add_mutually_exclusive_group()
    dest.add_argument("--output", type=Path, help="New .html, .csv or .json report")
    dest.add_argument(
        "--project-out", type=Path, help="New stopped Studio project with history and two scenes"
    )
