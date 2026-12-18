"""Offline exchange and private reports for the installed project library."""

import hashlib
import json
import os
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from adamcontroller.bass import Layout
from adamcontroller.bassio import Workspace, save
from adamcontroller.library import Library
from adamcontroller.libraryarchive import (
    export_archive,
    import_archive,
    load_example,
    preview_archive,
)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = Library(self.root / "store")
        self.dest = Library(self.root / "new")
        self.arc = self.root / "copy.adamproject"
        for name in ("socket.socket", "adamcontroller.audioio.audio_api"):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        p = self.root / "Private studio.json"
        w = Workspace()
        w.pin("Private pin")
        save(p, w)
        self.main = self.store.add(p, tags=["Private"])
        other = self.root / "Private 2.json"
        save(other, Workspace(Layout(hp_hz=100)))
        linked = self.store.add(other)
        self.store.link(self.main.uid, linked.uid)

    def export(self):
        return export_archive(self.store, self.main.uid, self.arc, private=False)

    def test_summary_omits_labels_and_cannot_restore(self):
        export_archive(self.store, self.main.uid, self.arc)
        raw = self.arc.read_bytes()
        self.assertNotIn(b"Private", raw)
        self.assertNotIn(b"layouts", raw)
        self.assertNotIn(self.main.uid.encode(), raw)
        self.assertNotIn(os.fsencode(str(self.root)), raw)
        self.assertTrue(preview_archive(self.arc)[0].startswith("Report only"))
        with self.assertRaisesRegex(ValueError, "Report only"):
            import_archive(self.dest, self.arc)
        self.assertFalse(self.dest.entries())

    def test_full_round_trip_and_no_overwrite(self):
        result = self.export()
        lines = preview_archive(result)
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[1], hashlib.sha256(result.read_bytes()).hexdigest())
        imported = import_archive(self.dest, result, expected=lines[1])
        self.assertEqual(imported[0].links, (imported[1].uid,))
        original = self.store.get(self.main.uid)
        for new, uid in zip(imported, [original.uid, *original.links]):
            self.assertIsNone(new.source)
            self.assertNotEqual(new.uid, uid)
            self.assertEqual(new.title, self.store.get(uid).title)
            self.assertEqual(
                self.dest.path(new.uid).read_bytes(), self.store.path(uid).read_bytes()
            )
        with self.assertRaises(FileExistsError):
            self.export()
        self.assertEqual(preview_archive(result), lines)

    def test_report_cannot_be_swapped_for_a_full_export(self):
        export_archive(self.store, self.main.uid, self.arc)
        digest = preview_archive(self.arc)[1]
        self.arc = self.root / "other.adamproject"
        self.export()
        with self.assertRaisesRegex(ValueError, "changed"):
            import_archive(self.dest, self.arc, expected=digest)
        self.assertFalse(self.dest.entries())

    def test_reject_corruption_and_unexpected_members_before_import(self):
        with zipfile.ZipFile(self.export()) as z:
            blobs = {k: z.read(k) for k in z.namelist()}
        alt = self.root / "bad.adamproject"
        symlink = zipfile.ZipInfo("files/00.json")
        symlink.external_attr = (stat.S_IFLNK | 0o755) << 16
        for case in ("checksum", "path", "link", "format", "manifest", "compress"):
            with self.subTest(case=case):
                with zipfile.ZipFile(alt, "w") as z:
                    for name, data in blobs.items():
                        compression = zipfile.ZIP_STORED
                        if name == "files/00.json":
                            if case == "link":
                                name = symlink
                            elif case == "path":
                                name = "../not-allowed.json"
                            elif case == "compress":
                                compression = zipfile.ZIP_DEFLATED
                        if name == "files/01.json" and case == "checksum":
                            data = b"!" + data[1:]
                        if name == "manifest.json":
                            if case == "manifest":
                                data = b"[]"
                            elif case == "format":
                                data = json.dumps(dict(json.loads(data), format="fake")).encode()
                        z.writestr(name, data, compress_type=compression)
                with self.assertRaises(ValueError):
                    import_archive(self.dest, alt)
                self.assertEqual(self.dest.entries(), [])
        self.assertFalse((self.root / "not-allowed.json").exists())
        alt.write_bytes(self.arc.read_bytes()[:-42])
        with self.assertRaises(ValueError):
            preview_archive(alt)

    def test_demo_is_local_and_reopens(self):
        example = load_example(self.store)
        self.assertEqual([e.kind for e in example], ["Bass", "Survey", "Studio"])
        self.assertEqual(len(self.store.versions(example[0].uid)), 2)
        self.assertTrue(all(e.source is None for e in example))
        export_archive(self.store, example[0].uid, self.arc, private=False)
        self.assertEqual(len(import_archive(self.dest, self.arc)), 3)
