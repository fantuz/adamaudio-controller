import os
import plistlib
import stat
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
