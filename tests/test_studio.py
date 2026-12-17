"""Independent Demo targets, all-or-nothing level changes and durable pair undo."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from adamcontroller.presets import _checksum
from adamcontroller.studio import (
    MAX_BYTES,
    MAX_GROUPS,
    MAX_HISTORY,
    MAX_NAME,
    MAX_ROOMS,
    PAIR_MODELS,
    SUB_MODELS,
    Studio,
)


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError("Demo only")))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "studio.json"
        self.studio = Studio()
        self.group = self.studio.groups[0]
        self.first, self.second = self.studio.targets(self.group.id)

    def test_examples_distinguish_room_pair_group_and_read_only_subs(self):
        rooms = self.studio.rooms
        pairs = [p for room in rooms for p in room.pairs]
        subs = [s for room in rooms for s in room.subs]
        self.assertEqual((len(rooms), len(pairs), len(subs)), (5, 6, 3))
        self.assertEqual(set(PAIR_MODELS), {p.model for p in pairs})
        self.assertEqual(set(SUB_MODELS), set(subs))
        self.assertEqual(self.studio.targets(rooms[-1].id), tuple(rooms[-1].pairs))
        self.assertEqual(self.studio.targets(self.first.id), (self.first,))
        self.assertEqual(self.group.members, (self.first.id, self.second.id))
        for target in ("", None, "unknown", rooms[0].name, "A7V", *subs):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.studio.apply(target, "mute", True)
        self.assertFalse(any(p.history for p in pairs))
        self.studio.apply(rooms[-1].id, "mute", True)
        self.assertEqual([p.muted for p in pairs], [False] * 4 + [True, True])

    def test_duplicate_is_independent_and_rename_keeps_identity(self):
        source = self.studio.rooms[0]
        self.studio.apply(source.id, "dim", True)
        copy = self.studio.duplicate(source.id, "  Other  ")
        self.assertEqual(copy.name, "Other")
        self.assertNotEqual(source.id, copy.id)
        self.assertEqual(source.subs, copy.subs)
        other = copy.pairs[0]
        self.assertNotEqual(self.first.id, other.id)
        self.assertEqual(self.first.current, other.current)
        self.assertFalse(other.history)
        with self.assertRaises(ValueError):
            self.studio.undo(other.id)
        self.studio.rename(source.id, "Control room")
        self.studio.apply(self.group.id, "dim", False)
        self.assertFalse(self.first.dimmed)
        self.assertTrue(other.dimmed)
        with self.assertRaisesRegex(ValueError, "groups"):
            self.studio.remove(source.id)
        self.studio.remove_group(self.group.id)
        self.studio.remove(source.id)
        for target in (source.id, self.first.id, self.group.id):
            with self.assertRaises(ValueError):
                self.studio.apply(target, "mute", True)
        self.assertIs(self.studio.pair(other.id), other)
        self.assertFalse(other.muted)

    def test_invalid_room_and_duplicate_members_leave_workspace_unchanged(self):
        before = deepcopy(self.studio.rooms)
        for name in ("", "  ", "too\nlong", "mAIN studio", "x" * (MAX_NAME + 1), None):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.studio.add_room(name, ["A7V"])
        for models, subs in (
            ((), ()),
            (("A7V",) * 3, ()),
            (("Sub8 PRO",), ()),
            (("Unknown",), ()),
            (("A7V",), ("Sub10 PRO",) * 3),
            (("A7V",), ("A8H",)),
            ("A7V", ()),
        ):
            with self.subTest(models=models, subs=subs), self.assertRaises(ValueError):
                self.studio.add_room("Bad", models, subs)
        for members in (
            [],
            (self.group.id,),
            (self.studio.rooms[0].id,),
            (self.first.id,) * 2,
            ("abc", self.first.id),
            self.first.id,
            ([],),
        ):
            with self.subTest(members=members), self.assertRaises(ValueError):
                self.studio.add_group("Bad", members)
        self.assertEqual(self.studio.rooms, before)
        self.assertEqual(self.studio.groups, [self.group])

    def test_thousand_group_operations_never_touch_an_unselected_pair(self):
        pairs = [p for room in self.studio.rooms for p in room.pairs]
        selected = pairs[::2]
        unchanged = deepcopy(pairs[1::2])
        group = self.studio.add_group("Three rooms", [p.id for p in selected])
        self.studio.configure(selected[1].id, -30, -32, -6)
        self.studio.configure(selected[2].id, -12, -12, -1)
        original = [p.current for p in selected]
        cycle = (
            ("step", -1),
            ("step", 1),
            ("mute", True),
            ("mute", False),
            ("dim", True),
            ("dim", False),
            ("step", 1),
            ("step", -1),
        )
        for i in range(1000):
            changed = self.studio.apply(group.id, *cycle[i % len(cycle)])
            self.assertEqual(changed, tuple(selected))
            self.assertEqual(pairs[1::2], unchanged)
            delta = selected[0].left - original[0].left
            for pair, start in zip(selected, original):
                self.assertEqual((pair.left - start.left, pair.right - start.right), (delta, delta))
                self.assertEqual(pair.muted, i % len(cycle) == 2)
                self.assertEqual(pair.dimmed, i % len(cycle) == 4)
        self.assertEqual([p.current for p in selected], original)
        self.assertTrue(all(len(p.history) == MAX_HISTORY for p in selected))

    def test_preflight_blocks_all_when_last_pair_would_exceed_a_limit(self):
        for left, right, ceiling, action, value in (
            (-20, -19, -19, "step", 1),
            (-39, -40, 0, "step", -1),
            (-40, -36, 0, "dim", True),
        ):
            self.studio.configure(self.second.id, left, right, ceiling)
            before = deepcopy(self.studio.rooms)
            with self.subTest(action=action, value=value), self.assertRaises(ValueError):
                self.studio.apply(self.group.id, action, value)
            self.assertEqual(self.studio.rooms, before)

    def test_action_and_level_validation(self):
        before = deepcopy(self.studio.rooms)
        for action, value in (
            ("step", True),
            ("step", 1.0),
            ("step", 2),
            ("step", 0),
            ("mute", 1),
            ("dim", None),
            ("gain", -1),
        ):
            with self.subTest(action=action, value=value), self.assertRaises(ValueError):
                self.studio.apply(self.group.id, action, value)
        for levels in ((True, 0, 1), (0.0, 0, 1), (-41, 0, 0), (-1, 1, 0), (0, 0, 13)):
            with self.subTest(levels=levels), self.assertRaises(ValueError):
                self.studio.configure(self.first.id, *levels)
        self.assertEqual(self.studio.rooms, before)

    def test_dim_never_restores_stale_values_or_recovers_another_pairs_levels(self):
        self.studio.apply(self.group.id, "dim", True)
        self.assertEqual((self.first.left, self.first.right), (-40, -39))
        self.studio.apply(self.group.id, "dim", True)
        self.assertEqual(len(self.first.history), 1)
        self.studio.apply(self.first.id, "step", 1)
        self.studio.configure(self.second.id, -30, -32, -30)
        self.studio.apply(self.group.id, "dim", False)
        self.assertEqual((self.first.left, self.first.right), (-39, -38))
        self.assertEqual((self.second.left, self.second.right), (-30, -32))
        self.assertFalse(self.first.dimmed or self.second.dimmed)
        self.studio.apply(self.group.id, "dim", True)
        self.studio.apply(self.first.id, "mute", True)
        self.studio.apply(self.first.id, "dim", False)
        self.assertTrue(self.first.muted and self.second.dimmed)
        self.assertEqual((self.first.left, self.first.right), (-39, -38))

    def test_interrupted_save_preserves_previous_file_and_identical_model_undo(self):
        other = self.studio.rooms[3].pairs[0]
        self.assertEqual(self.first.model, other.model)
        self.studio.configure(other.id, -20, -22, -16)
        self.studio.apply(other.id, "dim", True)
        self.studio.apply(self.first.id, "step", -1)
        self.studio.save(self.path)
        saved = deepcopy(self.studio.rooms)
        self.studio.apply(self.first.id, "mute", True)
        with patch("adamcontroller.presets.os.replace", side_effect=OSError("interrupt")):
            with self.assertRaises(ValueError):
                self.studio.save(self.path)
        self.assertEqual(list(self.root.iterdir()), [self.path])
        restored = Studio.load(self.path)
        self.assertEqual(restored.rooms, saved)
        self.assertEqual(restored.groups, self.studio.groups)
        restored.undo(self.first.id)
        self.assertEqual(restored.pair(self.first.id).left, -18)
        self.assertEqual(restored.pair(other.id), other)
        restored.undo(other.id)
        self.assertEqual(restored.pair(other.id).right, -22)
        self.assertEqual(restored.pair(self.first.id).right, -17)
        with self.assertRaises(ValueError):
            restored.undo(self.first.id)

    def test_rejects_corruption_duplicate_ids_and_unsafe_content_even_with_checksum(self):
        self.studio.apply(self.first.id, "dim", True)
        self.studio.save(self.path)
        source = json.loads(self.path.read_bytes())
        source.pop("sha256")
        for mutate in (
            lambda d, p, g: d.update(schema=True),
            lambda d, p, g: p.update(model="Unknown"),
            lambda d, p, g: p.update(id=d["rooms"][1]["pairs"][0]["id"]),
            lambda d, p, g: p.update(address="127.0.0.1"),
            lambda d, p, g: p["current"].update(restore=500),
            lambda d, p, g: p["current"].update(muted=0),
            lambda d, p, g: p["checkpoints"][0]["before"].update(right=4),
            lambda d, p, g: p["checkpoints"][0].update(action="run"),
            lambda d, p, g: g.update(id=p["id"]),
            lambda d, p, g: g.update(members=[p["id"], p["id"]]),
            lambda d, p, g: g.update(members=["0" * 32]),
            lambda d, p, g: d["rooms"][0].update(id="../A7V"),
            lambda d, p, g: d.update(rooms=[]),
        ):
            doc = deepcopy(source)
            mutate(doc, doc["rooms"][0]["pairs"][0], doc["groups"][0])
            doc["sha256"] = _checksum(doc)
            self.path.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(ValueError):
                Studio.load(self.path)
        for raw in (b"[]", b'{"a":1,"a":2}', b"[" * 3000, b"\xff", b" " * (MAX_BYTES + 1)):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                Studio.load(self.path)
        source["sha256"] = "0" * 64
        self.path.write_text(json.dumps(source), encoding="utf-8")
        with self.assertRaises(ValueError):
            Studio.load(self.path)

    def test_largest_workspace_roundtrip_fits_the_document_limit(self):
        for group in self.studio.groups[:]:
            self.studio.remove_group(group.id)
        for room in self.studio.rooms[1:]:
            self.studio.remove(room.id)
        with self.assertRaises(ValueError):
            self.studio.remove(self.studio.rooms[0].id)
        name = "\U0001f3b5" * (MAX_NAME - 3)
        for i in range(1, MAX_ROOMS):
            self.studio.add_room(f"{name}r{i:02}", ["A77H", "A77H"], ["Sub10 PRO"] * 2)
        self.studio.remove(self.studio.rooms[0].id)
        self.studio.add_room(f"{name}r00", ["A77H", "A77H"], ["Sub10 PRO"] * 2)
        members = [p.id for r in self.studio.rooms for p in r.pairs]
        for i in range(MAX_GROUPS):
            self.studio.add_group(f"{name}g{i:02}", members)
        with self.assertRaises(ValueError):
            self.studio.add_group("Too many", members)
        with self.assertRaises(ValueError):
            self.studio.add_room("Too many", ["A7V"])
        for i in range(MAX_HISTORY):
            self.studio.apply(self.studio.groups[0].id, "step", 1 if i % 2 else -1)
        self.studio.save(self.path)
        self.assertLess(self.path.stat().st_size, MAX_BYTES)
        restored = Studio.load(self.path)
        self.assertEqual(restored.rooms, self.studio.rooms)
        self.assertEqual(restored.groups, self.studio.groups)
