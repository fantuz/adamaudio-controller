import copy
import hashlib
import json
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory

_SOURCE = Path(__file__).resolve().parents[1] / "packaging/finalize_native_release.py"
_SPEC = spec_from_file_location("adam_finalize_native_release", _SOURCE)
native_release = module_from_spec(_SPEC)
_SPEC.loader.exec_module(native_release)


class FinalizeNativeReleaseTests(unittest.TestCase):
    source_sha = "a" * 40
    submission_id = "a1234567-1234-4567-8901-0123456789ab"
    submission_hash = hashlib.sha256(submission_id.encode("ascii")).hexdigest()

    def fixture(self, root):
        evidence = root / "evidence"
        release = root / "release"
        evidence.mkdir()
        release.mkdir()
        receipts = {}
        for index, (architecture, name) in enumerate(native_release.EXPECTED.items(), 1):
            archive = evidence / name
            archive.write_bytes(f"signed-{architecture}".encode())
            final_hash = hashlib.sha256(archive.read_bytes()).hexdigest()
            receipt = {
                "format": "adamaudio-controller/native-preview-receipt",
                "schema": 1,
                "version": native_release.VERSION,
                "source_sha": self.source_sha,
                "architecture": architecture,
                "bundle_id": native_release.BUNDLE_ID,
                "minimum_macos": "15.0",
                "signing": "developer-id",
                "team": native_release.DEVELOPER_ID["team_id"],
                "developer_id_leaf_sha256": native_release.DEVELOPER_ID_LEAF_SHA256,
                "archive_sha256": final_hash,
                "executable_sha256": f"{index}" * 64,
                "helper_sha256": f"{index + 1}" * 64,
                "original_archive_sha256": f"{index + 2}" * 64,
                "original_executable_sha256": f"{index + 3}" * 64,
                "original_helper_sha256": f"{index + 4}" * 64,
                "notarization": {
                    "id_sha256": self.submission_hash,
                    "status": "Accepted",
                    "stapled": True,
                },
            }
            receipt_path = evidence / Path(name).with_suffix(".json").name
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            receipts[architecture] = (receipt_path, receipt)
        return evidence, release, receipts

    def test_stages_exact_pair_and_writes_public_minimal_evidence(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence, release, _ = self.fixture(root)
            summary = root / "build/native-release-evidence.json"
            result = native_release.stage(evidence, release, self.source_sha, summary)
            self.assertEqual(set(result), set(native_release.EXPECTED.values()))
            self.assertEqual(
                {path.name for path in release.iterdir()}, set(native_release.EXPECTED.values())
            )
            saved = json.loads(summary.read_text(encoding="utf-8"))["assets"]
            self.assertEqual(saved, result)
            public_evidence = summary.read_text(encoding="utf-8")
            self.assertNotIn("team", public_evidence)
            self.assertNotIn("id_sha256", public_evidence)
            self.assertNotIn(self.submission_hash, public_evidence)
            self.assertNotIn(self.submission_id, public_evidence)

    def test_rejects_every_unqualified_receipt_field(self):
        mutations = {
            "format": lambda row: row.update(format="wrong"),
            "schema": lambda row: row.update(schema=2),
            "version": lambda row: row.update(version="0.0.0"),
            "revision": lambda row: row.update(source_sha="b" * 40),
            "architecture": lambda row: row.update(architecture="x86_64"),
            "bundle": lambda row: row.update(bundle_id="wrong"),
            "minimum": lambda row: row.update(minimum_macos="14.0"),
            "signing": lambda row: row.update(signing="ad-hoc"),
            "team": lambda row: row.update(team="bad"),
            "leaf": lambda row: row.update(developer_id_leaf_sha256="0" * 64),
            "final hash": lambda row: row.update(archive_sha256="0" * 64),
            "original hash": lambda row: row.update(original_helper_sha256="bad"),
            "missing submission digest": lambda row: row["notarization"].pop(
                "id_sha256"
            ),
            "legacy submission ID": lambda row: row["notarization"].update(
                id=row["notarization"].pop("id_sha256")
            ),
            "short submission digest": lambda row: row["notarization"].update(
                id_sha256="a" * 63
            ),
            "uppercase submission digest": lambda row: row["notarization"].update(
                id_sha256="A" * 64
            ),
            "zero submission digest": lambda row: row["notarization"].update(
                id_sha256="0" * 64
            ),
            "extra notarization field": lambda row: row["notarization"].update(
                private="unexpected"
            ),
            "status": lambda row: row["notarization"].update(status="Invalid"),
            "staple": lambda row: row["notarization"].update(stapled=False),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label), TemporaryDirectory() as temporary:
                root = Path(temporary)
                evidence, release, receipts = self.fixture(root)
                receipt_path, original = receipts["arm64"]
                changed = copy.deepcopy(original)
                mutate(changed)
                receipt_path.write_text(json.dumps(changed), encoding="utf-8")
                with self.assertRaises(ValueError):
                    native_release.stage(
                        evidence, release, self.source_sha, root / "summary.json"
                    )

    def test_rejects_missing_extra_empty_and_existing_destinations(self):
        for mode in ("missing", "extra", "empty", "oversized receipt", "destination"):
            with self.subTest(mode=mode), TemporaryDirectory() as temporary:
                root = Path(temporary)
                evidence, release, _ = self.fixture(root)
                first = evidence / next(iter(native_release.EXPECTED.values()))
                if mode == "missing":
                    first.unlink()
                elif mode == "extra":
                    (evidence / "extra").write_text("x", encoding="utf-8")
                elif mode == "empty":
                    first.write_bytes(b"")
                elif mode == "oversized receipt":
                    receipt = evidence / first.with_suffix(".json").name
                    receipt.write_bytes(b"x" * (64 * 1024 + 1))
                else:
                    (release / first.name).write_text("old", encoding="utf-8")
                with self.assertRaises(ValueError):
                    native_release.stage(
                        evidence, release, self.source_sha, root / "summary.json"
                    )


if __name__ == "__main__":
    unittest.main()
