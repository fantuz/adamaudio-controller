"""File-only response commands. Keep NumPy out of CLI startup and network diagnostics."""

import json
from pathlib import Path


def add_analysis_commands(commands, text):
    review = commands.add_parser(
        "stereo-review", allow_abbrev=False, help="Review a stereo pair offline without playback."
    )
    data = review.add_mutually_exclusive_group(required=True)
    data.add_argument("--demo", action="store_true", help="Use a simulated room with impulses.")
    data.add_argument("--session", type=Path, help="Use a full room session or room JSON.")
    data.add_argument("--pair", type=Path, nargs=2, metavar=("LEFT", "RIGHT"))
    review.add_argument("--before", type=Path, nargs=2, metavar=("LEFT", "RIGHT"))
    review.add_argument(
        "--same-reference",
        action="store_true",
        help="Confirm matching levels, mic, gain and listening position.",
    )
    review.add_argument("--band", choices=("500-2000", "200-2000", "1000-4000"), default="500-2000")
    output = review.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--html", action="store_true", help="Print a standalone HTML report.")
    review.set_defaults(run=_review)
    advice = commands.add_parser(
        "recommend-eq", allow_abbrev=False, help="Compare multi-position EQ profiles offline."
    )
    inputs = advice.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--project", type=Path, help="Read a local EQ project (.adamproj).")
    inputs.add_argument(
        "--example", choices=("shared", "one-cut", "conflict"), help="Use five simulated positions."
    )
    advice.add_argument("--group", type=int, help="Project group number in Source order, from 1.")
    advice.add_argument(
        "--json", action="store_true", help="Print a summary without position names."
    )
    advice.set_defaults(run=_recommend_eq)
    curves = commands.add_parser("curves", help="List curves in a REW text file or room report.")
    fit = commands.add_parser(
        "plan", allow_abbrev=False, help="Preview a cut-only EQ prediction offline."
    )
    compare = commands.add_parser("compare-response", help="Compare two response curves offline.")
    for command, handler in ((curves, _curves), (fit, _plan), (compare, _compare)):
        command.set_defaults(run=handler, text=text)
        output = command.add_mutually_exclusive_group()
        output.add_argument("--json", action="store_true", help="Print JSON for automation.")
        if command is fit:
            output.add_argument(
                "--eq-text", action="store_true", help="Print PK filter lines for manual review."
            )
        if command is not compare:
            command.add_argument("file", type=Path, metavar="FILE")
        if command is not curves:
            command.add_argument(
                "--low", type=float, default=40, help="Lower Hz limit (minimum 20, default 40)."
            )
            command.add_argument(
                "--high",
                type=float,
                default=500,
                help="Upper Hz limit (maximum 20000, default 500).",
            )

    index = "Curve number from 'curves' (1-based, default 1)."
    fit.add_argument("--index", type=int, default=1, help=index)
    targets = fit.add_mutually_exclusive_group()
    targets.add_argument(
        "--target", default="Flat", help="Flat (default), Gentle tilt or Bass lift."
    )
    targets.add_argument(
        "--custom-target", metavar="FILE", type=Path, help="One Hz/dB target curve."
    )
    fit.add_argument(
        "--max-cut", type=float, default=6, help="Cut limit in dB (1 to 6, default 6)."
    )
    fit.add_argument(
        "--max-filters", type=int, default=4, help="Filter count limit (1 to 6, default 4)."
    )
    fit.add_argument(
        "--allow-simulation",
        action="store_true",
        help="Acknowledge simulated inputs for --eq-text.",
    )
    for name in ("before", "after"):
        compare.add_argument(name, type=Path, metavar=name.upper())
        compare.add_argument(f"--{name}-index", type=int, default=1, help=index)
    compare.add_argument(
        "--match",
        action="store_true",
        help="Match the after curve using shared 500-2000 Hz or the selected overlap. "
        "By default keep raw levels.",
    )


def _review(args):
    from .stereoreview import (
        assessment,
        file_pair,
        html_report,
        recommendation,
        room_example,
        session_pair,
    )

    if (args.pair or args.before or args.session) and not args.same_reference:
        raise ValueError("Check the measurement setup first, then use --same-reference.")
    current = (
        room_example()
        if args.demo
        else session_pair(args.session)
        if args.session
        else file_pair(*args.pair)
    )
    before = file_pair(*args.before) if args.before else None
    report = assessment(current, tuple(map(int, args.band.split("-"))), before)
    if args.json:
        _json(report)
    elif args.html:
        print(html_report(report).encode("ascii", "xmlcharrefreplace").decode("ascii"))
    else:
        row = report["current"]
        print("Simulated" if row["simulated"] else "Imported", "|", args.band, "Hz")
        print(f"Left minus right {row['left_minus_right_db']:+.2f} dB")
        print(recommendation(row))
        if report["comparison"]:
            change = report["comparison"]
            print(f"Reduction in absolute gap {change['absolute_gap_reduction_db']:+.2f} dB")
            if change["voicing_changed"]:
                print("Voicing tags differ between runs.")
        print(report["caution"])
    return 0


