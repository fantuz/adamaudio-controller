"""Read-only terminal diagnostics and offline response analysis."""

import argparse
import json
import sys
from contextlib import closing
from pathlib import Path

from . import __version__
from .analysiscli import add_analysis_commands
from .discovery import Scan, adapters, describe_scan, discover
from .explorer import CONTROLS, inspect_monitor
from .firewall import discovery_hint
from .firmware import FIRMWARE_FIELDS
from .models import PROFILES
from .panel import watch
from .protocol import Speaker, endpoint
from .reports import compare_reports, identity_match, load_snapshot
from .tcpreader import TcpReader, inspection_endpoint
from .updates import DOWNLOADS, HOW_TO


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
    if args.list_interfaces:
        if args.interface or args.diagnostics:
            raise ValueError("List interfaces separately from a scan.")
        rows = [{"address": ip, "adapter": name} for ip, name in adapters()]
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            for item in rows:
                print(item["address"], _text(item["adapter"]))
        return 0 if rows else 1
    if args.diagnostics:
        scan = Scan(args.interface)
        hint = discovery_hint(profiles=scan.profiles)
        try:
            matches = discover(args.seconds, scan=scan)
        except (ValueError, OSError, RuntimeError):
            report = scan.report(hint, 0, failed=True)
            print(json.dumps(report, indent=2) if args.json else describe_scan(report))
            return 2
        report = scan.report(hint, len(matches))
        print(json.dumps(report, indent=2) if args.json else describe_scan(report))
        return 0 if matches else 1
    found = []
    options = {"scan": Scan(args.interface)} if args.interface else {}
    for _, host, port in discover(args.seconds, include_tcp=True, **options):
        item = {"ip": host.removeprefix("tcp://"), "port": port}
        if host.startswith("tcp://"):
            item["transport"] = "tcp"
        found.append(item)
    if args.json:
        print(json.dumps(found, indent=2))
    elif found:
        print("OCA candidates (model unverified)")
        for item in found:
            scheme = "tcp://" if "transport" in item else ""
            print(f"{scheme}{item['ip']}:{item['port']}")
    else:
        print("No OCA monitors found.")
    return 0 if found else 1


def _models(args):
    rows = [dict(model=p.model, family=p.family, support=p.support) for p in PROFILES]
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            print(f"{row['model']:<13} {row['family']:<11} {row['support']}")
        print("Only A7V controls have hardware evidence. TCP inspection is always read-only.")
        print(HOW_TO, DOWNLOADS)
    return 0


def _inspect(args):
    transport, ip, port = inspection_endpoint(args.address)
    client = TcpReader if transport == "tcp" else Speaker
    with closing(client(ip, port)) as monitor:
        snapshot = inspect_monitor(monitor)
        report = snapshot.export()
    fields = report["fields"]
    readable = any(label in fields for label, *_ in CONTROLS.values())
    if snapshot.profile and not snapshot.a7v_controls:
        readable = "Firmware components" in fields or report["enumeration"] != "Unavailable"
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("AES70 explorer  |  Read only  | ", transport.upper(), " | ", report["support"])
        for field, value in fields.items():
            if field not in ("Name", "Serial"):
                print(f"{field:<22} {_text(value)}")
        if FIRMWARE_FIELDS[0] not in fields:
            for request in report["requests"]:
                if request["getter"] == FIRMWARE_FIELDS[0]:
                    print(f"{FIRMWARE_FIELDS[0]:<22} {_text(request['result'])}")
                    break
        print(f"{'Objects':<22} {len(report['objects'])} ({report['enumeration']})")
        if report["median_ms"] is not None:
            print(f"{'Median reply time':<22} {report['median_ms']:.2f} ms")
        for obj in report["objects"]:
            if obj["reading"]:
                print(f"{obj['kind']:<22} {_text(obj['reading'])}  {_text(obj['status'])}")
            if obj["setting"]:
                print(f"0x{obj['ono']:08X} {obj['kind']:<22} {_text(obj['setting'])}")
        if check := report["firmware_check"]:
            print(check["source"], check["package"])
            print(check["message"])
            print(check["instructions"])
            print(check["downloads"], check["change_log"])
        for notice in report["notices"]:
            print(_text(notice))
        if not readable:
            print(
                "No readable A7V controls."
                if snapshot.a7v_controls
                else "No usable device inventory."
            )
    return 0 if readable else 1


