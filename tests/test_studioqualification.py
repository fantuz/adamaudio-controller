"""Stopped Studio review, privacy and qualification bundle tests."""

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from adamcontroller.audit import Evidence
from adamcontroller.presets import _checksum
from adamcontroller.studio import Studio
from adamcontroller.studioqualification import (
    FIELD_CHECKS,
    MAX_BYTES,
    STAGES,
    build_bundle,
    bundle_html,
    crosswalk,
    empty_progress,
    load_progress,
    progress_path,
    recovery_round_trip,
    save_bundle,
    save_progress,
    summarize_evidence,
    workflow_digest,
)


class StudioQualificationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="PRIVATE-v4-")))
        self.path = self.root / "private-studio.json"
        self.studio = Studio()
        self.studio.rename(self.studio.rooms[0].id, "Private control room")
        self.studio.save(self.path)
        self.target = self.studio.rooms[0].id
        self.progress = empty_progress(self.studio, self.target)
        self.store = progress_path(self.path)

    def evidence(self, *, serial="PRIVATE-SERIAL"):
        return Evidence(
            "A7V",
            False,
            serial,
            datetime(2026, 12, 26, 1, 2, 3, tzinfo=timezone.utc),
            {
                ("Firmware", "Application build"): "2024-10-31",
                ("Reads", "0x00010001 · 2.1"): "OK",
                ("Reads", "0x00010002 · 2.1"): "Timeout",
            },
            True,
            "udp",
        )

    def complete(self):
        self.progress["reviews"] = {stage.key: "reviewed" for stage in STAGES}
        self.progress["recovery_verified"] = recovery_round_trip(self.studio)
        self.progress["evidence"] = summarize_evidence([self.evidence()])
        return self.progress

    def test_progress_round_trip_is_separate_redacted_and_stale_safe(self):
        self.progress["reviews"]["target"] = "reviewed"
        self.progress["evidence"] = summarize_evidence([self.evidence()])
        save_progress(self.store, self.progress)
        raw = self.store.read_text(encoding="utf-8")
        loaded, status = load_progress(self.store, self.studio, self.target)
        self.assertEqual((status, loaded), ("resumed", self.progress))
        for private in (
            "Private control room",
            "PRIVATE-SERIAL",
            str(self.root),
            self.target,
            self.studio.rooms[0].pairs[0].id,
        ):
            self.assertNotIn(private, raw)

        other = self.studio.rooms[1].id
        stale, status = load_progress(self.store, self.studio, other)
        self.assertEqual(status, "stale")
        self.assertFalse(stale["reviews"] or stale["evidence"])
        self.assertEqual(Studio.load(self.path).document(), self.studio.document())
        self.assertEqual(self.store.read_text(encoding="utf-8"), raw)

    def test_corrupt_or_link_like_progress_never_changes_studio(self):
        before = self.path.read_bytes()
        self.store.write_text('{"progress": {"reviews": "PRIVATE"}}', encoding="utf-8")
        progress, status = load_progress(self.store, self.studio, self.target)
        self.assertEqual(status, "corrupt")
        self.assertFalse(progress["reviews"])
        self.assertEqual(self.path.read_bytes(), before)

        self.store.write_bytes(b" " * (MAX_BYTES + 1))
        progress, status = load_progress(self.store, self.studio, self.target)
        self.assertEqual(status, "corrupt")
        self.assertFalse(progress["reviews"])
        self.assertEqual(self.path.read_bytes(), before)

    def test_evidence_summary_excludes_identity_and_is_repeatable(self):
        evidence = self.evidence()
        first = summarize_evidence([evidence])
        second = summarize_evidence([evidence])
        self.assertEqual(first, second)
        self.assertEqual(first[0]["reads_ok"], 1)
        self.assertEqual(first[0]["reads_total"], 2)
        self.assertEqual(first[0]["captured_utc"], "2026-12-26T01:02:03Z")
        text = json.dumps(first)
        self.assertNotIn(evidence.serial, text)
        self.assertNotIn("Private", text)

    def test_crosswalk_is_complete_but_keeps_results_independent(self):
        rows = crosswalk()
        self.assertEqual(len(rows), 22)
        self.assertEqual([row["field"] for row in rows], [row[0] for row in FIELD_CHECKS])
        self.assertEqual(len({row["field"] for row in rows}), 22)
        self.assertTrue(all(row["bench"] for row in rows))
        self.assertTrue(all("independent" in row["relationship"] for row in rows))

    def test_export_requires_current_complete_review_and_recovery(self):
        for state, message in (
            (self.progress, "every Studio stage"),
            (dict(self.progress, reviews={s.key: "reviewed" for s in STAGES}), "recovery"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                build_bundle(self.studio, self.target, state)
        complete = self.complete()
        complete["digest"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "changed"):
            build_bundle(self.studio, self.target, complete)
        complete["digest"] = workflow_digest(self.studio, self.target)
        report = build_bundle(self.studio, self.target, complete)
        unsigned = dict(report)
        self.assertEqual(unsigned.pop("checksum"), _checksum(unsigned))
        self.assertEqual(set(report["scope"].values()) & {"NOT RUN"}, {"NOT RUN"})
        self.assertEqual(report["scope"]["hardware"], "NOT RUN")
        self.assertEqual(report["scope"]["acoustics"], "NOT RUN")
        self.assertEqual(report["target"]["models"], ["A7V"])

    def test_json_and_printable_html_are_exclusive_and_private(self):
        report = build_bundle(self.studio, self.target, self.complete())
        output = self.root / "bundle.json"
        printable = self.root / "bundle.html"
        save_bundle(output, report)
        save_bundle(printable, report, html=True)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8")), report)
        self.assertEqual(printable.read_text(encoding="utf-8").strip(), bundle_html(report))
        combined = output.read_text(encoding="utf-8") + printable.read_text(encoding="utf-8")
        for private in (
            "Private control room",
            "PRIVATE-SERIAL",
            str(self.root),
            self.target,
            self.studio.rooms[0].pairs[0].id,
        ):
            self.assertNotIn(private, combined)
        self.assertIn("Hardware, acoustics, microphone, playback and phone: NOT RUN", combined)
        with self.assertRaisesRegex(ValueError, "new filename"):
            save_bundle(output, report)

    def test_changed_topology_invalidates_progress_without_mutating_it(self):
        save_progress(self.store, self.complete())
        original = self.store.read_bytes()
        self.studio.duplicate(self.studio.rooms[1].id, "Another private room")
        loaded, status = load_progress(self.store, self.studio, self.target)
        self.assertEqual(status, "stale")
        self.assertFalse(loaded["reviews"] or loaded["recovery_verified"])
        self.assertEqual(self.store.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
