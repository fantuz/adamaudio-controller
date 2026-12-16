"""Silent geometry, crossover and room-planner UI validation."""

import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.placement import (
    FREQUENCIES,
    Plan,
    csv_rows,
    first_dip,
    load_plan,
    modes,
    response,
    save_plan,
)
from adamcontroller.placementui import PlacementTab


class PlacementTests(unittest.TestCase):
    def test_first_mode_and_null_at_room_center(self):
        plan = Plan(seat_y=2.5)
        f, axis, weight = modes(plan)[0]
        self.assertEqual(axis, (0, 1, 0))
        self.assertAlmostEqual(f, 34.3)
        self.assertAlmostEqual(weight, 0, places=10)
        self.assertTrue(all(f <= 200 for f, _, _ in modes(plan)))
        self.assertGreater(modes(Plan())[0][2], 0.01)

    def test_wall_image_and_ideal_crossover(self):
        plan = Plan(reflection=0, seat_x=1.15)
        self.assertAlmostEqual(first_dip(plan, plan.sources[0]), 343 / (4 * 0.45))
        equal = Plan(reflection=0, sub=True, sub_x=1.15, sub_y=0.45, sub_z=1.2)
        np.testing.assert_allclose(response(equal), 0, atol=1e-10)
        self.assertAlmostEqual(response(replace(equal, invert=True), [80])[0], -100)
        self.assertAlmostEqual(response(replace(equal, delay=6.25), [80])[0], -100)
        self.assertGreater(np.ptp(response(Plan())), 1)
        self.assertEqual(len(list(csv_rows(plan, equal))), 1 + len(FREQUENCIES))

    def test_invalid_geometry_and_missing_metadata(self):
        for data in (
            dict(width=2),
            dict(front=5),
            dict(length=float("nan")),
            dict(ear=True),
            dict(invert=1),
            dict(seat_x=1.15, seat_y=0.45),
            dict(sub=True, sub_y=6),
        ):
            with self.assertRaises(ValueError):
                Plan(**data)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            plan = Plan(sub=True, delay=1.25)
            save_plan(path, plan)
            self.assertEqual(plan, load_plan(path))
            for content in ("{}", '{"format":"adam-placement-1","plan":{}}', "[]", "0" * 8193):
                path.write_text(content)
                with self.assertRaises(ValueError):
                    load_plan(path)

    def test_plan_reference_and_exports_in_silence(self):
        app = QApplication.instance() or QApplication([])
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("socket.socket", side_effect=AssertionError) as network,
        ):
            page = PlacementTab()
            self.addCleanup(page.close)
            page.show()
            app.processEvents()
            page.pin.click()
            page.sub.click()
            page.invert.click()
            page.fields["delay"].setValue(2)
            self.assertTrue(page.map.plan.sub)
            self.assertFalse(page.map.reference.sub)
            self.assertGreater(page.table.rowCount(), 5)
            self.assertFalse(page.grab().isNull())
            path = Path(tmp) / "demo.csv"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                page.export.click()
            self.assertEqual(len(path.read_text().splitlines()), len(FREQUENCIES) + 1)
            self.assertEqual(len(path.read_text().splitlines()[1].split(",")), 3)
            page.fields["front"].setValue(9)
            self.assertFalse(page.save.isEnabled())
            page.set_plan(Plan())
            self.assertTrue(page.save.isEnabled())
            page.clear.click()
            self.assertIsNone(page.map.reference)
            network.assert_not_called()