def _panel(args):
    def show(event):
        values = event["settings"]
        print(
            f"{event['elapsed_s']:6.2f}s  "
            + " | ".join(f"{key} {_text(value)}" for key, value in values.items()),
            flush=True,
        )

    if not 1 <= args.seconds <= 300:
        raise ValueError("Choose 1 to 300 seconds.")
    if not args.json:
        print(
            "READ ONLY  |  Mute or disconnect the source before moving controls. "
            "Ext ignores the rear knob. Return controls to their original positions."
        )
    with closing(Speaker(*endpoint(args.address))) as monitor:
        report = watch(monitor, args.seconds, None if args.json else show)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            "Stable samples", report["samples"], "| Modes", ", ".join(report["observed_voicings"])
        )
        print("Raw gain values", report["raw_gain_values"], "| No knob angle or SPL is inferred.")
        for key, (old, new) in report["different_at_end"].items():
            print(f"Changed at end  |  {key}  {old} -> {new}")
    return 0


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


def _inventory_diff(args):
    from . import inventorydiff
    from .inventoryfile import load_report

    try:
        before = load_report(args.before)
        after = load_report(args.after)
        report = inventorydiff.compare_reports(before, after)
    except (ValueError, OSError):
        raise ValueError("Open two valid firmware inventory reports, each up to 64 KiB.") from None
    return _inventory_output(
        args, report, inventorydiff.save_comparison, inventorydiff.format_comparison
    )


def _verification_plan(args):
    from .inventoryfile import load_report
    from .verificationplan import build_plan, demo_reports, format_plan, save_plan

    if args.example and args.after is not None:
        raise ValueError("The example already includes two reports. Omit --after.")
    try:
        if args.example:
            before, after = demo_reports()
        else:
            before = load_report(args.before)
            after = load_report(args.after) if args.after is not None else None
        plan = build_plan(before, after)
    except (ValueError, OSError):
        raise ValueError("Use valid firmware inventory reports of up to 64 KiB each.") from None
    return _inventory_output(args, plan, save_plan, format_plan)


def _inventory_output(args, report, save, describe):
    if args.save is not None:
        try:
            save(args.save, report)
        except FileExistsError:
            raise ValueError("Choose a new output file. Existing files are protected.") from None
        except (ValueError, OSError):
            raise ValueError("Could not save the file. Choose another location.") from None
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for line in describe(report).splitlines():
            print(_text(line))
    return 0


def _verification_plan_command(commands):
    command = commands.add_parser(
        "verification-plan",
        help="Prepare an offline checklist from one or two firmware inventories.",
        description=(
            "Prepare a checklist for each slot in anonymous firmware inventory exports. "
            "This command never connects to monitors or runs hardware checks."
        ),
    )
    source = command.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "before", metavar="BEFORE", nargs="?", type=Path, help="Baseline inventory JSON."
    )
    source.add_argument("--example", action="store_true", help="Use two simulated A7V reports.")
    command.add_argument("--after", metavar="AFTER", type=Path, help="Later inventory JSON.")
    command.add_argument(
        "--save", type=Path, metavar="NEW_FILE", help="Save the plan as JSON in a new file."
    )
    return command


def _match(args):
    from .workflow import demo_match, describe_report

    result = demo_match(
        model=args.model,
        band=tuple(map(int, args.band.split("-"))),
        files=args.pair,
        session=args.session,
        after_files=args.after_pair,
        after_session=args.after_session,
        same_reference=args.same_reference,
        interrupt=args.interrupt,
        project_out=args.project_out,
    )
    if args.json:
        print(json.dumps(result, indent=2, allow_nan=False))
    else:
        for line in describe_report(result):
            print(_text(line))
        if args.project_out:
            print("Saved a separate Studio project with Original and Matched scenes.")
    return 0


def _match_command(commands):
    from .studio import PAIR_MODELS

    command = commands.add_parser(
        "match",
        allow_abbrev=False,
        help="Rehearse stereo matching, automation and recovery on a private Studio copy.",
        description="Offline Demo only. With no measurement input, use a +1.50 dB generated reference.",
    )
    command.add_argument("--model", choices=PAIR_MODELS, default="A7V")
    command.add_argument(
        "--band", choices=("500-2000", "200-2000", "1000-4000"), default="500-2000"
    )
    source = command.add_mutually_exclusive_group()
    source.add_argument(
        "--pair",
        type=Path,
        nargs=2,
        metavar=("LEFT", "RIGHT"),
        help="Two response traces, one per file.",
    )
    source.add_argument("--session", type=Path, help="Saved room session or full room JSON.")
    follow = command.add_mutually_exclusive_group()
    follow.add_argument("--after-pair", type=Path, nargs=2, metavar=("LEFT", "RIGHT"))
    follow.add_argument("--after-session", type=Path)
    command.add_argument(
        "--same-reference",
        action="store_true",
        help="Confirm matching level, mic setup and seat for all imported traces.",
    )
    command.add_argument(
        "--interrupt",
        action="store_true",
        help="Rehearse a stop after automation and verify recovery.",
    )
    command.add_argument(
        "--project-out",
        type=Path,
        metavar="NEW_FILE",
        help="Save both scenes to a new local project after a complete run.",
    )
    return command


