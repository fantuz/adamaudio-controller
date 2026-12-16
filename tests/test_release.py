import json
import unittest
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

release = run_path(str(Path(__file__).resolve().parents[1] / "packaging" / "release.py"))


class ReleaseTests(unittest.TestCase):
    def test_complete_matrix_and_upload(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for _, _, name in release["assets"]():
                (root / name).write_bytes(name.encode())
            notes = release["prepare"](root, "owner/repo", "abc")
            files = list(root.iterdir())
            self.assertEqual(len(files), 30)
            manifest = json.loads((root / "release-manifest.json").read_text(encoding="utf8"))
            self.assertEqual(len(manifest["assets"]), 14)
            for item in manifest["assets"]:
                self.assertIn(item["url"], notes)
                self.assertEqual(release["digest"](root / item["alias"]), item["sha256"])
            lines = (root / "SHA256SUMS").read_text().splitlines()
            self.assertEqual(len(lines), 29)
            for line in lines:
                checksum, name = line.split("  ")
                self.assertEqual(release["digest"](root / name), checksum)
            uploads = [{"name": p.name, "size": p.stat().st_size} for p in files]
            release["verify"](root, uploads)
            uploads[0]["size"] = 0
            with self.assertRaises(ValueError):
                release["verify"](root, uploads)

    def test_incomplete_matrix_cannot_publish(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                release["prepare"](Path(tmp), "owner/repo", "abc")
