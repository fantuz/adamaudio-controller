"""Optional private storage exercise. Run python -m tests.stress_library."""

import hashlib
import tempfile
from pathlib import Path
from time import monotonic

from adamcontroller.backplate import demo_defaults
from adamcontroller.backup import save_backup
from adamcontroller.library import Library


def stress():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        lib = Library(root / "catalog")
        source = root / "panel.json"
        save_backup(source, demo_defaults())
        original = source.read_bytes()
        start = monotonic()
        # 303 bounded group transactions of 33 items plus a separately linked source.
        # Titles and IDs differ, identical file contents share a single checked copy.
        uid = lib.add(source).uid
        for first in range(1, 10_000, 33):
            titles = [f"Test {n:04}" for n in range(first, first + 33)]
            lib.import_group([source] * len(titles), titles=titles)
        count = lib.rebuild()
        if count != 10_000 or len(lib.entries("test 99", model="A7V")) != 100:
            raise AssertionError("Search index did not retain the complete collection.")
        indexed = monotonic()
        expected = [hashlib.sha256(original).hexdigest()]
        for rev in range(2, 1001):
            save_backup(source, dict(demo_defaults(), delay=1 + rev // 256, brightness=rev % 256))
            expected.append(hashlib.sha256(source.read_bytes()).hexdigest())
            if lib.checkpoint(uid, f"Version {rev}").rev != rev:
                raise AssertionError("Incorrect revision number.")
        source.unlink()
        reopened = Library(lib.root)
        if [v.sha256 for v in reversed(reopened.versions(uid))] != expected:
            raise AssertionError("Version history mismatch.")
        for rev, sha in enumerate(expected, start=1):
            if hashlib.sha256(reopened.path(uid, rev).read_bytes()).hexdigest() != sha:
                raise AssertionError(f"Damaged revision {rev}.")
        if reopened.restore(uid, 1, root / "restored.json").read_bytes() != original:
            raise AssertionError("First revision failed independent recovery.")
        print(
            f"Indexed and rebuilt 10,000 entries in {indexed - start:.3f}s. "
            f"Saved and verified 1,000 revisions in {monotonic() - indexed:.3f}s. "
            "Recovered the original without the linked file.",
            flush=True,
        )


if __name__ == "__main__":
    stress()
