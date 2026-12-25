"""Recovery checkpoints never replace a named survey or erase the last good revision."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adamcontroller import survey, surveydraft, surveyio
from tests.test_surveyinsights import take


class SurveyDraft(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "local.adamdraft"
        self.draft = surveydraft.Draft(self.path)
        self.task = surveyio.target("Guided", "Right", stage="After")

    def test_round_trip_is_bounded_and_detached(self):
        rows = [take(i, origin="Phone") for i in range(survey.MAX_ROWS)]
        self.draft.save(rows, self.task, True)
        state = surveydraft.recover(self.path)
        self.assertEqual((state.rows, state.target, state.changed), (rows, self.task, True))
        self.assertNotIn("samples", self.path.read_text())
        rows[0]["levels"][0] = 30
        self.assertNotEqual(state.rows, rows)
        self.draft.save([], self.task, False)
        state = surveydraft.recover(self.path)
        self.assertFalse(state.rows or state.changed)

    def test_failed_stage_and_commit_preserve_previous_checkpoint(self):
        self.draft.save([take()], self.task, False)
        saved = self.path.read_bytes()
        for method in ("fsync", "replace"):
            with (
                self.subTest(method=method),
                patch("adamcontroller.surveydraft.os." + method, side_effect=OSError),
                self.assertRaises(ValueError),
            ):
                self.draft.save([take(1)], self.task, False)
            self.assertEqual(self.path.read_bytes(), saved)
            self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.draft.save([take(1)], self.task, False)
        self.assertNotEqual(self.path.read_bytes(), saved)

    def test_different_writer_and_existing_files_are_protected(self):
        self.draft.save([take()], self.task, False)
        other = surveydraft.Draft(self.path)
        with self.assertRaises(ValueError):
            other.save([], self.task, False)
        self.path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.draft.save([], self.task, False)
        self.assertEqual(self.path.read_bytes(), b"changed")
        for name in ("//invalid/share/file.adamdraft", self.path.with_suffix(".json")):
            with self.assertRaises(ValueError):
                surveydraft.Draft(name).save([], self.task, False)

    def test_invalid_drafts_rejected_even_with_recalculated_checksum(self):
        self.draft.save([take()], self.task, False)
        data = self.path.read_bytes()
        for modified in (
            data.replace(b"Guided", b"Wrong"),
            data[:-1],
            b'{"schema":1,' + data[1:],
            b"x" * (survey.MAX_BYTES + 1),
        ):
            self.path.write_bytes(modified)
            with self.assertRaises(ValueError):
                surveydraft.recover(self.path)
        for fields in (
            {"schema": True},
            {"rows": [take(replaced_by=1)]},
            {"target": dict(self.task, zone="Unknown")},
            {"changed": 0},
            {"address": "private"},
        ):
            obj = dict(json.loads(data), **fields)
            del obj["checksum"]
            obj["checksum"] = survey._checksum(obj)
            self.path.write_text(json.dumps(obj))
            with self.assertRaises(ValueError):
                surveydraft.recover(self.path)
