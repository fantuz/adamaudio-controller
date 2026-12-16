"""Read-only terminal access to the A7V explorer. Run python -m adamcontroller.cli."""

import argparse
import json
import sys
from contextlib import closing
from pathlib import Path

from . import __version__
from .discovery import discover
from .explorer import CONTROLS, inspect_monitor
from .protocol import Speaker
from .reports import compare_reports, identity_match, load_snapshot
from .session import endpoint


def _text(value):
    """Keep device and file text on one line, even if it contains escape sequences."""
    if value is None:
        return "(missing)"
    line = "".join(c if c.isprintable() else " " for c in str(value))
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    return line.encode(encoding, errors="backslashreplace").decode(encoding)


def _discover(args):
    if not 0 < args.seconds <= 60:
        raise ValueError("Choose a discovery time above 0 and at most 60 seconds.")
    found = [{"ip": ip, "port": port} for _, ip, port in discover(args.seconds)]
    if args.json:
        print(json.dumps(found, indent=2))
    elif found:
        print("OCA candidates (model unverified)")
        for item in found:
            print(f"{item['ip']}:{item['port']}")
    else:
        print("No OCA monitors found.")
    return 0 if found else 1


def _inspect(args):
    with closing(Speaker(*endpoint(args.address))) as monitor:
        report = inspect_monitor(monitor).export()
    fields = report["fields"]
    readable = any(label in fields for label, *_ in CONTROLS.values())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("A7V explorer  |  Read only")
        for field, value in fields.items():
            if field not in ("Name", "Serial"):
                print(f"{field:<22} {_text(value)}")
        print(f"{'Objects':<22} {len(report['objects'])} ({report['enumeration']})")
        if report["median_ms"] is not None:
            print(f"{'Median reply time':<22} {report['median_ms']:.2f} ms")
        for obj in report["objects"]:
            if obj["reading"]:
                print(f"{obj['kind']:<22} {_text(obj['reading'])}  {_text(obj['status'])}")
        for notice in report["notices"]:
            print(_text(notice))
        if not readable:
            print("No readable A7V controls.")
    return 0 if readable else 1


def _diff(args):
    a, b = load_snapshot(args.before), load_snapshot(args.after)
    same = identity_match(a, b)
    changes = [row for row in compare_reports(a, b) if row["status"] != "Same"]
    if args.json:
        print(json.dumps({"same_monitor": same, "changes": changes}, indent=2))
    else:
        print({True: "Same monitor", False: "Different monitors", None: "Identity unknown"}[same])
        if not changes:
            print("No differences in the compared fields.")
        for row in changes:
            print(
                f"{_text(row['category'])} / {_text(row['field'])}  "
                f"{_text(row['before'])} -> {_text(row['after'])}"
            )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="adamctl" if getattr(sys, "frozen", False) else "python -m adamcontroller.cli",
        description="Read A7V diagnostics without enabling speaker control.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(required=True)
    find = commands.add_parser("discover", help="List local OCA addresses and ports.")
    find.add_argument(
        "--seconds", type=float, default=3, help="Discovery time (default 3, max 60)."
    )
    read = commands.add_parser("inspect", help="Read one monitor and hide identifying data.")
    read.add_argument(
        "address", metavar="IPv4[:port]", help="Single monitor, default UDP port 49494."
    )
    diff = commands.add_parser("diff", help="Compare two exported JSON snapshots offline.")
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)
    for command, handler in ((find, _discover), (read, _inspect), (diff, _diff)):
        command.add_argument("--json", action="store_true", help="Print JSON for automation.")
        command.set_defaults(run=handler)
    try:
        args = parser.parse_args(argv)
        return args.run(args)
    except SystemExit as exc:
        return exc.code
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Error: {_text(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
