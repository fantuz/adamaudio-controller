import copy
import hashlib
import importlib.util
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "packaging" / "windows_upgrade.py"
SPEC = importlib.util.spec_from_file_location("adam_windows_upgrade", SCRIPT)
assert SPEC and SPEC.loader
windows_upgrade = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(windows_upgrade)

MANIFESTS = {
    "x86_64": ROOT / "packaging" / "windows_upgrade_v391_x86_64.json",
    "arm64": ROOT / "packaging" / "windows_upgrade_v391_arm64.json",
}
EXPECTED_MANIFEST_HASHES = {
    "x86_64": "7f12b53467ef73cec3942f19efe5ede768a1ae02a4246e73a0de9fbd58bc02cc",
    "arm64": "96fc882acf9696ee170f46d779c6b7edb899e2abe6bc6849f4301ae6c2eea3eb",
}
EXPECTED_RECORD_HASHES = {
    "x86_64": "b67b7d07b7028f1d239e147c6db299c7435f71030b3c7c4da462e730a09d389b",
    "arm64": "34d16c5058f68a3fe5a5723aa25952a8da3429092ee4cb43456462c742b0adc5",
}
COMMON_PATHS = {
    "_internal/licenses/numpy/numpy/_core/include/numpy/libdivide/LICENSE.txt",
    "_internal/numpy-2.5.5.dist-info/DELVEWHEEL",
    "_internal/numpy-2.5.5.dist-info/entry_points.txt",
    "_internal/numpy-2.5.5.dist-info/INSTALLER",
    "_internal/numpy-2.5.5.dist-info/licenses/LICENSE.txt",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/_core/include/numpy/libdivide/LICENSE.txt",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/_core/src/common/pythoncapi-compat/COPYING",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/_core/src/highway/LICENSE",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/_core/src/multiarray/dragon4_LICENSE.txt",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/_core/src/npysort/x86-simd-sort/LICENSE.md",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/_core/src/umath/svml/LICENSE",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/fft/pocketfft/LICENSE.md",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/linalg/lapack_lite/LICENSE.txt",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/ma/LICENSE",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/random/LICENSE.md",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/random/src/distributions/LICENSE.md",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/random/src/mt19937/LICENSE.md",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/random/src/pcg64/LICENSE.md",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/random/src/philox/LICENSE.md",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/random/src/sfc64/LICENSE.md",
    "_internal/numpy-2.5.5.dist-info/licenses/numpy/random/src/splitmix64/LICENSE.md",
    "_internal/numpy-2.5.5.dist-info/METADATA",
    "_internal/numpy-2.5.5.dist-info/RECORD",
    "_internal/numpy-2.5.5.dist-info/REQUESTED",
    "_internal/numpy-2.5.5.dist-info/WHEEL",
}
EXPECTED_PATHS = {
    "x86_64": COMMON_PATHS
    | {
        "_internal/api-ms-win-crt-private-l1-1-0.dll",
        "_internal/numpy.libs/libscipy_openblas64_-4e39871015dc1470c682dc512497ee22.dll",
    },
    "arm64": COMMON_PATHS
    | {
        "_internal/numpy.libs/scipy_openblas-ff6d319c52b3e1955d73aac19764c8c0.dll",
    },
}


def manifest_digest(files):
    raw = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(raw).hexdigest()


class WindowsUpgradeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.temp = Path(temporary.name)

    def candidate(self, files=None):
        files = files or {
            "ADAM Controller.exe": {"size": 10, "sha256": "1" * 64},
            "adamctl.exe": {"size": 11, "sha256": "2" * 64},
            "_internal/LICENSE": {"size": 20, "sha256": "3" * 64},
            "_internal/licenses/Versions.txt": {"size": 21, "sha256": "4" * 64},
        }
        return {
            "schema": 1,
            "version": "4.2.5",
            "platform": "windows",
            "files": files,
            "sha256": manifest_digest(files),
        }

    def write_json(self, name, value):
        path = self.temp / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def assert_upgrade_invalid(self, value):
        with self.assertRaises(windows_upgrade.UpgradeInputError):
            windows_upgrade.load_upgrade(self.write_json("upgrade.json", value))

    def assert_candidate_invalid(self, value):
        with self.assertRaises(windows_upgrade.UpgradeInputError):
            windows_upgrade.load_candidate(self.write_json("candidate.json", value))

    def test_archive_derived_manifests_are_exact_and_load(self):
        for architecture, path in MANIFESTS.items():
            with self.subTest(architecture=architecture):
                source = json.loads(path.read_text("utf-8"))
                loaded = windows_upgrade.load_upgrade(path)
                names = [item["path"] for item in loaded["files"]]
                self.assertEqual(loaded, source)
                self.assertEqual(set(names), EXPECTED_PATHS[architecture])
                self.assertEqual(len(names), 27 if architecture == "x86_64" else 26)
                self.assertEqual(names, sorted(names, key=str.casefold))
                self.assertTrue(all(name.startswith("_internal/") for name in names))
                self.assertFalse(any("*" in name or "?" in name or "\\" in name for name in names))
                self.assertEqual(
                    loaded["installation_manifest_sha256"],
                    EXPECTED_MANIFEST_HASHES[architecture],
                )
                self.assertEqual(manifest_digest(loaded["files"]), EXPECTED_RECORD_HASHES[architecture])

    def test_render_is_deterministic_exact_and_host_independent(self):
        candidate_path = self.write_json("candidate.json", self.candidate())
        candidate = windows_upgrade.load_candidate(candidate_path)
        for architecture, path in MANIFESTS.items():
            with self.subTest(architecture=architecture):
                upgrade = windows_upgrade.load_upgrade(path)
                first = windows_upgrade.render(upgrade, candidate)
                second = windows_upgrade.render(upgrade, candidate)
                self.assertEqual(first, second)
                delete_text, code_text = first
                file_lines = [line for line in delete_text.splitlines() if "Type: files;" in line]
                directory_lines = [
                    line for line in delete_text.splitlines() if "Type: dirifempty;" in line
                ]
                self.assertEqual(len(file_lines), len(upgrade["files"]))
                for item, line in zip(upgrade["files"], file_lines, strict=True):
                    expected = item["path"].replace("/", "\\")
                    self.assertEqual(
                        line,
                        f'Type: files; Name: "{{app}}\\{expected}"; Check: CleanupV391',
                    )
                depths = [line.count("\\") for line in directory_lines]
                self.assertEqual(depths, sorted(depths, reverse=True))
                self.assertNotIn(
                    'Type: dirifempty; Name: "{app}\\_internal"; Check: CleanupV391',
                    directory_lines,
                )
                self.assertFalse(any(character in delete_text for character in "*?"))
                self.assertEqual(code_text.count("Files.Add("), len(upgrade["files"]))
                self.assertIn(EXPECTED_MANIFEST_HASHES[architecture], code_text)
                self.assertNotIn(str(ROOT), delete_text + code_text)
                self.assertNotIn(str(self.temp), delete_text + code_text)

    def test_generate_writes_fresh_utf8_without_bom(self):
        candidate = self.write_json("candidate.json", self.candidate())
        delete_include = self.temp / "delete.iss"
        code_include = self.temp / "code.iss"
        windows_upgrade.generate(
            MANIFESTS["x86_64"], candidate, "4.2.5", delete_include, code_include
        )
        before = (delete_include.read_bytes(), code_include.read_bytes())
        self.assertTrue(all(data and not data.startswith(b"\xef\xbb\xbf") for data in before))
        self.assertTrue(all(data.decode("utf-8") for data in before))
        with self.assertRaises(windows_upgrade.UpgradeInputError):
            windows_upgrade.generate(
                MANIFESTS["x86_64"], candidate, "4.2.5", delete_include, code_include
            )
        self.assertEqual(before, (delete_include.read_bytes(), code_include.read_bytes()))

    def test_generate_rejects_stale_or_invalid_candidate_version(self):
        candidate = self.write_json("candidate.json", self.candidate())
        for expected in ("4.2.6", "latest"):
            with self.subTest(expected=expected):
                with self.assertRaises(windows_upgrade.UpgradeInputError):
                    windows_upgrade.generate(
                        MANIFESTS["x86_64"],
                        candidate,
                        expected,
                        self.temp / f"{expected}-delete.iss",
                        self.temp / f"{expected}-code.iss",
                    )

    def test_manifest_rejects_schema_identity_hash_count_and_metadata_changes(self):
        base = json.loads(MANIFESTS["x86_64"].read_text("utf-8"))
        mutations = []
        for key, value in (
            ("schema", 2),
            ("architecture", "arm64"),
            ("from_version", "3.9.0"),
            ("from_commit", "0" * 40),
            ("installation_manifest_sha256", "0" * 64),
        ):
            changed = copy.deepcopy(base)
            changed[key] = value
            mutations.append(changed)
        extra = copy.deepcopy(base)
        extra["unexpected"] = True
        mutations.append(extra)
        removed = copy.deepcopy(base)
        removed["files"].pop()
        mutations.append(removed)
        negative = copy.deepcopy(base)
        negative["files"][0]["size"] = -1
        mutations.append(negative)
        boolean = copy.deepcopy(base)
        boolean["files"][0]["size"] = True
        mutations.append(boolean)
        oversized = copy.deepcopy(base)
        oversized["files"][0]["size"] = 1024**3 + 1
        mutations.append(oversized)
        bad_hash = copy.deepcopy(base)
        bad_hash["files"][0]["sha256"] = "A" * 64
        mutations.append(bad_hash)
        different_valid_hash = copy.deepcopy(base)
        different_valid_hash["files"][0]["sha256"] = "0" * 64
        mutations.append(different_valid_hash)
        different_valid_size = copy.deepcopy(base)
        different_valid_size["files"][0]["size"] += 1
        mutations.append(different_valid_size)
        extra_record_key = copy.deepcopy(base)
        extra_record_key["files"][0]["mode"] = 0
        mutations.append(extra_record_key)
        unsorted = copy.deepcopy(base)
        unsorted["files"][0], unsorted["files"][1] = unsorted["files"][1], unsorted["files"][0]
        mutations.append(unsorted)
        for index, value in enumerate(mutations):
            with self.subTest(index=index):
                self.assert_upgrade_invalid(value)

    def test_manifest_rejects_unsafe_duplicate_and_non_private_paths(self):
        base = json.loads(MANIFESTS["x86_64"].read_text("utf-8"))
        invalid_names = (
            "outside.dll",
            "_internal/*.dll",
            "_internal/file?.dll",
            "_internal\\file.dll",
            "_internal/../file.dll",
            "_internal//file.dll",
            "_internal/con.txt",
            "_internal/file. ",
            "/_internal/file.dll",
            "_internal/C:\\file.dll",
        )
        for name in invalid_names:
            with self.subTest(name=name):
                changed = copy.deepcopy(base)
                changed["files"][0]["path"] = name
                self.assert_upgrade_invalid(changed)
        for name in (base["files"][0]["path"], base["files"][0]["path"].upper()):
            with self.subTest(collision=name):
                changed = copy.deepcopy(base)
                changed["files"][1]["path"] = name
                self.assert_upgrade_invalid(changed)

    def test_reader_rejects_duplicate_keys_invalid_utf8_large_and_directory(self):
        duplicate = self.temp / "duplicate.json"
        duplicate.write_bytes(b'{"schema":1,"schema":1}')
        invalid_utf8 = self.temp / "invalid.json"
        invalid_utf8.write_bytes(b"\xff")
        nested = self.temp / "nested.json"
        nested.write_bytes(b'{"value":' + (b"[" * 2000) + (b"]" * 2000) + b"}")
        large = self.temp / "large.json"
        large.write_bytes(b" " * (2 * 1024 * 1024 + 1))
        for path in (duplicate, invalid_utf8, nested, large, self.temp):
            with self.subTest(path=path.name):
                with self.assertRaises(windows_upgrade.UpgradeInputError):
                    windows_upgrade.load_upgrade(path)

    def test_candidate_requires_exact_safe_bounded_self_consistent_inventory(self):
        base = self.candidate()
        mutations = []
        for key, value in (
            ("schema", 2),
            ("version", "latest"),
            ("platform", "linux"),
            ("sha256", "0" * 64),
        ):
            changed = copy.deepcopy(base)
            changed[key] = value
            mutations.append(changed)
        extra = copy.deepcopy(base)
        extra["unexpected"] = True
        mutations.append(extra)
        empty = copy.deepcopy(base)
        empty["files"] = {}
        empty["sha256"] = manifest_digest(empty["files"])
        mutations.append(empty)
        unsafe_files = {
            **base["files"],
            "../escape": {"size": 1, "sha256": "0" * 64},
        }
        unsafe = self.candidate(unsafe_files)
        mutations.append(unsafe)
        collision_files = {
            **base["files"],
            "_internal/File.dll": {"size": 1, "sha256": "0" * 64},
            "_internal/file.dll": {"size": 1, "sha256": "1" * 64},
        }
        mutations.append(self.candidate(collision_files))
        missing_required = copy.deepcopy(base)
        del missing_required["files"]["adamctl.exe"]
        missing_required["sha256"] = manifest_digest(missing_required["files"])
        mutations.append(missing_required)
        wrong_record = copy.deepcopy(base)
        wrong_record["files"]["ADAM Controller.exe"]["size"] = -1
        wrong_record["sha256"] = manifest_digest(wrong_record["files"])
        mutations.append(wrong_record)
        for index, value in enumerate(mutations):
            with self.subTest(index=index):
                self.assert_candidate_invalid(value)

    def test_candidate_overlap_is_rejected_case_insensitively(self):
        upgrade = windows_upgrade.load_upgrade(MANIFESTS["arm64"])
        obsolete = upgrade["files"][0]["path"].upper()
        candidate_files = {
            **self.candidate()["files"],
            obsolete: {"size": 1, "sha256": "0" * 64},
        }
        candidate = self.candidate(candidate_files)
        candidate = windows_upgrade.load_candidate(self.write_json("candidate.json", candidate))
        with self.assertRaises(windows_upgrade.UpgradeInputError):
            windows_upgrade.render(upgrade, candidate)


if __name__ == "__main__":
    unittest.main()
