"""File-only response commands. Keep NumPy out of CLI startup and network diagnostics."""

import json
from pathlib import Path


def add_analysis_commands(commands, text):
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


def _check_fit(curve):
    if curve.warnings:
        raise ValueError("A flagged curve cannot be used for EQ. Repeat the measurement.")
    if curve.side.casefold() == "both":
        raise ValueError("Select one speaker for EQ. Combined Both curves are for comparison only.")


def _plan(args):
    _band(args)
    if not 1 <= args.max_filters <= 6 or not 1 <= args.max_cut <= 6:
        raise ValueError("Choose 1 to 6 filters and a cut limit from 1 to 6 dB.")
    if args.allow_simulation and not args.eq_text:
        raise ValueError("Use --allow-simulation only with --eq-text.")
    curve, info = _selected(args.file, args.index)
    _check_fit(curve)
    from .correction import TARGETS, eq_text, plan

    simulated = curve.simulated
    if args.custom_target:
        targets = _load(args.custom_target)
        if len(targets) != 1:
            raise ValueError("Supply exactly one custom target curve.")
        custom = targets[0]
        _check_fit(custom)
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

    result = compare(a.hz, a.db, b.hz, b.db, low=args.low, high=args.high, match=args.match)
    if args.json:
        _json(
            {
                "before": before,
                "after": after,
                "simulated": a.simulated,
                "matched": args.match,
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
    return 0
