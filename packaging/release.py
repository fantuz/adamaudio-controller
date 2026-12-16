"""Assemble a complete GitHub release from the native CI jobs."""

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
VERSION = run_path(str(ROOT / "adamcontroller" / "__init__.py"))["__version__"]
TAG = f"v{VERSION}"
TARGETS = {
    "windows-x86_64": "Windows x64",
    "windows-arm64": "Windows ARM64",
    "macos-arm64": "macOS Apple silicon",
    "macos-x86_64": "macOS Intel",
    "linux-x86_64": "Linux x64",
    "linux-arm64": "Linux ARM64",
}


def assets():
    for target in TARGETS:
        ext = "tar.gz" if target.startswith("linux") else "zip"
        if target.startswith("windows"):
            yield target, "installer", f"ADAM-Controller-{VERSION}-{target}-setup.exe"
        yield target, "desktop", f"ADAM-Controller-{VERSION}-{target}.{ext}"
        yield target, "cli", f"adamctl-{VERSION}-{target}.zip"


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def prepare(folder, repo, commit):
    expected = {name for _, _, name in assets()}
    found = {item.name for item in folder.iterdir()}
    if diff := expected ^ found:
        raise ValueError(f"Missing or unexpected assets: {sorted(diff)}")
    for name in expected:
        path = folder / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Invalid asset: {name}")

    base = f"https://github.com/{repo}"
    url = f"{base}/releases/download/{TAG}"
    records, hashes, rows = [], {}, {target: [] for target in TARGETS}
    for target, kind, name in assets():
        alias = name.replace(f"-{VERSION}-", "-")
        path = folder / name
        shutil.copyfile(path, folder / alias)
        hashes[name] = hashes[alias] = digest(path)
        records.append(
            dict(
                platform=target,
                kind=kind,
                file=name,
                alias=alias,
                size=path.stat().st_size,
                sha256=hashes[name],
                url=f"{url}/{name}",
                latest=f"{base}/releases/latest/download/{alias}",
            )
        )
        label = {"installer": "Installer", "desktop": "Portable", "cli": "Command line"}[kind]
        rows[target].append(f"[{label}]({url}/{name})")

    manifest = folder / "release-manifest.json"
    body = dict(version=VERSION, tag=TAG, repository=repo, commit=commit, assets=records)
    manifest.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    hashes[manifest.name] = digest(manifest)
    (folder / "SHA256SUMS").write_text(
        "".join(f"{hashes[k]}  {k}\n" for k in sorted(hashes)), encoding="ascii", newline="\n"
    )
    notes = (ROOT / "docs" / "releases" / f"{TAG}.md").read_text(encoding="utf-8").strip()
    table = ["| Platform | Desktop | Standalone CLI |", "| --- | --- | --- |"]
    for target, links in rows.items():
        gui = " · ".join(links[:-1])
        table.append(f"| {TARGETS[target]} | {gui} | {links[-1]} |")
    return "\n".join(
        [
            notes,
            "",
            "## Downloads",
            "",
            *table,
            "",
            "Windows installers run per user. Extract the entire portable archive before starting the app. "
            "These community builds are unsigned and the macOS app is not notarized.",
            "",
            f"See the [testing guide]({base}/blob/{TAG}/docs/TESTING.md) and "
            f"[source]({base}/tree/{TAG}). Verify the download against [SHA256SUMS]({url}/SHA256SUMS) "
            "with `Get-FileHash <file> -Algorithm SHA256` or `shasum -a 256 <file>`.",
            "",
            f"The [manifest]({url}/release-manifest.json) lists the commit, file sizes, digests and "
            "stable latest links. Each unversioned download is identical to its versioned copy.",
            "",
        ]
    )


def verify(folder, uploaded):
    expected = {file.name: file.stat().st_size for file in folder.iterdir()}
    if {asset["name"]: asset["size"] for asset in uploaded} != expected:
        raise ValueError("GitHub release contents differ from the staged files.")


if __name__ == "__main__":
    folder = ROOT / "release"
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    if sys.argv[1:] == ["--verify-uploads"]:
        verify(folder, json.loads((build / "uploaded.json").read_text(encoding="utf-8"))["assets"])
    else:
        notes = prepare(folder, os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"])
        (build / "release-notes.md").write_text(notes, encoding="utf-8")
