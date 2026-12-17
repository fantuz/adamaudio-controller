import json
import stat
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from adamcontroller import __version__, integrity
from adamcontroller.cli import main

NOTICE = "_internal/licenses/Versions.txt"


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "ADAM Controller"
        self.index = self.root / integrity.MANIFEST
        self.notice = self.root / NOTICE

    def payload(self, system="windows"):
        self.notice.parent.mkdir(parents=True, exist_ok=True)
        suffix = ".exe" if system == "windows" else ""
        for name in ("ADAM Controller" + suffix, "adamctl" + suffix, "_internal/LICENSE", NOTICE):
            (self.root / name).write_bytes(b"original")
        integrity.write_manifest(self.root, system)

    def inventory(self):
        return json.loads(self.index.read_text("ascii"))

    def assert_invalid(self):
        with patch.object(integrity, "_digest", side_effect=AssertionError("unexpected file read")):
            report = integrity.verify_installation(self.root)
        self.assertEqual(report["status"], "invalid")
        self.assertEqual(report["checked"], 0)
        self.assertNotIn(str(self.root), str(report))
        self.assertNotIn("secret", str(report))

    def test_healthy_and_unlisted_files_read_only(self):
        self.payload()
        (self.root / "unins000.exe").write_bytes(b"not packaged")
        with patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
            report = integrity.verify_installation(self.root)
        self.assertTrue(all(call.args[1] == "rb" for call in opened.call_args_list))
        self.assertEqual(report["version"], __version__)
        self.assertEqual(report["platform"], "windows")
        self.assertEqual(report["checked"], 4)
        self.assertEqual(report["status"], "ok")
        self.assertNotIn(str(self.root), str(report))

    def test_offline_cli_missing_notice_round_trip(self):
        self.payload()

        def check(code, status, missing):
            output = StringIO()
            with (
                patch("socket.socket", side_effect=AssertionError("Unexpected network access")),
                redirect_stdout(output),
            ):
                self.assertEqual(main(["verify-install", str(self.root), "--json"]), code)
            report = json.loads(output.getvalue())
            self.assertEqual((report["status"], report["missing"]), (status, missing))
            self.assertNotIn(self.root.parent.name, output.getvalue())

        check(0, "ok", [])
        self.notice.unlink()
        check(1, "damaged", [NOTICE])
        self.notice.write_bytes(b"original")
        check(0, "ok", [])

    def test_missing_same_length_changed_size_changed_and_repair(self):
        self.payload()
        original = self.index.read_bytes()
        self.notice.unlink()
        executable = self.root / "ADAM Controller.exe"
        cli = self.root / "adamctl.exe"
        executable.write_bytes(b"modified")
        cli.write_bytes(b"x")
        damaged = integrity.verify_installation(self.root)
        self.assertEqual(damaged["status"], "damaged")
        self.assertEqual(damaged["checked"], 4)
        self.assertEqual(damaged["missing"], [NOTICE])
        self.assertCountEqual(damaged["changed"], ["ADAM Controller.exe", "adamctl.exe"])
        self.assertIn("Windows Setup", damaged["advice"])
        self.assertEqual(self.index.read_bytes(), original)
        for path in (self.notice, executable, cli):
            path.write_bytes(b"original")
        self.assertEqual(integrity.verify_installation(self.root)["status"], "ok")

    def test_linux_regular_files_checked_runtime_links_omitted(self):
        link = self.root / "_internal/libalias.so"
        real = Path.is_symlink
        self.notice.parent.mkdir(parents=True)
        link.write_bytes(b"link placeholder")
        with patch.object(Path, "is_symlink", lambda path: path == link or real(path)):
            self.payload("linux")
        with (
            patch.object(sys, "platform", "linux"),
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "executable", str(self.root / "adamctl")),
        ):
            self.assertEqual(integrity.desktop_folder(), self.root)
            result = integrity.verify_installation()
        self.assertEqual(
            (result["platform"], result["checked"], result["status"]), ("linux", 4, "ok")
        )
        self.assertNotIn("_internal/libalias.so", self.inventory()["files"])

    def test_linux_midi_library_directory_and_windows_aliases(self):
        name = "_internal/python_rtmidi./libjack-5305d520.so.0.1.0"
        with patch.object(integrity, "os", SimpleNamespace(name="posix")):
            integrity._validate_path(name, "linux")
            with self.assertRaises(ValueError):
                integrity._validate_path(name, "windows")
            for part in (".", "..", "", "bad ", "bad\\name"):
                with self.subTest(part=part), self.assertRaises(ValueError):
                    integrity._validate_path(f"_internal/{part}/file", "linux")
        with patch.object(integrity, "os", SimpleNamespace(name="nt")):
            with self.assertRaises(ValueError):
                integrity._validate_path(name, "linux")

    def test_no_source_or_mac_default_missing_inventory(self):
        with patch.object(sys, "frozen", False, create=True):
            self.assertIsNone(integrity.desktop_folder())
            self.assertEqual(integrity.verify_installation()["status"], "unavailable")
        with (
            patch.object(sys, "platform", "darwin"),
            patch.object(sys, "frozen", True, create=True),
        ):
            self.assertIsNone(integrity.desktop_folder())
        self.root.mkdir()
        self.assertEqual(integrity.verify_installation(self.root)["status"], "unavailable")

    def test_traversal_control_device_and_colliding_paths_rejected_before_payload_reads(self):
        self.payload()
        original = self.inventory()
        for name in (
            "../secret",
            "/secret",
            r"\\host\secret",
            "C:/secret",
            "_internal/../secret",
            "_internal/./secret",
            "_internal//secret",
            "_internal/secret:stream",
            "_internal/secret\\..\\test",
            "_internal/secret\x00",
            "_internal/secret\ud800",
            "_internal/secret\n",
            "_internal/secret. ",
            "_internal/COM¹.txt",
            "_internal/CON .txt",
            "_internal/secret/" + "x" * 256,
            "_internal/" + "d/" * 30 + "secret",
            "_internal/license",
            "installation.json",
        ):
            with self.subTest(name=name):
                files = {**original["files"], name: original["files"][NOTICE]}
                index = {**original, "files": files, "sha256": integrity._index_hash(files)}
                self.index.write_text(json.dumps(index), encoding="ascii")
                self.assert_invalid()

    def test_invalid_and_oversized_inventory(self):
        self.payload()
        original = self.inventory()
        for data in (
            b"{",
            b"\xff",
            b"[" * 10000,
            b" " * (integrity._MAX_INDEX + 1),
            b'{"schema": 1,' + self.index.read_bytes()[1:],
            b"null",
        ):
            with self.subTest(length=len(data)):
                self.index.write_bytes(data)
                self.assert_invalid()
        for values in (
            {"schema": True},
            {"version": "0.0.0"},
            {"platform": "macos"},
            {"platform": []},
            {"sha256": "f" * 64},
            {"secret": "unexpected"},
            {"files": []},
            {"files": {}},
        ):
            with self.subTest(values=values):
                self.index.write_text(json.dumps({**original, **values}), encoding="ascii")
                self.assert_invalid()
        self.index.write_text(json.dumps(original), encoding="ascii")
        with patch.object(integrity, "_MAX_FILES", 3):
            self.assert_invalid()

    def test_invalid_entries_and_oversized_payload(self):
        self.payload()
        index = self.inventory()
        original = index["files"][NOTICE]
        for values in (
            {"size": True},
            {"size": -1},
            {"size": 1.0},
            {"size": integrity._MAX_TOTAL},
            {"sha256": "z" * 64},
            {"sha256": 1},
            {"secret": True},
        ):
            with self.subTest(values=values):
                index["files"][NOTICE] = {**original, **values}
                index["sha256"] = integrity._index_hash(index["files"])
                self.index.write_text(json.dumps(index), encoding="ascii")
                self.assert_invalid()

    def test_reparse_point_or_symlink_at_any_depth(self):
        self.payload()
        real = Path.lstat
        for target in (self.root, self.index, self.notice.parent, self.notice):
            for fake in (
                SimpleNamespace(st_mode=stat.S_IFLNK),
                SimpleNamespace(
                    st_mode=real(target).st_mode,
                    st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
                    st_nlink=1,
                ),
            ):

                def lstat(path):
                    return fake if path == target else real(path)

                with (
                    self.subTest(target=target, mocked_stat=fake),
                    patch.object(Path, "lstat", lstat),
                ):
                    if target in (self.root, self.index):
                        self.assert_invalid()
                    else:
                        result = integrity.verify_installation(self.root)
                        self.assertEqual(result["status"], "damaged")
                        self.assertEqual(result["unreadable"], [NOTICE])

    def test_hardlink_and_permission_denied_never_echo_host_paths(self):
        self.payload()
        alias = self.root.parent / "secret.txt"
        alias.hardlink_to(self.notice)
        report = integrity.verify_installation(self.root)
        self.assertEqual(report["unreadable"], [NOTICE])
        self.assertNotIn(str(alias), str(report))
        alias.unlink()
        real = Path.open

        def denied(path, mode):
            if path == self.notice:
                raise PermissionError(str(alias))
            return real(path, mode)

        with patch.object(Path, "open", denied):
            report = integrity.verify_installation(self.root)
        self.assertEqual(report["unreadable"], [NOTICE])
        self.assertNotIn(str(alias), str(report))
