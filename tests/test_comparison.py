"""Read-only snapshot comparison, privacy and dashboard interactions."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from adamcontroller.comparison import Comparison
from adamcontroller.explorer import Node, Request, Snapshot
from adamcontroller.reports import compare_reports, identity_match, load_snapshot


def sample():
    return Snapshot(
        "192.0.2.32:49494",
        fields={
            "Model": "A7V",
            "Name": "Private speaker",
            "Serial": "serial-123",
            "Mute": "Off",
            "Bass": "Step 0",
        },
        raw_limits={"Bass": [-2, 1]},
        enumeration="By block",
        objects=[
            Node(
                410,
                100,
                "1.1.2.2.1",
                1,
                "OcaAudioLevelSensor",
                "Private meter",
                "-40 dB",
                "Valid",
                "RMS",
            ),
            Node(411, 100, "1.1.1.4", 1, "OcaSwitch"),
        ],
        requests=[
            Request(1, "3.4", "Name", "OK", detail="Private speaker", response_hex="01 02 03"),
            Request(100, "3.6", "Recursive members", "Unsupported", status_code=8),
        ],
    )


class SnapshotComparisonTests(unittest.TestCase):
    def test_private_redacted_and_reordered(self):
        data = sample()
        a = data.export(private=True)
        b = data.export()
        b["objects"].reverse()
        b["requests"][0]["ms"] = 1.3
        self.assertIsNone(identity_match(a, b))
        self.assertTrue(identity_match(a, a))
        rows = compare_reports(a, b)
        self.assertTrue(all(r["status"] == "Same" for r in rows))
        a["fields"]["Serial"] = "serial-456"
        self.assertFalse(identity_match(a, data.export(True)))
        for token in ("192.0.2.32", "Private", "serial-123", "01 02 03"):
            self.assertNotIn(token, json.dumps(rows))

    def test_changes_missing_and_old_export(self):
        a = sample().export()
        b = sample().export()
        a.pop("raw_limits")
        del b["fields"]["Mute"]
        b["fields"]["Bass"] = "Step 1"
        b["objects"][0].update(parent=101, status="Error", reading="Invalid reading")
        b["objects"].pop()
        b["requests"][1].update(result="OK", status_code=0)
        b["notices"] = ["Read cancelled. Results are partial."]
        b["enumeration"] = "Partial"
        rows = {(r["category"], r["field"]): r for r in compare_reports(a, b)}
        self.assertEqual(rows["Setting", "Bass"]["status"], "Changed")
        self.assertEqual(rows["Setting", "Mute"]["status"], "Missing in B")
        self.assertIsNone(rows["Setting", "Mute"]["after"])
        self.assertEqual(rows["Raw limits", "Bass"]["status"], "Missing in A")
        self.assertEqual(rows["Object", "0x0000019A"]["status"], "Changed")
        self.assertEqual(rows["Object", "0x0000019B"]["status"], "Missing in B")
        self.assertEqual(rows["Sensor", "0x0000019A status"]["after"], "Error")
        self.assertEqual(rows["Sensor", "0x0000019A reading"]["status"], "Changed")
        self.assertEqual(rows["Sensor", "0x0000019A law"]["status"], "Same")
        self.assertEqual(rows["Diagnostic", "Explorer notices"]["status"], "Changed")
        self.assertIn(
            "Unsupported (OCA 8)", [r["before"] for r in rows.values() if r["after"] == "OK"]
        )

    def test_file_bom_and_malformed_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.json"
            data = sample().export()
            for encoding in ("utf-8-sig", "utf-16"):
                path.write_bytes(json.dumps(data).encode(encoding))
                self.assertEqual(load_snapshot(path), data)
            for bad in (b"x", b"{}", b"[]", b"[" * 2000):
                path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    load_snapshot(path)
            with patch("adamcontroller.reports._MAX_BYTES", 2), self.assertRaises(ValueError):
                load_snapshot(path)
            for fields in (
                {"objects": [None]},
                {"objects": data["objects"] * 2},
                {"raw_limits": {"Bass": [0]}},
                {"requests": [{}]},
                {"fields": None},
            ):
                with self.assertRaises(ValueError):
                    compare_reports(data, data | fields)


class CompareDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_preview_move_restore_and_recovered_request(self):
        report = sample()
        d = Comparison(None, report)
        self.addCleanup(d.close)
        self.assertFalse(d.changed.isEnabled())
        self.assertTrue(d.rows)
        self.assertTrue(all(r["before"] is None and r["status"] == "Preview" for r in d.rows))
        d.swap.click()
        self.assertTrue(all(r["after"] is None for r in d.rows))
        first = report.export()
        first["requests"].insert(0, vars(Request(1, "3.4", "Name", "Timeout")))
        d.reports = [first, report.export()]
        d.refresh()
        self.assertFalse(d.use_current.isHidden())
        d.use_current.click()
        self.assertIs(d.reports[1], d.current)
        self.assertEqual(d.rows[0]["before"], "Timeout → OK")
        self.assertEqual(d.rows[0]["after"], "OK")
        self.assertTrue(d.changed.isChecked())

    def test_current_snapshot_file_swap_and_filter(self):
        current = sample()
        d = Comparison(None, current)
        self.addCleanup(d.close)
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("socket.socket", side_effect=AssertionError),
        ):
            a = sample().export()
            a["fields"]["Bass"] = "Step 1"
            path = Path(tmp) / "first.json"
            path.write_text(json.dumps(a), encoding="utf-8")
            with patch(
                "adamcontroller.comparison.QFileDialog.getOpenFileName",
                return_value=(str(path), ""),
            ):
                d.choose(0)
                path.write_text("bad", encoding="utf-8")
                d.choose(0)
                self.assertIn("unchanged", d.summary.text())
            self.assertTrue(d.changed.isChecked())
            self.assertEqual(d.table.item(0, 1).text(), "Bass")
            self.assertEqual(d.table.item(0, 2).text(), "Step 1")
            d.swap.click()
            self.assertEqual(d.table.item(0, 2).text(), "Step 0")
            self.assertEqual(d.table.item(0, 3).text(), "Step 1")
            d.search.setText("missing word")
            self.assertTrue(d.table.isRowHidden(0))
            d.search.clear()
            d.category.setCurrentText("Sensor")
            d.changed.setChecked(False)
            shown = [i for i in range(d.table.rowCount()) if not d.table.isRowHidden(i)]
            self.assertEqual(len(shown), 3)
            self.assertTrue(all(d.table.item(i, 0).text() == "Sensor" for i in shown))
            self.assertEqual(current.fields["Bass"], "Step 0")
