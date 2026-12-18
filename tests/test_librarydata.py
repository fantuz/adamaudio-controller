"""Synthetic project library files. No links to a controller, timeline or capture service."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

from adamcontroller import backup, balance, bassio, placement, presets, project, survey
from adamcontroller.backplate import demo_defaults
from adamcontroller.bass import Layout, Sub
from adamcontroller.librarydata import calibration, compare, inspect_file, overlay, public_summary
from adamcontroller.projects import Project
from adamcontroller.scenes import capture
from adamcontroller.studio import Studio
from adamcontroller.timeline import Cue, Timeline


def take(**changes):
    return (
        dict(
            mode="Guided",
            side="Left",
            zone="Seat",
            stage="Before",
            origin="Demo",
            processing="off",
            rate=48000,
            drift=30,
            snr=42,
            peak=-20,
            step_error=None,
            warnings=[],
            levels=[-1.0] * len(survey.BANDS),
            spread=[0.0] * len(survey.BANDS),
        )
        | changes
    )


class LibraryDataTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.a = self.root / "before.json"
        self.b = self.root / "after.json"
        self.enterContext(patch("socket.socket", side_effect=AssertionError("Network access")))
        self.enterContext(patch.object(Timeline, "__init__", side_effect=AssertionError("Cue")))

    def test_studio_matches_ids_across_room_reordering(self):
        obj = Project(Studio())
        a, b = [r.pairs[0] for r in obj.studio.rooms if r.pairs[0].model == "A7V"]
        obj.save(self.a)
        obj.studio.rooms.reverse()
        obj.save(self.b)
        self.assertFalse(compare(self.a, self.b))
        obj.studio.apply(b.id, "step", -1)
        obj.save(self.b)
        changes = compare(self.a, self.b)
        self.assertTrue(changes)
        self.assertTrue(all(b.id in row.section and a.id not in row.section for row in changes))
        self.assertIn("Secondary studio", changes[0].section)
        self.assertEqual(
            [(r.field, r.before, r.after) for r in changes if r.field.endswith("(dB)")],
            [("Left (dB)", "-9.0", "-9.5"), ("Right (dB)", "-8.5", "-9.0")],
        )
        self.assertIn("Undo history", [r.field for r in changes])
        self.assertTrue(any("pair settings" in r.detail for r in calibration([self.a, self.b])))

    def test_studio_scenes_cues_and_calibration_preserve_provenance(self):
        obj = Project(Studio())
        first = obj.studio.rooms[0].pairs[0]
        obj.save(self.a)
        saved = self.a.read_bytes()
        scene = capture(obj.studio, first.id, "Private scene")
        obj.add(scene)
        obj.set_cues((Cue(0, scene.id),))
        obj.record_calibration(
            first.id, balance.analyze(balance.example(), balance.example_after())
        )
        obj.save(self.b)
        info = inspect_file(self.b)
        self.assertEqual(info.kind, "Studio")
        self.assertIn("A7V", info.models)
        rows = calibration([self.b])
        self.assertEqual(
            [r.stage for r in rows], ["Simulated", "Predicted", "Simulated · follow-up"]
        )
        for gap, row in zip((1.5, 0.5, 0.4), rows, strict=True):
            self.assertIn(f"{gap} dB", row.detail)
        changes = compare(self.a, self.b)
        self.assertTrue(
            any(r.section == "Cue at 0 s" and r.after == "Private scene" for r in changes)
        )
        self.assertTrue(any("Calibration 1" in r.section for r in changes))
        self.assertEqual(self.a.read_bytes(), saved)
        self.assertEqual(obj.document(), Project.load(self.b).document())
        report = json.dumps(public_summary(self.b))
        for private in ("Private scene", scene.id, first.id, obj.studio.rooms[0].name):
            self.assertNotIn(private, report)

    def test_new_room_and_group_membership(self):
        s = Studio()
        s.save(self.a)
        room = s.add_room("Version B", ["A4V"])
        s.add_group("New group", [room.pairs[0].id])
        s.save(self.b)
        changes = compare(self.a, self.b)
        self.assertTrue(any(r.field == "Name" and r.after == "Version B" for r in changes))
        self.assertTrue(any(r.field == "Pairs" and r.after == room.pairs[0].id for r in changes))
        self.assertTrue(
            any(
                r.field == "Model" and r.before == "A4V" and r.after == "—"
                for r in compare(self.b, self.a)
            )
        )

    def test_bass_review_marks_context_changes_and_keeps_named_choices_private(self):
        initial = Layout(subs=(Sub(model="Sub8 PRO"),))
        work = bassio.Workspace(initial)
        work.pin("Private baseline")
        bassio.save(self.a, work)
        room = replace(initial.room, height=3, seat_x=1.8, front=0.6)
        work.change(replace(initial, room=room, lp_hz=120, subs=(Sub(delay=0.75),)))
        bassio.save(self.b, work)
        info = inspect_file(self.b)
        self.assertEqual(info.kind, "Bass")
        self.assertIn("Sub8 PRO", info.models)
        self.assertNotIn("Private", json.dumps(public_summary(self.b)))
        levels_a, levels_b = overlay(self.a, self.b)
        self.assertEqual(len(levels_a), 37)
        self.assertNotEqual(levels_a, levels_b)
        fields = {r.field: r for r in compare(self.a, self.b)}
        self.assertEqual(fields["Delay (ms)"].after, "0.75")
        self.assertEqual(fields["Low-pass (Hz)"].after, "120")
        self.assertIn("Worst seat (dB RMS)", fields)
        log = calibration([self.a, self.b])
        self.assertEqual(log[-1].stage, "Predicted")
        changed = next(r for r in log if r.stage == "Review")
        self.assertIn("stale", changed.warning)
        for name in ("room geometry", "speaker placement", "crossover", "listening position"):
            self.assertIn(name, changed.detail)

    def test_legacy_layout_and_unavailable_score(self):
        plan = placement.Plan(seat_x=0.1)
        placement.save_plan(self.a, plan)
        self.assertEqual(inspect_file(self.a).kind, "Bass")
        self.assertIn("outside", calibration([self.a])[-1].warning)
        self.assertEqual(compare(self.a, self.a), [])

    def test_eq_versions_detect_curve_shape_with_constant_extrema(self):
        a, b = project.example()
        a = replace(a, name="Confidential", tag="Private")
        settings = project.Settings()
        self.a.write_text(project.project_text([a, b], settings))
        # Change one interior sample without changing the minimum or maximum.
        data = a.db.copy()
        data[120], data[121] = data[121], data[120]
        self.b.write_text(project.project_text([replace(a, db=data), b], settings))
        rows = compare(self.a, self.b)
        self.assertEqual([r.field for r in rows], ["Level (dB)"])
        self.assertNotEqual(rows[0].before, rows[0].after)
        self.assertEqual(len(overlay(self.a, self.b)[0]), 37)
        self.assertEqual(inspect_file(self.a).kind, "EQ")
        self.assertNotIn("Confidential", json.dumps(public_summary(self.a)))
        log = calibration([self.a])
        self.assertEqual([o.stage for o in log], ["Simulated · Before", "Predicted"])
        self.assertIn("RMS", log[1].detail)

    def test_eq_unmatched_or_flagged_input_withholds_overlay(self):
        a, b = project.example()
        self.a.write_text(project.project_text([a], project.Settings()))
        for change in [
            dict(side="Right"),
            dict(simulated=False),
            dict(corrected=True),
            dict(position="Other"),
            dict(warnings=("Repeat",)),
        ]:
            self.b.write_text(project.project_text([replace(b, **change)], project.Settings()))
            self.assertEqual(overlay(self.a, self.b), ((), ()))
        self.assertEqual(calibration([self.b])[-1].stage, "Withheld")

    def test_survey_distinct_recorded_and_demo_sources(self):
        survey.save(self.a, [take()])
        survey.save(self.b, [take(origin="File")])
        self.assertEqual(inspect_file(self.a).kind, "Survey")
        self.assertEqual(len(overlay(self.a, self.a)[0]), len(survey.BANDS))
        self.assertEqual(overlay(self.a, self.b), ((), ()))
        rows = calibration([self.a, self.b])
        self.assertEqual([r.stage for r in rows], ["Simulated", "Review", "Measured · imported"])
        self.assertIn("Indicative", rows[0].detail)
        self.assertEqual(compare(self.a, self.b)[0].field, "Source")
        blocked = self.root / "blocked.json"
        survey.save(blocked, [take(), take(stage="After")])
        self.assertIn("Withheld", calibration([blocked])[0].detail)
        self.assertEqual(overlay(self.a, blocked), ((), ()))

    def test_presets_half_steps_units_and_unknown_trim(self):
        side = dict(
            demo_defaults(), model="A7V", voicing="Ext", level=None, input="XLR", mute=False
        )
        a = presets.Preset("My private name", (side, side.copy()))
        b = a.copy()
        b.sides[0].update(level=-3, treble=1, delay=3)
        presets.save_preset(self.a, a)
        presets.save_preset(self.b, b)
        self.assertEqual(inspect_file(self.a).kind, "Preset")
        self.assertNotIn(a.name, json.dumps(public_summary(self.a)))
        fields = {r.field: r for r in compare(self.a, self.b)}
        self.assertEqual(fields["Ext trim (dB)"].before, "Unavailable")
        self.assertEqual(fields["Ext trim (dB)"].after, "-1.5")
        self.assertEqual(fields["Treble (dB)"].after, "1.5")
        self.assertEqual(fields["Delay (ms)"].after, "0.3")
        self.assertTrue(all(r.section == "Left" for r in fields.values()))
        self.assertIn("stale", calibration([self.a, self.b])[1].warning)

    def test_panel_led_changes_do_not_mark_calibration_stale(self):
        backup.save_backup(self.a, demo_defaults(), model="A44H")
        backup.save_backup(self.b, dict(demo_defaults(), brightness=40), model="A44H")
        self.assertEqual(inspect_file(self.a).models, ("A44H",))
        self.assertEqual(compare(self.a, self.b)[0].field, "Front brightness")
        self.assertFalse(any(r.stage == "Review" for r in calibration([self.a, self.b])))

    def test_mismatch_limits_bad_input_and_duplicate_fields(self):
        backup.save_backup(self.a, demo_defaults())
        survey.save(self.b, [take()])
        with self.assertRaisesRegex(ValueError, "same kind"):
            compare(self.a, self.b)
        with self.assertRaisesRegex(ValueError, "64 files"):
            calibration([self.a] * 65)
        with patch("adamcontroller.librarydata._size", return_value=project.MAX_BYTES):
            with self.assertRaisesRegex(ValueError, "128 MiB"):
                calibration([self.a] * 3)
        with patch("adamcontroller.librarydata._size", return_value=project.MAX_BYTES + 1):
            with self.assertRaisesRegex(ValueError, "48 MiB"):
                inspect_file(self.a)
        with self.assertRaisesRegex(ValueError, "regular file"):
            inspect_file(self.root)
        original = self.a.read_bytes()
        broken = original.replace(b'"brightness": 128', b'"brightness": 111')
        self.assertNotEqual(broken, original)
        for raw in [broken, b"[]", b"{}", b"{", b"\xff", b'{"format":"a","format":"b"}']:
            self.a.write_bytes(raw)
            with self.assertRaises(ValueError):
                inspect_file(self.a)
            with self.assertRaises(ValueError):
                public_summary(self.a)

    def test_full_frequency_span_required_for_eq_thumbnail(self):
        c = project.example()[0]
        c = replace(c, hz=np.array([40.0, 100.0]), db=np.zeros(2))
        self.a.write_text(project.project_text([c], project.Settings()))
        self.assertEqual(inspect_file(self.a).thumbnail, ())
        self.assertEqual(overlay(self.a, self.a), ((), ()))
