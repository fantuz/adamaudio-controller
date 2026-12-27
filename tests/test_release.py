import json
import unittest
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

release = run_path(str(Path(__file__).resolve().parents[1] / "packaging" / "release.py"))


class ReleaseTests(unittest.TestCase):
    def evidence(self):
        return {
            name: {
                "architecture": architecture,
                "status": "Accepted",
                "stapled": True,
            }
            for _, architecture in release["NATIVE_PREVIEWS"].items()
            for name in [
                f"ADAM-Controller-Swift-Preview-{release['VERSION']}-macos-{architecture}.zip"
            ]
        }

    def test_complete_matrix_and_upload(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for _, _, name in release["assets"]():
                (root / name).write_bytes(name.encode())
            notes = release["prepare"](
                root, "owner/repo", "abc", native_evidence=self.evidence()
            )
            files = list(root.iterdir())
            self.assertEqual(len(files), 34)
            manifest = json.loads((root / "release-manifest.json").read_text(encoding="utf8"))
            self.assertEqual(len(manifest["assets"]), 16)
            for item in manifest["assets"]:
                self.assertIn(item["url"], notes)
                self.assertEqual(release["digest"](root / item["alias"]), item["sha256"])
                if item["kind"] == "swift-preview":
                    self.assertEqual(item["notarization"]["status"], "Accepted")
                    self.assertTrue(item["notarization"]["stapled"])
            lines = (root / "SHA256SUMS").read_text().splitlines()
            self.assertEqual(len(lines), 33)
            for line in lines:
                checksum, name = line.split("  ")
                self.assertEqual(release["digest"](root / name), checksum)
            uploads = [{"name": p.name, "size": p.stat().st_size} for p in files]
            release["verify"](root, uploads)
            uploads[0]["size"] = 0
            with self.assertRaises(ValueError):
                release["verify"](root, uploads)
            self.assertIn("Developer ID signed, Apple notarized and stapled", notes)
            self.assertIn("PySide desktop and CLI packages remain unsigned", notes)

    def test_standard_draft_preserves_the_existing_inventory(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for _, _, name in release["assets"](False):
                (root / name).write_bytes(name.encode())
            notes = release["prepare"](
                root, "owner/repo", "abc", include_native=False
            )
            files = list(root.iterdir())
            manifest = json.loads((root / "release-manifest.json").read_text())
            self.assertEqual(len(manifest["assets"]), 14)
            self.assertEqual(len(files), 30)
            self.assertEqual(len((root / "SHA256SUMS").read_text().splitlines()), 29)
            self.assertIn("draft remains incomplete", notes)

    def test_final_inventory_requires_verified_notarization_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for _, _, name in release["assets"]():
                (root / name).write_bytes(name.encode())
            with self.assertRaisesRegex(ValueError, "notarization evidence"):
                release["prepare"](root, "owner/repo", "abc")

    def test_incomplete_matrix_cannot_publish(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                release["prepare"](Path(tmp), "owner/repo", "abc")