def _self_test(args):
    from .readiness import self_test

    result = self_test()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            _text(
                f"Offline self-test {result['status']} · v{__version__} · {result['platform']} {result['architecture']}"
            )
        )
        for item in result["results"]:
            print(
                _text(
                    f"{item['status']}  {item['name']}  {item['detail']}  ({item['elapsed_ms']} ms)"
                )
            )
        for item in result["not_run"]:
            print(_text(f"NOT RUN  {item}"))
    return 0 if result["status"] == "passed" else 1


def _verify(args):
    from .integrity import verify_installation

    result = verify_installation(args.folder)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(_text(f"Installation {result['status']} · {result['checked']} files checked"))
        for key in ("missing", "changed", "unreadable"):
            for name in result[key]:
                print(_text(f"{key}  {name}"))
        print(_text(result["advice"]))
    return 0 if result["status"] == "ok" else 1


def _native_bridge(_args):
    from .nativebridge import serve

    return serve()


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="adamctl" if getattr(sys, "frozen", False) else "python -m adamcontroller.cli",
        description="Read ADAM Audio LAN diagnostics and analyze local response files.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(required=True)
    bridge = commands.add_parser(
        "native-bridge",
        help=argparse.SUPPRESS,
        description="Private offline helper for the native macOS preview.",
    )
    bridge.set_defaults(run=_native_bridge)
    models = commands.add_parser("models", help="List model support offline.")
    checks = commands.add_parser("self-test", help="Run offline checks on simulated data.")
    verify = commands.add_parser(
        "verify-install", help="Check a Windows or Linux desktop installation offline."
    )
    verify.add_argument(
        "folder",
        type=Path,
        nargs="?",
        help="Desktop folder containing installation.json. Defaults to the frozen executable folder.",
    )
    find = commands.add_parser("discover", help="List local OCA addresses and ports.")
    find.add_argument("--list-interfaces", action="store_true", help="List local adapters only.")
    find.add_argument("--interface", default="", metavar="IPv4", help="Browse on this local IPv4.")
    find.add_argument(
        "--diagnostics",
        action="store_true",
        help="Report anonymous UDP discovery counts and app rule hints like Monitor connection.",
    )
    find.add_argument(
        "--seconds", type=float, default=3, help="Discovery time (default 3, max 60)."
    )
    read = commands.add_parser(
        "inspect", help="Read firmware and diagnostics for one device and hide identifying data."
    )
    read.add_argument(
        "address", metavar="ADDRESS", help="IPv4[:port] for UDP or tcp://IPv4:port for TCP."
    )
    diff = commands.add_parser("diff", help="Compare two exported JSON snapshots offline.")
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)
    inventory = commands.add_parser(
        "inventory-diff",
        help="Compare two anonymous firmware inventories offline.",
        description=(
            "Compare firmware inventory exports by slot. Anonymous reports cannot "
            "confirm monitor identity or current firmware. Match the slot order first."
        ),
    )
    inventory.add_argument("before", metavar="BEFORE", type=Path, help="Earlier inventory JSON.")
    inventory.add_argument("after", metavar="AFTER", type=Path, help="Later inventory JSON.")
    inventory.add_argument(
        "--save", type=Path, metavar="NEW_FILE", help="Write comparison JSON to a new file."
    )
    panel = commands.add_parser(
        "panel", help="Observe A Series mode, input, raw gain and EQ changes."
    )
    panel.add_argument(
        "address",
        metavar="IPv4[:port]",
        help="One A Series monitor. Mute the source before moving controls.",
    )
    panel.add_argument(
        "--seconds", type=int, default=60, help="Observation time in seconds (1 to 300)."
    )
    for command, handler in (
        (_match_command(commands), _match),
        (models, _models),
        (checks, _self_test),
        (verify, _verify),
        (find, _discover),
        (read, _inspect),
        (diff, _diff),
        (inventory, _inventory_diff),
        (_verification_plan_command(commands), _verification_plan),
        (panel, _panel),
    ):
        command.add_argument("--json", action="store_true", help="Print JSON for automation.")
        command.set_defaults(run=handler)
    add_analysis_commands(commands, _text)
    from .balancecli import add_balance_command
    from .basscli import add_bass_command
    from .externaldspcli import add_external_dsp_command
    from .lab import add_lab_command
    from .surveycli import add_survey_command

    add_balance_command(commands)
    add_bass_command(commands)
    add_external_dsp_command(commands)
    add_lab_command(commands)
    add_survey_command(commands)
    try:
        args = parser.parse_args(argv)
        return args.run(args)
    except SystemExit as exc:
        return exc.code
    except KeyboardInterrupt:
        return 130
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Error: {_text(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
