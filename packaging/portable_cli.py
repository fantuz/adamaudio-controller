"""Build a standalone console ZIP on this host after python build.py --smoke-test."""

import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from runpy import run_path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "build" / "portable-cli"
LICENSES = ROOT / "build" / "licenses"
DIST = ROOT / "dist"
VERSION = run_path(str(ROOT / "adamcontroller" / "__init__.py"))["__version__"]


def smoke_inventory(executable: Path) -> None:
    """Exercise the frozen reader and writer with a v2.7 Demo export."""
    slot = {
        "slot": 1,
        "model": "A7V",
        "profile": "A Series",
        "support": "A7V controls",
        "source": "Demo",
        "age_seconds": 1,
        "status": "Reported",
        "application": "2024-01-02 03:04:05",
        "build_id": "0x10443105",
        "bootloader": None,
        "comparison": None,
        "reference": None,
    }
    report = {
        "format": "adam-controller/firmware-inventory-1",
        "replay": False,
        "expires_after_seconds": 60,
        "slots": [slot],
    }
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        source = Path(folder) / "inventory.json"
        output = Path(folder) / "comparison.json"
        source.write_text(json.dumps(report), encoding="utf8")
        result = json.loads(
            subprocess.check_output(
                [executable, "inventory-diff", source, source, "--json", "--save", output],
                cwd=WORK,
                timeout=60,
            )
        )
        if (
            result != json.loads(output.read_text(encoding="utf8"))
            or result["slots"][0]["application"] != "match"
            or result["slots"][0]["bootloader"] != "unknown"
        ):
            raise RuntimeError("The frozen CLI failed its inventory comparison.")
        saved = Path(folder) / "plan.json"
        plan = json.loads(
            subprocess.check_output(
                [executable, "verification-plan", source, "--json", "--save", saved],
                cwd=WORK,
                timeout=60,
            )
        )
        if (
            plan != json.loads(saved.read_text(encoding="utf8"))
            or plan["format"] != "adam-controller/verification-plan-1"
            or plan["hardware"] != "NOT RUN"
            or len(plan["slots"]) != 1
            or plan["slots"][0]["model"] != "A7V"
            or not plan["slots"][0]["steps"]
            or any(step["review"] != "pending" for step in plan["slots"][0]["steps"])
        ):
            raise RuntimeError("The frozen CLI failed its offline verification plan.")


def smoke_test(executable: Path) -> None:
    """Check the frozen entry point offline, without relying on the desktop app."""
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise RuntimeError(f"Missing CLI executable or execute permission: {executable}")

    def invoke(flag):
        return subprocess.check_output([str(executable), flag], cwd=WORK, timeout=60).strip()

    if invoke("--version") != VERSION.encode("ascii"):
        raise RuntimeError("The frozen CLI reported a different version.")
    help_text = invoke("--help")
    report = json.loads(
        subprocess.check_output([str(executable), "self-test", "--json"], cwd=WORK, timeout=60)
    )
    if report["version"] != VERSION or report["status"] != "passed":
        raise RuntimeError("The frozen CLI failed its offline self-test.")
    survey = json.loads(
        subprocess.check_output(
            [str(executable), "survey", "--example", "--mode", "Check", "--json"],
            cwd=WORK,
            timeout=60,
        )
    )
    if survey["count"] != 4 or not survey["simulated"]:
        raise RuntimeError("The frozen CLI failed its room survey rehearsal.")
    for flags in ([], ["--interrupt"]):
        match = json.loads(
            subprocess.check_output(
                [str(executable), "match", "--json", *flags], cwd=WORK, timeout=60
            )
        )
        if (
            match["version"] != VERSION
            or match["status"] != ("recovered" if flags else "verified")
            or not match["cycle"]["restored"]
            or match["target"]["cut_db"] != {"left": -1.5, "right": 0.0}
        ):
            raise RuntimeError("The frozen CLI failed the stereo match rehearsal.")
    commands = (
        b"verify-install",
        b"self-test",
        b"models",
        b"discover",
        b"inspect",
        b"diff",
        b"inventory-diff",
        b"verification-plan",
        b"panel",
        b"curves",
        b"plan",
        b"compare-response",
        b"lab",
        b"scenarios",
        b"survey",
        b"bass",
    )
    if not all(command in help_text for command in commands):
        raise RuntimeError("The frozen CLI help is missing an expected command.")
    smoke_inventory(executable)
    bass = json.loads(
        subprocess.check_output(
            [str(executable), "bass", "--example", "2.2", "--json"], cwd=WORK, timeout=60
        )
    )
    if len(bass["plans"][0]["layout"]["subs"]) != 2:
        raise RuntimeError("Bass planner example failed.")
    # Exercise NumPy and the offline exchange modules in a standalone package.
    example = ROOT / "examples" / "response.txt"
    subprocess.run(
        [str(executable), "plan", str(example), "--json"],
        check=True,
        cwd=WORK,
        timeout=60,
        stdout=subprocess.PIPE,
    )


