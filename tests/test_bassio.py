"""Workspace history, recovery, reports and CLI agreement without equipment."""

import csv
import hashlib
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import asdict, replace
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np

from adamcontroller import bassio
from adamcontroller.bass import Layout, Sub, from_plan, response
from adamcontroller.bassopt import PRIORITIES, SEATS, score
from adamcontroller.cli import main
from adamcontroller.placement import FREQUENCIES, Plan, save_plan


def _reseal(rows):
    """Simulate structurally invalid plans with a valid digest."""
    payload = {"format": bassio.FORMAT, "layouts": rows}
    body = json.dumps(payload, sort_keys=True, allow_nan=False).encode()
    payload["sha256"] = hashlib.sha256(body).hexdigest()
    return json.dumps(payload).encode()


class BassFiles(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "bass.json"
        self.draft = self.root / "settings" / "draft.json"
        self.enterContext(patch.object(bassio, "_draft", return_value=self.draft))
        for target in ("socket.socket", "adamcontroller.audioio.audio_api"):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        self.stereo = Layout()
        self.single = Layout(subs=(Sub(model="Sub8 PRO"),))
        self.dual = Layout(subs=(Sub(gain=-6), Sub(x=3, gain=-6)), shared=True)
        self.work = bassio.Workspace(self.stereo)

    def test_history_tracks_all_changes_and_branches_after_undo(self):
        w = self.work
        self.assertFalse(w.can_undo or w.can_redo)
        w.change(self.stereo)
        self.assertFalse(w.can_undo)
        w.pin("  Original  ")
        w.change(self.dual)
        w.pin("Two")
        w.recall("Original")
        self.assertEqual(w.current, self.stereo)
        w.undo()
        self.assertEqual(w.current, self.dual)
        w.remove("Original")
        self.assertFalse(w.can_redo)
        self.assertNotIn("Original", w.plans)
        w.undo()
        self.assertEqual(list(w.plans), ["Original", "Two"])
        w.redo()
        self.assertEqual(dict(w.plans), {"Two": self.dual})
        with self.assertRaises(TypeError):
            w.plans["Three"] = self.single

    def test_history_capacity(self):
        for i in range(70):
            self.work.change(replace(self.stereo, hp_hz=40 + i))
        for _ in range(64):
            self.assertTrue(self.work.can_undo)
            self.work.undo()
        self.assertFalse(self.work.can_undo)
        self.assertEqual(self.work.current.hp_hz, 45)
        for _ in range(64):
            self.work.redo()
        self.assertEqual(self.work.current.hp_hz, 109)
        self.assertFalse(self.work.can_redo)

    def test_rejected_names_and_layouts_do_not_change_history(self):
        w = bassio.Workspace(self.single, {"Desk": self.stereo})
        for name in (
            "",
            " ",
            "Desk",
            " desk ",
            "CURRENT",
            "x" * 41,
            "A\nB",
            "@calc",
            " =1",
            "-7",
            "+3",
            None,
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                w.pin(name)
        for action, value in ((w.change, Plan()), (w.remove, "unknown"), (w.recall, "unknown")):
            with self.assertRaises(ValueError):
                action(value)
        self.assertEqual(list(w.items()), [("Current", self.single), ("Desk", self.stereo)])
        self.assertFalse(w.can_undo)

    def test_eight_plans_round_trip_in_order_without_undo_history(self):
        for i in range(8):
            self.work.change(replace(self.dual, hp_hz=55 + i))
            self.work.pin(f"Room {8 - i}")
        before = self.work.items()
        with self.assertRaises(ValueError):
            self.work.pin("Ninth")
        self.assertEqual(self.work.items(), before)
        bassio.save(self.file, self.work)
        other = bassio.load(self.file)
        self.assertEqual(other.items(), before)
        self.assertFalse(other.can_undo or other.can_redo)
        self.assertEqual(set(json.loads(self.file.read_bytes())), {"format", "layouts", "sha256"})

    def test_reject_damaged_oversize_and_repeated_fields(self):
        bassio.save(self.file, self.work)
        obj = json.loads(self.file.read_bytes())
        obj["layouts"][0]["layout"]["room"]["width"] = 12
        for data in (
            json.dumps(obj).encode(),
            b'{"layouts": [], "layouts": []}',
            b"\xff",
            b"[",
            b"[" * 2000,
            b" " * (bassio.MAX_BYTES + 1),
        ):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                self.file.write_bytes(data)
                bassio.load(self.file)

    def test_semantic_validation_even_with_correct_checksum(self):
        reference = {"name": "Current", "layout": asdict(self.dual)}
        alternative = {"name": "Other", "layout": asdict(self.single)}
        bad_link = deepcopy(reference)
        bad_link["layout"]["subs"][1]["delay"] = 4
        bad_room = deepcopy(reference)
        bad_room["layout"]["room"]["seat_y"] = -1
        for rows in (
            [],
            [alternative],
            [reference, reference],
            [reference, alternative, dict(alternative, name="OTHER")],
            [reference, dict(alternative, name="=1")],
            [bad_link],
            [bad_room],
            [dict(reference, file="unexpected")],
            [dict(reference, layout=dict(reference["layout"], active=True))],
            [dict(reference, layout=dict(reference["layout"], subs=[asdict(Sub())] * 3))],
            [reference] + [dict(alternative, name=f"Room {i}") for i in range(9)],
        ):
            with self.subTest(count=len(rows)), self.assertRaises(ValueError):
                self.file.write_bytes(_reseal(rows))
                bassio.load(self.file)

    def test_legacy_room_plan_import_is_passive(self):
        old = Plan(sub=True, sub_gain=-4.5, crossover=97, delay=4.75, invert=True)
        save_plan(self.file, old)
        previous = self.file.read_bytes()
        imported = bassio.load(self.file)
        self.assertEqual(imported.current, from_plan(old))
        self.assertFalse(imported.can_undo or imported.can_redo or imported.plans)
        self.assertEqual(self.file.read_bytes(), previous)
        self.assertFalse(bassio.has_recovery())

    def test_recovery_is_separate_and_clear_is_idempotent(self):
        self.assertIsNone(bassio.recover())
        self.draft.parent.mkdir()
        with self.assertRaises(ValueError):
            bassio.save(self.draft, self.work)
        self.assertFalse(self.draft.exists())
        bassio.save(self.file, self.work)
        before = self.file.read_bytes()
        self.work.pin("Stereo")
        self.work.change(self.dual)
        bassio.autosave(self.work)
        self.assertTrue(bassio.has_recovery())
        self.assertEqual(bassio.recover().items(), self.work.items())
        self.draft.write_bytes(b"{")
        with self.assertRaises(ValueError):
            bassio.recover()
        self.assertEqual(self.draft.read_bytes(), b"{")
        bassio.clear_recovery()
        bassio.clear_recovery()
        self.assertFalse(bassio.has_recovery())
        self.assertEqual(self.file.read_bytes(), before)

    def test_failed_flush_and_replacement_keep_the_previous_recovery(self):
        bassio.autosave(self.work)
        before = self.draft.read_bytes()
        self.work.change(self.dual)
        for target in ("fsync", "replace"):
            with self.subTest(operation=target):
                with patch.object(bassio.os, target, side_effect=OSError("interruption")):
                    with self.assertRaises((OSError, ValueError)):
                        bassio.autosave(self.work)
                self.assertEqual(self.draft.read_bytes(), before)
                self.assertEqual(list(self.draft.parent.iterdir()), [self.draft])
                self.assertEqual(bassio.recover().current, self.stereo)
        bassio.autosave(self.work)
        self.assertEqual(bassio.recover().current, self.dual)

    def test_local_files_only_and_no_overwrite(self):
        for extension in (".json", ".html", ".csv"):
            path = self.file.with_suffix(extension)
            path.write_bytes(b"original")
            with self.assertRaises((FileExistsError, ValueError)):
                bassio.export(path, self.work)
            self.assertEqual(path.read_bytes(), b"original")
        with self.assertRaises(ValueError):
            bassio.export(self.root / "wrong.bin", self.work)
        with patch.object(Path, "open", side_effect=AssertionError("unexpected I/O")) as opened:
            for path in ("//server/share/room.json", self.root / "file:stream.json"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    bassio.load(path)
                with self.assertRaises(ValueError):
                    bassio.save(path, self.work)
            opened.assert_not_called()

    def test_ranked_reports_and_missing_seat_warning(self):
        near_wall = Layout(room=Plan(seat_x=0.15))
        w = bassio.Workspace(
            self.single, {"Pair": self.stereo, "Edge": near_wall, "Both": self.dual}
        )
        for priority in PRIORITIES:
            ranked = bassio.comparison(w, priority)
            self.assertEqual(ranked[-1][:3], ("Edge", near_wall, None))
            self.assertTrue(ranked[-1][3])
            valid = [r[2].value for r in ranked[:-1]]
            self.assertEqual(valid, sorted(valid))
            report = bassio.report(w, priority)
            self.assertEqual(tuple(report["seats"]), SEATS)
            self.assertEqual(report["priority"], priority)
            self.assertIn("Simulation", report["scope"])
            self.assertEqual(len(report["plans"]), 4)
            for item in report["plans"]:
                plan = dict(w.items())[item["name"]]
                predicted = response(plan)
                np.testing.assert_allclose(item["level_db"], predicted.db)
                np.testing.assert_allclose(item["cancellation_db"], predicted.loss)
                if plan == near_wall:
                    self.assertIsNone(item["metrics"])
                    self.assertTrue(item["warning"])
                else:
                    self.assertEqual(item["metrics"]["value"], score(plan, priority).value)
            json.dumps(report, allow_nan=False)

    def test_html_escaping_csv_branch_parity_and_workspace_json(self):
        label = '<b>Desk, "A"</b>'
        w = bassio.Workspace(self.dual, {label: self.stereo})
        for ext in (".json", ".html", ".csv"):
            bassio.export(self.file.with_suffix(ext), w)
        self.assertEqual(bassio.load(self.file).items(), w.items())
        html = self.file.with_suffix(".html").read_text(encoding="utf-8")
        self.assertIn("&lt;b&gt;", html)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn(label, html)
        self.assertNotIn("<script", html)
        self.assertNotIn(str(self.root), html)
        for seat in SEATS:
            self.assertIn(seat, html)
        self.assertIn(f"{score(self.dual).value:.2f}", html)
        with self.file.with_suffix(".csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 2 * len(FREQUENCIES))
        for name, plan in w.items():
            section = [r for r in rows if r["plan"] == name]
            result = response(plan)
            np.testing.assert_allclose([float(r["hz"]) for r in section], result.hz)
            np.testing.assert_allclose([float(r["total_db"]) for r in section], result.db)
            self.assertEqual(float(section[0]["score"]), score(plan).value)
            self.assertEqual(section[0]["system"], f"2.{len(plan.subs)}")
            self.assertEqual(bool(section[0]["sub_b_db"]), len(plan.subs) == 2)

    def invoke(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["bass", *map(str, args), "--json"])
        self.assertEqual(code, expected, err.getvalue())
        if expected:
            self.assertTrue(err.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return None
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def test_cli_new_example_round_trip_and_exports(self):
        data = self.invoke("--example", "2.2", "--output", self.file)
        w = bassio.load(self.file)
        self.assertEqual(len(w.current.subs), 2)
        self.assertFalse(w.current.shared)
        self.assertEqual(data, json.loads(json.dumps(bassio.report(w))))
        original = self.file.read_bytes()
        csvfile = self.file.with_suffix(".csv")
        other = self.invoke(
            "--session", self.file, "--output", csvfile, "--priority", PRIORITIES[2]
        )
        self.assertEqual(other, json.loads(json.dumps(bassio.report(w, PRIORITIES[2]))))
        self.assertTrue(csvfile.is_file())
        self.invoke("--session", self.file, "--output", self.file, expected=2)
        self.assertEqual(self.file.read_bytes(), original)
        self.assertFalse(bassio.has_recovery())

    def test_cli_optimise_keeps_baseline_and_can_change_placement(self):
        data = self.invoke("--example", "2.0", "--optimise", "--move", "--output", self.file)
        w = bassio.load(self.file)
        self.assertIn("Starting layout", w.plans)
        self.assertFalse(w.current.subs)
        self.assertLessEqual(score(w.current).value, score(w.plans["Starting layout"]).value)
        self.assertEqual(data, json.loads(json.dumps(bassio.report(w))))
        self.assertFalse(bassio.has_recovery())

    def test_cli_reoptimise_preserves_previous_start_and_rejects_full_workspace(self):
        w = bassio.Workspace(self.stereo, {"Starting layout": self.single})
        bassio.save(self.file, w)
        output = self.root / "revised.json"
        self.invoke("--session", self.file, "--optimise", "--output", output)
        revised = bassio.load(output)
        self.assertEqual(revised.plans["Starting layout"], self.single)
        self.assertEqual(revised.plans["Starting layout 2"], self.stereo)
        for i in range(6):
            revised.pin(f"Desk {i}")
        full = self.root / "full.json"
        bassio.save(full, revised)
        before = full.read_bytes()
        self.invoke("--session", full, "--optimise", expected=2)
        self.invoke("--session", full, "--move", expected=2)
        self.assertEqual(full.read_bytes(), before)
