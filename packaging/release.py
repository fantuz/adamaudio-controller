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
NATIVE_PREVIEWS = {
    "macos-arm64": "arm64",
    "macos-x86_64": "x86_64",
}


def assets(include_native=True):
    for target in TARGETS:
        ext = "tar.gz" if target.startswith("linux") else "zip"
        if target.startswith("windows"):
            yield target, "installer", f"ADAM-Controller-{VERSION}-{target}-setup.exe"
        yield target, "desktop", f"ADAM-Controller-{VERSION}-{target}.{ext}"
        yield target, "cli", f"adamctl-{VERSION}-{target}.zip"
    if include_native:
        for target, architecture in NATIVE_PREVIEWS.items():
            yield (
                target,
                "swift-preview",
                f"ADAM-Controller-Swift-Preview-{VERSION}-macos-{architecture}.zip",
            )


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def prepare(folder, repo, commit, include_native=True, native_evidence=None):
    expected = {name for _, _, name in assets(include_native)}
    found = {item.name for item in folder.iterdir()}
    if diff := expected ^ found:
        raise ValueError(f"Missing or unexpected assets: {sorted(diff)}")
    preview_names = {
        name for _, kind, name in assets(include_native) if kind == "swift-preview"
    }
    if include_native and set(native_evidence or {}) != preview_names:
        raise ValueError("Verified native notarization evidence is required.")
    for name in expected:
        path = folder / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Invalid asset: {name}")

    base = f"https://github.com/{repo}"
    url = f"{base}/releases/download/{TAG}"
    records, hashes = [], {}
    rows = {target: {} for target in TARGETS}
    for target, kind, name in assets(include_native):
        alias = name.replace(f"-{VERSION}-", "-")
        path = folder / name
        shutil.copyfile(path, folder / alias)
        hashes[name] = hashes[alias] = digest(path)
        record = dict(
            platform=target,
            kind=kind,
            file=name,
            alias=alias,
            size=path.stat().st_size,
            sha256=hashes[name],
            url=f"{url}/{name}",
            latest=f"{base}/releases/latest/download/{alias}",
        )
        if kind == "swift-preview":
            record["notarization"] = native_evidence[name]
        records.append(record)
        label = {
            "installer": "Installer",
            "desktop": "Portable",
            "cli": "Command line",
            "swift-preview": "Signed preview",
        }[kind]
        rows[target].setdefault(kind, []).append(f"[{label}]({url}/{name})")

    manifest = folder / "release-manifest.json"
    body = dict(version=VERSION, tag=TAG, repository=repo, commit=commit, assets=records)
    manifest.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    hashes[manifest.name] = digest(manifest)
    (folder / "SHA256SUMS").write_text(
        "".join(f"{hashes[k]}  {k}\n" for k in sorted(hashes)), encoding="ascii", newline="\n"
    )
    notes = (ROOT / "docs" / "releases" / f"{TAG}.md").read_text(encoding="utf-8").strip()
    table = [
        "| Platform | PySide desktop | SwiftUI preview | Standalone CLI |",
        "| --- | --- | --- | --- |",
    ]
    for target, links in rows.items():
        gui = " · ".join(links.get("installer", []) + links.get("desktop", []))
        preview = " · ".join(links.get("swift-preview", [])) or "—"
        cli = " · ".join(links.get("cli", []))
        table.append(f"| {TARGETS[target]} | {gui} | {preview} | {cli} |")
    trust = (
        "The separate SwiftUI preview is Developer ID signed, Apple notarized and stapled. "
        "The existing PySide desktop and CLI packages remain unsigned community builds and "
        "the supported fallback."
        if include_native
        else "This draft remains incomplete until both signed, notarized and stapled SwiftUI previews pass qualification."
    )
    return "\n".join(
        [
            notes,
            "",
            "## Downloads",
            "",
            *table,
            "",
            "Windows installers run per user. Extract the entire portable archive before starting the app. "
            + trust,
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
    arguments = set(sys.argv[1:])
    if not arguments <= {"--standard", "--verify-uploads"}:
        raise SystemExit("Use --standard and/or --verify-uploads.")
    include_native = "--standard" not in arguments
    if "--verify-uploads" in arguments:
        verify(folder, json.loads((build / "uploaded.json").read_text(encoding="utf-8"))["assets"])
    else:
        evidence = None
        if include_native:
            evidence = json.loads(
                (build / "native-release-evidence.json").read_text(encoding="utf-8")
            )["assets"]
        notes = prepare(
            folder,
            os.environ["GITHUB_REPOSITORY"],
            os.environ["GITHUB_SHA"],
            include_native=include_native,
            native_evidence=evidence,
        )
        (build / "release-notes.md").write_text(notes, encoding="utf-8")