def archive(executable: Path, output: Path) -> None:
    # Only distribute explicitly named files. The desktop license collection
    # also contains notices for Qt and optional input libraries absent here.
    entry = f"adamctl/{executable.name}"
    versions = (LICENSES / "Versions.txt").read_text(encoding="utf-8").splitlines()
    packages = {"Python", "zeroconf", "ifaddr", "PyInstaller", "numpy"}
    if sys.platform == "win32" and any(line.startswith("comtypes ") for line in versions):
        packages.add("comtypes")
    cli_versions = [line for line in versions if line.partition(" ")[0] in packages]
    if len(cli_versions) != len(packages):
        raise RuntimeError("Run python build.py --smoke-test to collect dependency notices.")
    staging = WORK / "adamctl.zip"
    with ZipFile(staging, "w", compression=ZIP_DEFLATED) as zipfile:
        zipfile.write(executable, entry)
        zipfile.write(ROOT / "LICENSE", "adamctl/LICENSE")
        zipfile.write(ROOT / "docs" / "TESTING.md", "adamctl/docs/TESTING.md")
        zipfile.write(ROOT / "docs" / "READINESS.md", "adamctl/docs/READINESS.md")
        zipfile.write(ROOT / "docs" / "MATCH.md", "adamctl/docs/MATCH.md")
        zipfile.write(ROOT / "assets" / "match-200.png", "adamctl/assets/match-200.png")
        zipfile.write(ROOT / "assets" / "recovery-200.png", "adamctl/assets/recovery-200.png")
        for image in ("bass-map-230.png", "bass-search-230.png"):
            zipfile.write(ROOT / "assets" / image, "adamctl/assets/" + image)
        zipfile.write(ROOT / "docs" / "EQ.md", "adamctl/docs/EQ.md")
        zipfile.write(ROOT / "docs" / "LAB.md", "adamctl/docs/LAB.md")
        for guide in (
            "LAN-DIAGNOSTICS.md",
            "NETWORK-HEALTH.md",
            "DIAGNOSTIC-COMPARISON.md",
            "AUTOMATION.md",
            "STUDIO.md",
            "DESKTOP.md",
            "DISCOVERY-LAB.md",
            "SERVICE-CHECKS.md",
            "HTTPS.md",
            "VIRTUAL-PHONE.md",
            "INVENTORY-PREVIEW.md",
            "VERIFICATION-PLAN.md",
            "SURVEY.md",
            "SURVEY-MAP.md",
            "MOBILE.md",
            "BASS.md",
            "PLACEMENT.md",
            "SUBWOOFERS.md",
            "CALIBRATION.md",
        ):
            zipfile.write(ROOT / "docs" / guide, "adamctl/docs/" + guide)
        zipfile.write(ROOT / "examples" / "response.txt", "adamctl/examples/response.txt")
        for package in sorted(packages.intersection({"numpy", "comtypes"})):
            for notice in (LICENSES / package).rglob("*"):
                if notice.is_file():
                    name = notice.relative_to(LICENSES).as_posix()
                    zipfile.write(notice, "adamctl/licenses/" + name)
        for name in (
            "Python.txt",
            "zeroconf/COPYING",
            "ifaddr/LICENSE.txt",
            "PyInstaller/COPYING.txt",
        ):
            zipfile.write(LICENSES / name, f"adamctl/licenses/{name}")
        zipfile.writestr("adamctl/licenses/Versions.txt", "\n".join(cli_versions) + "\n")

    with ZipFile(staging) as zipfile:
        if zipfile.testzip() is not None:
            raise RuntimeError("The portable CLI ZIP failed its integrity check.")
        if sys.platform != "win32" and not (zipfile.getinfo(entry).external_attr >> 16) & 0o111:
            raise RuntimeError("The ZIP lost the CLI execute permission.")
    staging.replace(output)


def build() -> Path:
    system = {"win32": "windows", "darwin": "macos", "linux": "linux"}[sys.platform]
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    if arch not in ("arm64", "x86_64"):
        raise RuntimeError(f"Unsupported native CLI architecture: {machine}")
    WORK.mkdir(exist_ok=True, parents=True)
    DIST.mkdir(exist_ok=True)
    binary_dir = WORK / "bin"
    signing = []
    identity = os.environ.get("PYINSTALLER_CODESIGN_IDENTITY", "")
    if sys.platform == "darwin" and identity:
        if not re.fullmatch(r"[0-9A-Fa-f]{40}", identity):
            raise RuntimeError("Use the 40-digit Developer ID certificate fingerprint.")
        signing = ["--codesign-identity", identity]
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--noupx",
            "--onefile",
            "--console",
            "--name",
            "adamctl",
            "--collect-submodules",
            "zeroconf",
            "--exclude-module",
            "PySide6",
            "--exclude-module",
            "shiboken6",
            "--exclude-module",
            "rtmidi",
            "--exclude-module",
            "pynput",
            *signing,
            "--specpath",
            str(WORK),
            "--workpath",
            str(WORK / "work"),
            "--distpath",
            str(binary_dir),
            str(ROOT / "run_cli.py"),
        ],
        cwd=ROOT,
        env={**os.environ, "PYINSTALLER_CONFIG_DIR": str(WORK / "pyinstaller-cache")},
        check=True,
    )
    executable = binary_dir / ("adamctl.exe" if system == "windows" else "adamctl")
    smoke_test(executable)
    output = DIST / f"adamctl-{VERSION}-{system}-{arch}.zip"
    archive(executable, output)
    return output


if __name__ == "__main__":
    print(build())
