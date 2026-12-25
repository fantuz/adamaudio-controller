"""Survey file operations. Keep help, version and unrelated commands lightweight."""

import json
from pathlib import Path


def add_survey_command(commands):
    cmd = commands.add_parser(
        "survey",
        allow_abbrev=False,
        help="Create reference files or review relative phone measurements offline.",
    )
    source = cmd.add_mutually_exclusive_group()
    source.add_argument(
        "--example", action="store_true", help="Generate simulated Before and After placements."
    )
    source.add_argument(
        "--signal", type=Path, metavar="WAV", help="Write a stereo reference. Does not play audio."
    )
    source.add_argument(
        "--page",
        type=Path,
        metavar="HTML",
        help="Save the standalone recorder for hosting on trusted HTTPS.",
    )
    source.add_argument(
        "--capture",
        type=Path,
        metavar="WAV",
        help="Analyze a stationary or roaming mono phone recording.",
    )
    cmd.add_argument(
        "--session", type=Path, help="Load an existing survey, optionally before adding a capture."
    )
    cmd.add_argument("--mode", choices=("Check", "Guided", "Roaming"), default="Guided")
    cmd.add_argument("--side", choices=("Left", "Right"), default="Left")
    cmd.add_argument("--zone", help="Position or roaming zone, e.g. Seat or Listening area.")
    cmd.add_argument("--stage", choices=("Before", "After"), default="Before")
    cmd.add_argument(
        "--output",
        type=Path,
        help="Write a new survey (.json), comparison (.csv) or report (.html).",
    )
    cmd.add_argument("--json", action="store_true", help="Print a machine-readable summary.")
    cmd.set_defaults(run=_run)


def _run(args):
    from . import survey, surveyio

    if (args.session and (args.example or args.page or args.signal)) or (
        args.output and (args.page or args.signal)
    ):
        raise ValueError("Use --session and --output with survey measurements only.")
    task = surveyio.target(args.mode, args.side, args.zone, args.stage)
    if args.signal:
        surveyio.write_signal(args.signal, task)
        result = {"saved": "signal", **task, "seconds": surveyio.DURATION[args.mode], "rate": 48000}
    elif args.page:
        surveyio.write_page(args.page)
        result = {"saved": "recorder"}
    else:
        rows = survey.load(args.session) if args.session else []
        if args.example:
            for stage in survey.STAGES:
                for t in surveyio.sequence(args.mode, stage):
                    rows.append(surveyio.example(t))
        if args.capture:
            rows.append(surveyio.read_wav(args.capture, task))
        if not rows:
            raise ValueError("Choose --session, --example, --capture, --signal or --page.")
        result = survey.summary(rows)
        if args.output:
            survey.save(args.output, rows)
    if args.json:
        print(json.dumps(result, allow_nan=False))
    elif "saved" in result:
        print("Saved", result["saved"], "without starting audio or a server.")
    else:
        print(f"{survey.take_count(result['count'])}. {result['scope']}")
        for location in result["locations"]:
            band = next((b for b in location["bands"] if b["hz"] == 1000), None)
            if band:
                value = band["change_db"]
                change = "no comparison" if value is None else f"{value:+.2f} dB"
                print(
                    location["mode"],
                    location["side"],
                    location["zone"],
                    "at 1 kHz",
                    change,
                    band["confidence"],
                )
    return 0
