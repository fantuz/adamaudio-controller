import hashlib
import json
import os
import plistlib
import stat
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

_SOURCE = Path(__file__).resolve().parents[1] / "packaging" / "macos_native.py"
_SWIFT_APP = (
    Path(__file__).resolve().parents[1]
    / "native/macos/Sources/ADAMControllerMac/ADAMControllerMacApp.swift"
)
_SPEC = spec_from_file_location("adam_macos_native", _SOURCE)
macos_native = module_from_spec(_SPEC)
_SPEC.loader.exec_module(macos_native)


class NativeMacPackagingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def executable(self, name):
        path = self.root / name
        path.write_bytes((name + " executable").encode())
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def test_stages_separate_preview_with_minimum_metadata(self):
        app = macos_native.stage_app(
            self.executable("swift"),
            self.executable("adamctl"),
            self.root / "Preview.app",
            macos_native.VERSION,
        )
        receipt = macos_native.verify_layout(app, macos_native.VERSION)
        self.assertEqual(receipt["bundle_id"], macos_native.BUNDLE_ID)
        self.assertEqual(receipt["minimum_macos"], "15.0")
        with (app / "Contents/Info.plist").open("rb") as stream:
            info = plistlib.load(stream)
        self.assertNotIn("NSMicrophoneUsageDescription", info)
        self.assertNotIn("NSLocalNetworkUsageDescription", info)
        self.assertNotIn("NSBonjourServices", info)
        self.assertEqual(info["CFBundleExecutable"], macos_native.EXECUTABLE)
        self.assertTrue(os.access(app / "Contents/Helpers/adamctl", os.X_OK))

    def test_refuses_replacement_missing_executable_and_links(self):
        destination = self.root / "Preview.app"
        destination.mkdir()
        with self.assertRaisesRegex(ValueError, "new native preview"):
            macos_native.stage_app(
                self.executable("swift"),
                self.executable("helper"),
                destination,
                macos_native.VERSION,
            )
        with self.assertRaisesRegex(ValueError, "missing or not executable"):
            macos_native.stage_app(
                self.root / "missing",
                self.executable("other-helper"),
                self.root / "Other.app",
                macos_native.VERSION,
            )

        app = macos_native.stage_app(
            self.executable("app"),
            self.executable("last-helper"),
            self.root / "Linked.app",
            macos_native.VERSION,
        )
        helper = app / "Contents/Helpers/adamctl"
        original = Path.is_symlink
        with patch.object(
            Path,
            "is_symlink",
            autospec=True,
            side_effect=lambda path: path == helper or original(path),
        ):
            with self.assertRaisesRegex(ValueError, "incomplete or linked"):
                macos_native.verify_layout(app, macos_native.VERSION)

    def test_release_app_uses_one_window_and_bundled_helper(self):
        source = _SWIFT_APP.read_text(encoding="utf-8")
        debug_block, release_block = source.split("#endif", 1)
        self.assertIn("#if DEBUG", debug_block)
        self.assertIn('CommandLine.arguments.firstIndex(of: "--helper")', debug_block)
        self.assertIn('environment["ADAMCTL_PATH"]', debug_block)
        self.assertNotIn('"--helper"', release_block)
        self.assertNotIn("ADAMCTL_PATH", release_block)
        self.assertIn('Window("ADAM Controller Native Preview", id: "main")', source)
        self.assertNotIn("WindowGroup", source)

    def test_build_receipt_hashes_the_post_sign_archive_bytes(self):
        project = self.root / "project"
        (project / "docs").mkdir(parents=True)
        (project / "LICENSE").write_text("license", encoding="utf-8")
        (project / "docs/NATIVE-MACOS.md").write_text("guide", encoding="utf-8")
        helper = project / "build/portable-cli/bin/adamctl"
        helper.parent.mkdir(parents=True)
        helper.write_bytes(b"helper-before-signing")
        helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
        swift_bin = self.root / "swift-bin"
        swift_bin.mkdir()
        executable = swift_bin / macos_native.EXECUTABLE
        executable.write_bytes(b"executable-before-signing")
        executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
        output_root = project / "build/native-preview"
        source_sha = "a" * 40

        def mutate_signatures(app):
            for path in (
                app / "Contents/MacOS" / macos_native.EXECUTABLE,
                app / "Contents/Helpers/adamctl",
            ):
                path.write_bytes(path.read_bytes() + b"-signed")

        def write_archive(app, output):
            with ZipFile(output, "w") as archive:
                root = ZipInfo(f"{app.name}/")
                root.external_attr = (stat.S_IFDIR | 0o755) << 16
                archive.writestr(root, b"")
                for path in app.rglob("*"):
                    name = path.relative_to(app.parent).as_posix()
                    info = ZipInfo(name + ("/" if path.is_dir() else ""))
                    info.external_attr = path.stat().st_mode << 16
                    archive.writestr(info, b"" if path.is_dir() else path.read_bytes())

        with (
            patch.object(macos_native, "ROOT", project),
            patch.object(macos_native, "PACKAGE", project / "native/macos"),
            patch.object(macos_native, "OUTPUT", output_root),
            patch.object(macos_native.sys, "platform", "darwin"),
            patch.object(macos_native.platform, "machine", return_value="x86_64"),
            patch.object(macos_native.subprocess, "run"),
            patch.object(
                macos_native.subprocess,
                "check_output",
                side_effect=[str(swift_bin), source_sha],
            ),
            patch.object(macos_native, "helper_smoke"),
            patch.object(macos_native, "ad_hoc_sign", side_effect=mutate_signatures),
            patch.object(macos_native, "archive", side_effect=write_archive),
            patch.dict(os.environ, {"ADAM_NATIVE_SIGNING": "ad-hoc"}, clear=False),
        ):
            output = macos_native.build()

        receipt = json.loads(output.with_suffix(".json").read_text(encoding="utf-8"))
        with ZipFile(output) as archive:
            archived_executable = archive.read(
                f"{macos_native.APP_NAME}.app/Contents/MacOS/{macos_native.EXECUTABLE}"
            )
            archived_helper = archive.read(
                f"{macos_native.APP_NAME}.app/Contents/Helpers/adamctl"
            )
        self.assertEqual(
            receipt["executable_sha256"], hashlib.sha256(archived_executable).hexdigest()
        )
        self.assertEqual(
            receipt["helper_sha256"], hashlib.sha256(archived_helper).hexdigest()
        )
        self.assertNotEqual(
            receipt["executable_sha256"], hashlib.sha256(b"executable-before-signing").hexdigest()
        )
        self.assertNotEqual(
            receipt["helper_sha256"], hashlib.sha256(b"helper-before-signing").hexdigest()
        )


if __name__ == "__main__":
    unittest.main()