def _recommend_eq(args):
    from . import eqvalidation, multieq, project

    if args.example:
        if args.group is not None:
            raise ValueError("Use --group only with --project.")
        group = multieq.example(args.example == "conflict", five=True)
        settings = (
            project.Settings(max_filters=1, max_cut=3)
            if args.example == "one-cut"
            else project.Settings()
        )
        custom = None
    else:
        if str(args.project).replace("\\", "/").startswith("//"):
            raise ValueError("Use a local EQ project.")
        try:
            curves, settings, custom = project.read_project(args.project)
        except OSError:
            raise ValueError("Cannot read the local EQ project.") from None
        groups = multieq.groups(curves)
        if not groups:
            raise ValueError("Add 3–12 compatible positions for one side to the project.")
        index = args.group
        if index is None and len(groups) == 1:
            index = 1
        if index is None or not 1 <= index <= len(groups):
            raise ValueError(f"Choose --group from 1 to {len(groups)} in desktop Source order.")
        group = groups[index - 1]
    result = eqvalidation.assess(group, settings, custom)
    advice = result.recommendation
    if args.json:
        _json(
            {
                "prediction": True,
                "simulated": result.simulated,
                "side": result.side,
                "target": result.target,
                "range_hz": [result.low, result.high],
                "positions": len(group),
                "recommendation": advice.profile,
                "evidence": advice.evidence,
                "reason": advice.reason,
                "rule": eqvalidation.RULE,
                "warnings": result.warnings,
                "profiles": [
                    {
                        "profile": s.profile,
                        "consistency": s.confidence,
                        "held_out_mean_db": s.mean_benefit,
                        "held_out_min_db": s.worst_benefit,
                        "preview_min_db": s.preview_worst,
                    }
                    for s in result.strategies
                ],
            }
        )
    else:
        source = "SIMULATED" if result.simulated else "Imported"
        print(f"{source} | {result.side} | {result.target} | {result.low:g}-{result.high:g} Hz")
        print(f"Prediction only | {len(group)} positions | No EQ applied")
        print(f"Recommendation | {advice.profile} | Evidence | {advice.evidence}")
        print(advice.reason)
        for strategy in result.strategies:
            print(
                f"{strategy.profile} | {strategy.confidence} | Held-out mean "
                f"{strategy.mean_benefit:+.3f} dB | Minimum {strategy.worst_benefit:+.3f} dB "
                f"| Full preview minimum {strategy.preview_worst:+.3f} dB"
            )
        for warning in result.warnings:
            print("Note |", warning)
    return 0


def _load(path):
    try:
        from .response import load_curves
    except ModuleNotFoundError as exc:
        if exc.name != "numpy":
            raise
        raise RuntimeError("Install NumPy to analyze response files.") from None

    # Reject network share syntax before any filesystem calls.
    if str(path).startswith(("//", "\\\\")):
        raise ValueError("Use a local response file.")
    try:
        return load_curves(path)
    except OSError:
        raise ValueError(
            "Cannot read the local response file. Check its location and access."
        ) from None


def _label(value):
    # Labels and warnings can come from another user's report.
    if "/" in value or "\\" in value:
        return "[private text]"
    return "".join(c if c.isprintable() else " " for c in value).strip()


def _metadata(curve, index, path):
    return {
        "index": index,
        "name": "Response" if curve.name == path.stem else _label(curve.name),
        "side": _label(curve.side),
        "position": _label(curve.position),
        "tag": _label(curve.tag),
        "simulated": curve.simulated,
        "corrected": curve.corrected,
        "warnings": [_label(w) for w in curve.warnings],
        "points": len(curve.hz),
        "low_hz": float(curve.hz[0]),
        "high_hz": float(curve.hz[-1]),
        "phase": curve.phase is not None,
    }


def _describe(info):
    name = info["name"]
    if info["side"]:
        name = " / ".join(filter(None, (info["side"], info["position"], info["tag"])))
    flags = []
    if info["simulated"]:
        flags.append("SIMULATED")
    if info["corrected"]:
        flags.append("mic correction")
    if info["phase"]:
        flags.append("phase")
    if info["warnings"]:
        flags.append("CHECK " + " ".join(info["warnings"]))
    return " | ".join(
        [
            f"{info['index']}. {name}",
            f"{info['points']} points",
            f"{info['low_hz']:g}-{info['high_hz']:g} Hz",
            *flags,
        ]
    )


def _json(value):
    print(json.dumps(value, allow_nan=False, indent=2))


def _curves(args):
    rows = [_metadata(c, i, args.file) for i, c in enumerate(_load(args.file), 1)]
    if args.json:
        _json(rows)
    else:
        for row in rows:
            print(args.text(_describe(row)))
    return 0


