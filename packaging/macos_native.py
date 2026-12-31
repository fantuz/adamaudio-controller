"""Assemble and verify the separate macOS 15 SwiftUI preview bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "native" / "macos"
OUTPUT = ROOT / "build" / "native-preview"
VERSION = run_path(str(ROOT / "adamcontroller" / "__init__.py"))["__version__"]
APP_NAME = "ADAM Controller Swift Preview"
BUNDLE_ID = "io.github.fantuz.adamcontroller.swift-preview"
EXECUTABLE = "ADAMControllerMac"


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def bundle_info(version: str) -> dict:
    return {
        "CFBundleDevelopmentRegion": "en",
        "CFBundleDisplayName": APP_NAME,
        "CFBundleExecutable": EXECUTABLE,
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": APP_NAME,
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "LSMinimumSystemVersion": "15.0",
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": "Copyright (c) 2026 fantuz and contributors",
        "NSSupportsAutomaticGraphicsSwitching": True,
    }


def stage_app(executable: Path, helper: Path, destination: Path, version: str = VERSION) -> Path:
    """Create a new unsigned app from two already qualified native executables."""
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a new native preview staging path.")
    for path in (executable, helper):
        if not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError("Native preview executable is missing or not executable.")
    contents = destination / "Contents"
    macos = contents / "MacOS"
    helpers = contents / "Helpers"
    resources = contents / "Resources"
    for folder in (macos, helpers, resources):
        folder.mkdir(parents=True)
    shutil.copy2(executable, macos / EXECUTABLE)
    shutil.copy2(helper, helpers / "adamctl")
    shutil.copy2(ROOT / "LICENSE", resources / "LICENSE")
    guide = ROOT / "docs" / "NATIVE-MACOS.md"
    shutil.copy2(guide, resources / guide.name)
    notices = ROOT / "build" / "licenses"
    if notices.is_dir():
        shutil.copytree(notices, resources / "licenses")
    with (contents / "Info.plist").open("wb") as stream:
        plistlib.dump(bundle_info(version), stream, sort_keys=True)
    return destination


def verify_layout(app: Path, version: str = VERSION) -> dict:
    """Check identity and executable digests without launching the Swift app."""
    contents = app / "Contents"
    with (contents / "Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    expected = bundle_info(version)
    if any(info.get(key) != value for key, value in expected.items()):
        raise ValueError("Native preview bundle metadata does not match the source.")
    executable = contents / "MacOS" / EXECUTABLE
    helper = contents / "Helpers" / "adamctl"
    for path in (executable, helper, contents / "Resources" / "LICENSE"):
        if not path.is_file() or path.is_symlink():
            raise ValueError("Native preview bundle is incomplete or linked.")
    if not os.access(executable, os.X_OK) or not os.access(helper, os.X_OK):
        raise ValueError("Native preview lost execute permission.")
    return {
        "format": "adamaudio-controller/native-preview-receipt",
        "schema": 1,
        "version": version,
        "bundle_id": BUNDLE_ID,
        "minimum_macos": "15.0",
        "executable_sha256": digest(executable),
        "helper_sha256": digest(helper),
    }


def helper_smoke(helper: Path) -> dict:
    """Exercise the private protocol without discovery, files, audio or a shell."""
    requests = b"".join(
        json.dumps(request, separators=(",", ":")).encode("ascii") + b"\n"
        for request in (
            {"protocol": 1, "id": "hello", "method": "hello"},
            {
                "protocol": 1,
                "id": "demo",
                "method": "enable_demo",
                "expected_revision": 0,
                "params": {"profile": "A7V"},
            },
            {
                "protocol": 1,
                "id": "step",
                "method": "step_gain",
                "expected_revision": 1,
                "params": {"delta_db": -0.5},
            },
        )
    )
    child = subprocess.run(
        [str(helper), "native-bridge"],
        input=requests,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=True,
    )
    rows = [json.loads(line) for line in child.stdout.splitlines()]
    if (
        len(rows) != 3
        or not all(row.get("ok") for row in rows)
        or any(row.get("version") != VERSION for row in rows)
        or rows[-1]["state"]["gain_db"] != -0.5
        or child.stderr
    ):
        raise RuntimeError("The packaged native helper failed its offline bridge smoke test.")
    return rows[-1]


def native(*args):
    return subprocess.run([str(value) for value in args], check=True, timeout=120)


def ad_hoc_sign(app: Path) -> None:
    helper = app / "Contents" / "Helpers" / "adamctl"
    native("/usr/bin/codesign", "--force", "--sign", "-", "--options", "runtime", helper)
    native("/usr/bin/codesign", "--force", "--sign", "-", "--options", "runtime", app)
    native("/usr/bin/codesign", "--verify", "--deep", "--strict", app)


def archive(app: Path, output: Path) -> None:
    if output.exists() or output.is_symlink():
        raise ValueError("Native preview output already exists.")
    native(
        "/usr/bin/ditto",
        "-c",
        "-k",
        "--sequesterRsrc",
        "--keepParent",
        app,
        output,
    )


def build() -> Path:
    if sys.platform != "darwin":
        raise RuntimeError("Build the native preview on macOS.")
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    if arch not in ("x86_64", "arm64"):
        raise RuntimeError(f"Unsupported native macOS architecture: {machine}")
    helper = ROOT / "build" / "portable-cli" / "bin" / "adamctl"
    if not helper.is_file():
        raise RuntimeError("Build the standalone adamctl before the native preview.")
    subprocess.run(
        ["swift", "build", "--package-path", PACKAGE, "-c", "release"],
        cwd=ROOT,
        check=True,
        timeout=600,
    )
    bin_path = Path(
        subprocess.check_output(
            ["swift", "build", "--package-path", PACKAGE, "-c", "release", "--show-bin-path"],
            cwd=ROOT,
            text=True,
            timeout=60,
        ).strip()
    )
    executable = bin_path / EXECUTABLE
    source_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=30
    ).strip()
    if len(source_sha) != 40 or any(character not in "0123456789abcdef" for character in source_sha):
        raise RuntimeError("Could not identify the native preview source revision.")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="adam-native-", dir=OUTPUT) as folder:
        root = Path(folder)
        app = stage_app(executable, helper, root / f"{APP_NAME}.app")
        verify_layout(app)
        helper_smoke(app / "Contents" / "Helpers" / "adamctl")
        signing = os.environ.get("ADAM_NATIVE_SIGNING", "ad-hoc")
        if signing == "ad-hoc":
            ad_hoc_sign(app)
        elif signing != "skip":
            raise RuntimeError("ADAM_NATIVE_SIGNING must be ad-hoc or skip.")
        packaged_layout = verify_layout(app)
        output = OUTPUT / f"ADAM-Controller-Swift-Preview-{VERSION}-macos-{arch}.zip"
        archive(app, output)
        receipt = {
            **packaged_layout,
            "architecture": arch,
            "source_sha": source_sha,
            "archive_sha256": digest(output),
            "signing": signing,
        }
        receipt_path = output.with_suffix(".json")
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(build())
