"""From a stereo trace to a recovered, portable Studio project, entirely offline."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np

from adamcontroller import __version__
from adamcontroller.acoustics import analyze, simulate
from adamcontroller.cli import main
from adamcontroller.matchplan import apply_plan, build_plan, reference
from adamcontroller.projects import Project
from adamcontroller.response import Curve, rew_text
from adamcontroller.roomreport import Take
from adamcontroller.roomsession import pack_take, session_bytes
from adamcontroller.scenes import Comparison
from adamcontroller.studio import PAIR_MODELS, Studio
from adamcontroller.workflow import demo_match, rehearse, save_project, save_report


class Workflow(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = self.root / "private-project.json"

    def cli(self, *args, rc=0):
        with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
            code = main(["match", *map(str, args)])
        self.assertEqual(code, rc, stderr.getvalue())
        if rc:
            self.assertEqual(stdout.getvalue(), "")
            self.assertNotIn(str(self.root), stderr.getvalue())
            return stderr.getvalue()
        self.assertEqual(stderr.getvalue(), "")
        return stdout.getvalue()

    def files(self, gap, suffix="before"):
        hz = np.geomspace(20, 20000, 801)
        paths = []
        for side, db in (("Left", gap), ("Right", 0.0)):
            path = self.root / f"private-{side}-{suffix}.txt"
            curve = Curve(
                "Private label", hz, np.full_like(hz, 70 + db), side=side, position="Private seat"
            )
            path.write_text(rew_text(curve), encoding="utf-8")
            paths.append(path)
        return paths

    def test_all_models_both_paths_match_cli_without_devices(self):
        for name in (
            "socket.socket",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.Speaker",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.enterContext(patch.dict(os.environ, ADAM_CONTROLLER_TOKEN="private-invalid"))
        for model in PAIR_MODELS:
            for interrupt in (True, False):
                with self.subTest(model=model, interrupt=interrupt):
                    args = ["--model", model, "--json"]
                    if interrupt:
                        args.append("--interrupt")
                    observed = json.loads(self.cli(*args))
                    self.assertEqual(observed, demo_match(model=model, interrupt=interrupt))
                    self.assertEqual(observed["version"], __version__)
                    self.assertEqual(observed["target"]["model"], model)
                    self.assertEqual(observed["status"], "recovered" if interrupt else "verified")
                    self.assertTrue(observed["cycle"]["restored"])
                    self.assertEqual(observed["target"]["cut_db"], {"left": -1.5, "right": 0.0})
                    self.assertIsNone(observed["measurement"]["actual_db"])
        self.assertFalse(list(self.root.iterdir()))

    def test_report_is_repeatable_and_does_not_identify_a_room(self):
        studio = Studio()
        studio.rename(studio.rooms[0].id, "Private room")
        pair = studio.rooms[0].pairs[0]
        first = rehearse(studio, build_plan(studio, pair.id, reference()))
        self.assertEqual(first, json.loads(self.cli("--json")))
        path = self.root / "report.json"
        save_report(first, path)
        raw = path.read_text(encoding="utf-8")
        self.assertEqual(first, json.loads(raw))
        for name in ("Private room", pair.id, studio.rooms[0].id, "token", "_review"):
            self.assertNotIn(name, raw)
        with self.assertRaises(ValueError):
            save_report({"other": True}, path)
        self.assertEqual(path.read_text(encoding="utf-8"), raw)

    def test_from_traces_to_portable_scenes_and_independent_undo(self):
        files = self.files(-1.66)
        args = [
            "--pair",
            *files,
            "--same-reference",
            "--band",
            "200-2000",
            "--project-out",
            self.output,
        ]
        report = json.loads(self.cli(*args, "--json"))
        self.assertEqual(report["measurement"]["band_hz"], [200, 2000])
        self.assertEqual(report["target"]["cut_db"], {"left": 0, "right": -1.5})
        self.assertAlmostEqual(report["measurement"]["predicted_db"], -0.16, places=2)
        self.assertNotIn("private", json.dumps(report).lower())
        saved = self.output.read_bytes()
        project = Project.load(self.output)
        self.assertEqual(project.cues, ())
        a, b = project.scenes
        self.assertEqual((a.name, b.name), ("Original", "Matched"))
        target = project.studio.pair(a.target_id)
        twin = project.studio.rooms[3].pairs[0]
        self.assertEqual(target.current, a.members[0].levels)
        self.assertNotEqual(twin.id, target.id)
        comparison = Comparison(project.studio, a, b)
        comparison.switch("B")
        self.assertEqual(target.right, -20)
        self.assertEqual(twin.right, -17)
        comparison.restore()
        self.assertEqual(target.current, a.members[0].levels)
        self.assertFalse(twin.history)
        self.assertIn("new filename", self.cli(*args, rc=2))
        self.assertEqual(self.output.read_bytes(), saved)

    def test_after_measurement_is_distinct_from_prediction(self):
        args = [
            "--pair",
            *self.files(1.5),
            "--after-pair",
            *self.files(0.4, "after"),
            "--same-reference",
        ]
        report = json.loads(self.cli(*args, "--json"))
        m = report["measurement"]
        self.assertEqual((m["source"], m["after_source"]), ("files", "files"))
        self.assertEqual(m["actual_db"], 0.4)
        self.assertEqual(m["predicted_db"], 0)
        self.assertFalse(m["simulated"])
        text = self.cli(*args)
        self.assertIn("Predicted gap +0.00", text)
        self.assertIn("Follow-up gap +0.40", text)

    def test_saved_room_pair_and_follow_up(self):
        records = [
            pack_take(Take("Seat", "Ext", -36.0, False, analyze(simulate(side=s), side=s)))
            for s in ("Left", "Right")
        ]
        session = self.root / "private-session.json"
        session.write_bytes(session_bytes(records, True, 1))
        report = json.loads(
            self.cli("--session", session, "--after-session", session, "--same-reference", "--json")
        )
        m = report["measurement"]
        self.assertEqual(m["source"], "room session")
        self.assertTrue(m["simulated"])
        self.assertAlmostEqual(m["gap_db"], 2.04, delta=0.01)
        self.assertEqual(m["actual_db"], m["gap_db"])
        self.assertAlmostEqual(m["predicted_db"], 0.04, delta=0.01)
        self.assertNotIn("private", json.dumps(report).lower())

    def test_reject_risky_or_incomplete_inputs_without_output(self):
        files = self.files(1.5)
        for args in (
            ["--model", "Sub8 PRO"],
            ["--interrupt"],
            ["--pair", *files],
            ["--after-pair", *files, "--same-reference"],
            ["--session", self.root / "absent", "--same-reference"],
            ["--pair", files[0], files[0], "--same-reference"],
            ["--pair", *self.files(7, "unsafe"), "--same-reference"],
            ["--pair", *files, "--session", self.root / "absent"],
        ):
            with self.subTest(args=args):
                self.cli(*args, "--project-out", self.output, "--json", rc=2)
                self.assertFalse(self.output.exists())

    def test_no_clobber_of_inputs_or_existing_report(self):
        files = self.files(1.5)
        saved = files[0].read_bytes()
        self.cli("--pair", *files, "--same-reference", "--project-out", files[0], rc=2)
        self.assertEqual(files[0].read_bytes(), saved)
        self.cli("--project-out", self.root / "absent" / "report.json", rc=2)
        self.cli("--project-out", "//example.invalid/shared/new.json", rc=2)

    def test_failed_verification_does_not_authorize_export(self):
        for flag in ("restored", "stale_blocked", "bystanders_unchanged", "interrupted"):
            cycle = dict(
                restored=True, stale_blocked=True, bystanders_unchanged=True, interrupted=False
            )
            cycle[flag] = not cycle[flag]
            with patch("adamcontroller.workflow.run_cycle", return_value=cycle):
                self.cli("--project-out", self.output, rc=2)
                self.assertFalse(self.output.exists())

    def test_stale_export_and_undo(self):
        studio = Studio()
        p = studio.rooms[0].pairs[0]
        initial = p.current
        plan = build_plan(studio, p.id, reference())
        self.assertEqual(rehearse(studio, plan)["status"], "verified")
        apply_plan(studio, plan)
        with self.assertRaises(ValueError):
            save_project(studio, plan, self.output)
        self.assertFalse(self.output.exists())
        studio.undo(p.id)
        self.assertEqual(p.current, initial)
