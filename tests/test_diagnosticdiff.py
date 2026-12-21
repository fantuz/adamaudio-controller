"""Synthetic producer round trips and boundaries for offline report comparison."""

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adamcontroller.diagnosticdiff import (
    HEALTH,
    LAN,
    MAX_BYTES,
    SERVICES,
    compare,
    example,
    load_reports,
    observations,
    parse,
    save,
)
from adamcontroller.discoverylab import SCENARIOS, rehearse
from adamcontroller.networkhealth import sample_health
from adamcontroller.servicetest import Check, Package, Port, Result, Service, export_report


class DiagnosticComparisonTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_known_changes_and_simultaneous_observations(self):
        with patch("socket.socket", side_effect=AssertionError):
            a, b = example()
            actual = {metric: (old, new, change) for _, metric, old, new, change in compare(a, b)}
            self.assertEqual(actual["Slot 2 · 95th percentile (ms)"], ("5", "7", "+2"))
            self.assertEqual(actual["Slot 1 · Poll changes"], ("0", "0", "Same"))
            self.assertEqual(actual["Slot 2 · Poll changes"], ("2", "2", "Same"))
            self.assertEqual(actual["Slot 2 · Timeouts"], ("0", "1", "+1"))
            self.assertEqual(actual["Studio · Port"], ("Available now", "In use", "Changed"))
            self.assertEqual(actual["Endpoints"], ("2", "0", "-2"))
            self.assertEqual(actual["Studio · HTTPS"][-1], "Same")
            self.assertFalse(observations(a))
            self.assertEqual(len(observations(b)), 4)
            self.assertIn("4/4 local HTTPS", observations(b)[1])
            self.assertIn("verified direct", observations(b)[0])
            self.assertEqual(compare(a, b), compare(*example()))

    def test_real_writers_and_all_discovery_scenarios(self):
        hp = self.folder / "network.json"
        sp = self.folder / "services.json"
        lp = self.folder / "search.json"
        sample_health().save(hp)
        export_report(sp, {Service.PHONE: Check(Port.DUPLICATE, Result.TIMEOUT)}, Package.LOCAL)
        for name in SCENARIOS:
            sim = rehearse(name)
            lp.write_text(json.dumps(dict(search=sim.scans[-1], connection=sim.connection)))
            reports = load_reports((lp, hp, sp))
            self.assertEqual(set(reports), {LAN, HEALTH, SERVICES})
            self.assertIn("Home Assistant", reports[SERVICES].metrics)
            self.assertTrue(any("HTTPS" in note for note in observations(reports)))
            if name == "replace":
                self.assertIn("Identity changed", " ".join(observations(reports)))
            if name == "drop":
                self.assertEqual(reports[LAN].metrics["Direct timeouts"], 1)

    def test_unknown_is_not_zero_and_modes_are_incompatible(self):
        health = sample_health().report()
        original = {HEALTH: parse(health)}
        health["slots"][0].update(samples=0)
        del health["slots"][1]["timeouts"]
        changed = {HEALTH: parse(health)}
        deltas = {m: d for _, m, _, _, d in compare(original, changed)}
        self.assertEqual(deltas["Slot 1 · Median (ms)"], "Unknown")
        self.assertEqual(deltas["Slot 2 · Timeouts"], "Unknown")
        health["mode"] = "LAN"
        self.assertEqual(
            {r[-1] for r in compare(original, {HEALTH: parse(health)})}, {"Incompatible"}
        )
        self.assertTrue(all(row[-1] == "Unknown" for row in compare(original, {})))

    def test_redacted_export_and_collision(self):
        hp = self.folder / "sensitive-name.json"
        sample_health().save(hp)
        obj = json.loads(hp.read_text())
        obj["timeline"] = [{"name": "=cmd()", "path": "private.test", "ip": "192.0.2.1"}]
        obj["slots"][0]["observed_changes"] = ["SECRET"]
        obj["changes_by_field"][0]["field"] = "SECRET"
        hp.write_text(json.dumps(obj))
        out = self.folder / "report.csv"
        group = load_reports([hp])
        save(out, group, group)
        text = out.read_text(encoding="utf-8-sig")
        for forbidden in ("sensitive-name", "=cmd", "private.test", "192.0.2.1", "SECRET"):
            self.assertNotIn(forbidden, text)
        self.assertTrue(all(len(row) == 5 for row in csv.reader(text.splitlines())))
        with self.assertRaises(FileExistsError):
            save(out, *example())
        self.assertEqual(text, out.read_text(encoding="utf-8-sig"))

    def test_limits_invalid_data(self):
        f = self.folder / "bad.json"
        for text in (
            "[[]]",
            "null",
            '{"schema":1,"schema":2}',
            "[" * 2000 + "]" * 2000,
            " " * (MAX_BYTES + 1),
            '{"search":{},"connection":null}',
            '{"format":"adamcontroller-service-checks","schema":1,"scope":"untrusted"}',
        ):
            f.write_text(text)
            with self.assertRaises(ValueError):
                load_reports([f])
        for key, value in (
            ("slot", True),
            ("samples", 257),
            ("timeouts", -1),
            ("replies", "token"),
            ("median_ms", float("inf")),
        ):
            data = sample_health().report()
            data["slots"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                parse(data)
        sample_health().save(self.folder / "new.json")
        for repeat in (0, 2, 4):
            with self.assertRaises(ValueError):
                load_reports([self.folder / "new.json"] * repeat)

    def test_incomplete_lan_and_service_codes(self):
        report = rehearse()
        search = dict(report.scans[-1], limited=True)
        self.assertIsNone(parse(dict(search=search, connection=None)).metrics["Endpoints"])
        for bad in ("token", [], None):
            data = dict(
                format="adamcontroller-service-checks",
                schema=1,
                scope="temporary-loopback",
                checks={"PHONE": dict(port="FREE", https=bad)},
            )
            with self.assertRaises(ValueError):
                parse(data)
