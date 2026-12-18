"""Build a portable archive for this host. Install packaging/requirements-build.txt first."""

import argparse
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

from adamcontroller import __version__
from adamcontroller.integrity import write_manifest

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
DIST = ROOT / "dist"
PRODUCT = "ADAM Controller"


def collect_licenses() -> None:
    """Collect the licenses shipped with the actual installed packages."""
    target = BUILD / "licenses"
    shutil.copytree(ROOT / "packaging" / "licenses", target, dirs_exist_ok=True)
    for parent in (Path(sys.base_prefix), Path(sysconfig.get_path("stdlib"))):
        if (parent / "LICENSE.txt").is_file():
            shutil.copyfile(parent / "LICENSE.txt", target / "Python.txt")
            break

    packages = [
        "PySide6-Essentials",
        "PySide6-Addons",
        "numpy",
        "cryptography",
        "qrcode",
        "colorama",
        "cffi",
        "pycparser",
        "shiboken6",
        "zeroconf",
        "ifaddr",
        "PyInstaller",
        "python-rtmidi",
    ]
    if sys.platform == "win32":
        packages.append("comtypes")
    else:
        packages += ["pynput", "six"]
        if sys.platform == "darwin":
            packages += ["pyobjc-core", "pyobjc-framework-Cocoa", "pyobjc-framework-Quartz"]
        else:
            packages += ["python-xlib", "evdev"]

    versions = [f"Python {platform.python_version()}  https://www.python.org/downloads/source/"]
    for package in packages:
        try:
            dist = metadata.distribution(package)
        except metadata.PackageNotFoundError:
            continue  # Transitive dependencies differ between package versions.
        versions.append(
            f"{package} {dist.version}  https://pypi.org/project/{package}/{dist.version}/"
        )
        for item in dist.files or ():
            if not item.parts[0].endswith(".dist-info"):
                continue
            if package == "numpy" and item.parts[1:2] == ("licenses",):
                # Several bundled libraries use the same LICENSE.txt basename.
                # Preserve the complete tree, including prefixed notice names.
                destination = target / package / Path(*item.parts[2:])
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(dist.locate_file(item), destination)
                continue
            if not item.name.lower().startswith(("license", "copying", "notice", "copyright")):
                continue
            if "qt-commercial" in item.name.lower():
                continue  # We redistribute the open-source Qt libraries under LGPLv3.
            destination = target / package / item.name
            destination.parent.mkdir(exist_ok=True)
            shutil.copyfile(dist.locate_file(item), destination)
    (target / "Versions.txt").write_text("\n".join(versions) + "\n", encoding="utf-8")


def build(smoke_test: bool) -> Path:
    system = {"win32": "windows", "darwin": "macos", "linux": "linux"}[sys.platform]
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    stem = DIST / f"ADAM-Controller-{__version__}-{system}-{arch}"
    BUILD.mkdir(exist_ok=True)
    collect_licenses()
    spec = BUILD / f"{PRODUCT}.spec"
    shutil.copyfile(ROOT / "packaging" / "desktop.spec.in", spec)
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(spec)],
        cwd=ROOT,
        env={**os.environ, "PYINSTALLER_CONFIG_DIR": str(BUILD / "pyinstaller-cache")},
        check=True,
    )

    folder = DIST / PRODUCT
    if system == "macos":
        folder = DIST / f"{PRODUCT}.app"
        executable = folder / "Contents" / "MacOS" / PRODUCT
    else:
        executable = folder / (f"{PRODUCT}.exe" if system == "windows" else PRODUCT)
        write_manifest(folder, system)
    if smoke_test:
        subprocess.run(
            [str(executable), "--smoke-test"],
            cwd=DIST,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
            check=True,
            timeout=60,
        )
        if system in ("windows", "linux"):
            cli = folder / ("adamctl.exe" if system == "windows" else "adamctl")
            help_text = subprocess.check_output([str(cli), "--help"], cwd=DIST, timeout=60)
            commands = (
                b"models",
                b"discover",
                b"inspect",
                b"diff",
                b"panel",
                b"curves",
                b"plan",
                b"compare-response",
                b"lab",
                b"verify-install",
                b"self-test",
            )
            if not all(name in help_text for name in commands):
                raise RuntimeError("The bundled CLI did not list all expected commands.")
            for command in ("verify-install", "self-test", "match"):
                subprocess.run([str(cli), command, "--json"], cwd=DIST, check=True, timeout=60)
            subprocess.run(
                [str(cli), "bass", "--example", "2.2", "--json"],
                cwd=DIST,
                check=True,
                stdout=subprocess.PIPE,
                timeout=60,
            )
            subprocess.run(
                [str(cli), "survey", "--example", "--mode", "Check", "--json"],
                cwd=DIST,
                check=True,
                stdout=subprocess.PIPE,
                timeout=60,
            )

    if system == "macos":
        # Preserve framework symlinks, signatures and Unix permissions.
        output = Path(f"{stem}.zip")
        subprocess.run(
            ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(folder), str(output)],
            check=True,
        )
        return output
    archive_format = "zip" if system == "windows" else "gztar"
    return Path(shutil.make_archive(str(stem), archive_format, root_dir=DIST, base_dir=folder.name))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Run packaged entry points offline before archiving.",
    )
    print(build(parser.parse_args().smoke_test))