def _selected(path, index):
    curves = _load(path)
    if not 1 <= index <= len(curves):
        raise ValueError(
            f"Choose a curve index from 1 to {len(curves)}. Use 'curves' to list them."
        )
    curve = curves[index - 1]
    return curve, _metadata(curve, index, path)


def _band(args):
    if not 20 <= args.low < args.high <= 20000:
        raise ValueError("Choose 20 <= low < high <= 20000 Hz.")


def _plan(args):
    _band(args)
    if not 1 <= args.max_filters <= 6 or not 1 <= args.max_cut <= 6:
        raise ValueError("Choose 1 to 6 filters and a cut limit from 1 to 6 dB.")
    if args.allow_simulation and not args.eq_text:
        raise ValueError("Use --allow-simulation only with --eq-text.")
    curve, info = _selected(args.file, args.index)
    curve.require_eq_input()
    from .correction import TARGETS, eq_text, plan

    simulated = curve.simulated
    if args.custom_target:
        targets = _load(args.custom_target)
        if len(targets) != 1:
            raise ValueError("Supply exactly one custom target curve.")
        custom = targets[0]
        custom.require_eq_input()
        simulated |= custom.simulated
        name, target = "Custom", (custom.hz, custom.db)
    else:
        key = args.target.casefold().replace("-", " ")
        target = name = next((t for t in TARGETS if t.casefold() == key), None)
        if name is None:
            raise ValueError("Choose a target from " + ", ".join(TARGETS) + ".")
    if simulated and args.eq_text and not args.allow_simulation:
        raise ValueError("Simulated input. Use --allow-simulation to export a simulated example.")

    result = plan(
        curve.hz,
        curve.db,
        target=target,
        low=args.low,
        high=args.high,
        max_cut=args.max_cut,
        max_filters=args.max_filters,
    )
    if args.eq_text:
        if not result.filters:
            raise ValueError("No suitable cuts to export. Review the prediction with 'plan'.")
        lines = eq_text(result)
        if simulated:
            print("# SIMULATED prediction for demonstration only.")
        print(lines, end="")
    elif args.json:
        _json(
            {
                "curve": info,
                "simulated": simulated,
                "prediction": True,
                "target": name,
                "low_hz": result.low,
                "high_hz": result.high,
                "max_cut_db": args.max_cut,
                "max_filters": args.max_filters,
                "warnings": list(result.warnings),
                "rms_before_db": result.rms_before,
                "rms_after_db": result.rms_after,
                "filters": [
                    {"frequency_hz": f.frequency, "gain_db": f.gain, "q": f.q}
                    for f in result.filters
                ],
                "frequency_hz": result.hz.tolist(),
                "before_db": result.before.tolist(),
                "target_db": result.target.tolist(),
                "predicted_db": result.predicted.tolist(),
            }
        )
    else:
        print(("SIMULATED | " if simulated else "") + "EQ prediction | No changes applied")
        print(args.text(_describe(info)))
        print(f"Target {name} | {result.low:g}-{result.high:g} Hz")
        print(f"RMS error {result.rms_before:.2f} dB | Predicted {result.rms_after:.2f} dB")
        if not result.filters:
            print("No cuts suggested.")
        for f in result.filters:
            print(f"PK {f.frequency:.1f} Hz | {f.gain:+.2f} dB | Q {f.q:.2f}")
        for message in result.warnings:
            print("Note |", args.text(message))
    return 0


def _compare(args):
    _band(args)
    a, before = _selected(args.before, args.before_index)
    b, after = _selected(args.after, args.after_index)
    if a.simulated != b.simulated:
        raise ValueError("Compare two simulated curves or two measured curves.")
    from .correction import compare
    from .response import comparison_warnings

    result = compare(a.hz, a.db, b.hz, b.db, low=args.low, high=args.high, match=args.match)
    notes = comparison_warnings(a, b)
    if args.json:
        _json(
            {
                "before": before,
                "after": after,
                "simulated": a.simulated,
                "matched": args.match,
                "warnings": notes,
                "offset_db": result.offset,
                "rms_db": result.rms,
                "peak_db": result.peak,
                "frequency_hz": result.hz.tolist(),
                "before_db": result.before.tolist(),
                "after_db": result.after.tolist(),
                "delta_db": result.delta.tolist(),
            }
        )
    else:
        print("Before |", args.text(_describe(before)))
        print("After  |", args.text(_describe(after)))
        print(
            f"{result.hz[0]:g}-{result.hz[-1]:g} Hz | "
            + (f"After offset {result.offset:+.2f} dB" if args.match else "Raw levels")
        )
        print(f"After minus before | RMS {result.rms:.2f} dB | Peak {result.peak:.2f} dB")
        for note in notes:
            print("Note |", args.text(note))
    return 0
