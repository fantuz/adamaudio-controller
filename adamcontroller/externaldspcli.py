"""Offline CLI for external-DSP interchange previews."""

import json
from pathlib import Path


def add_external_dsp_command(commands):
    command = commands.add_parser(
        "external-dsp",
        allow_abbrev=False,
        help="Preview or validate a non-applying external-DSP interchange file.",
        description=(
            "Offline semantic interchange only. This command never opens ADAM LAN, "
            "a vendor transport, a microphone or playback."
        ),
    )
    source = command.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--example",
        choices=("transparent-front-end", "active-2x4"),
        help="Build an anonymous A7V + legacy Sub8 rehearsal plan.",
    )
    source.add_argument(
        "--validate", type=Path, metavar="PLAN", help="Validate a saved interchange file."
    )
    command.add_argument("--save", type=Path, metavar="NEW_FILE", help="Save new JSON only.")
    command.add_argument("--json", action="store_true", help="Print the strict JSON document.")
    command.set_defaults(run=_run)


def _run(args):
    from .externaldsp import build_plan, describe
    from .externaldspio import load, save

    plan = build_plan(args.example) if args.example else load(args.validate)
    if args.save:
        try:
            save(args.save, plan)
        except FileExistsError:
            raise ValueError("Choose a new output file. Existing files are protected.") from None
        except OSError:
            raise ValueError("Could not save the interchange file.") from None
    print(json.dumps(plan, indent=2, ensure_ascii=False) if args.json else describe(plan))
    return 0
