"""Strict offline external-DSP interchange contracts."""

import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from adamcontroller import externaldsp, externaldspio
from adamcontroller.correction import Filter
from adamcontroller.models import PROFILES

FIXTURE = Path(__file__).parent / "fixtures" / "adamaudio-external-dsp-v1-transparent.json"
FIXTURE_SHA256 = "f741a9d7e46afbf658779b19bcc75212200eca4db63e5d36f886412b68b92020"


def reseal(doc):
    body = {key: doc[key] for key in doc if key != "sha256"}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
    doc["sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    return doc


class ExternalDspPlanTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="PRIVATE-")))
        self.file = self.folder / "handoff.json"

    def test_shared_transparent_fixture_is_stable_and_strict(self):
        raw = FIXTURE.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), FIXTURE_SHA256)
        fixture = json.loads(raw)
        self.assertEqual(externaldspio.load(FIXTURE), fixture)
        self.assertEqual(externaldsp.validate(fixture), fixture)
        self.assertEqual(
            fixture["sha256"],
            "b992e672423fbe96f065c7d5b1df889ded7432c9c327b43c58a21e846f9650ed",
        )
        self.assertNotIn("apply_allowed", fixture)

        generated = externaldsp.build_plan()
        generated["producer"] = deepcopy(fixture["producer"])
        self.assertEqual(reseal(generated), fixture)

    def test_transparent_template_is_identity_and_manual_downstream(self):
        plan = externaldsp.build_plan()
        self.assertEqual(plan["mode"], "offline-preview")
        self.assertEqual(plan["topology"], "transparent-front-end")
        self.assertEqual(plan["routes"], [
            {"input": "left", "output": 1, "role": "shared-left"},
            {"input": "right", "output": 2, "role": "shared-right"},
        ])
        self.assertEqual(plan["input_stages"]["parametric_eq"], [])
        self.assertEqual(plan["ownership"]["main_high_pass"], "sub8-manual")
        self.assertEqual(plan["outputs"][2]["role"], "disabled")
        self.assertTrue(plan["outputs"][2]["mute"])
        self.assertEqual(plan["downstream_stages"][0]["value"], 100.0)
        self.assertFalse(plan["downstream_stages"][0]["bypass_available"])
        self.assertIn("unrelated-management-protocols", plan["warning_codes"])
        self.assertEqual(externaldsp.validate(plan), plan)
        self.assertIsNot(externaldsp.validate(plan), plan)

    def test_active_template_is_fixed_linked_and_records_conflict(self):
        plan = externaldsp.build_plan("active-2x4", crossover_hz=105)
        self.assertEqual(
            [(r["input"], r["output"], r["role"]) for r in plan["routes"]],
            [
                ("left", 1, "main-left"),
                ("right", 2, "main-right"),
                ("left", 3, "sub-left"),
                ("right", 4, "sub-right"),
            ],
        )
        self.assertEqual(plan["outputs"][0]["peq"], plan["outputs"][1]["peq"])
        self.assertEqual(plan["outputs"][2]["peq"], plan["outputs"][3]["peq"])
        self.assertFalse(plan["outputs"][0]["peq"] or plan["outputs"][2]["peq"])
        self.assertEqual(plan["outputs"][0]["high_pass"], plan["outputs"][2]["low_pass"])
        self.assertEqual(plan["downstream_stages"][0]["value"], 150.0)
        self.assertEqual(plan["downstream_stages"][1]["state"], "unused")
        self.assertEqual(
            [row["state"] for row in plan["downstream_stages"][2:]], ["unknown"] * 4
        )
        self.assertEqual(plan["mapping"][2]["status"], "conflict")
        self.assertIn("active-sub8-secondary-low-pass", plan["warning_codes"])

    def test_filter_and_crossover_bounds(self):
        for bad in (
            Filter(19.9, -1, 1),
            Filter(20001, -1, 1),
            Filter(80, -6.1, 1),
            Filter(80, -0.4, 1),
            Filter(80, -1, 0.69),
            Filter(80, -1, 4.01),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                externaldsp.build_plan("active-2x4", main_filters=(bad,))
        with self.assertRaises(ValueError):
            externaldsp.build_plan("active-2x4", main_filters=(Filter(80, -1, 1),) * 7)
        for cutoff in (49.9, 150.1, True, float("nan"), float("inf")):
            with self.subTest(cutoff=cutoff), self.assertRaises(ValueError):
                externaldsp.build_plan("active-2x4", crossover_hz=cutoff)
        for cutoff in (50, 150):
            self.assertEqual(
                externaldsp.build_plan("active-2x4", crossover_hz=cutoff)["outputs"][0][
                    "high_pass"
                ]["frequency_hz"],
                float(cutoff),
            )
        for topology in externaldsp.TOPOLOGIES:
            with self.subTest(topology=topology), self.assertRaises(ValueError):
                externaldsp.build_plan(topology, main_filters=(Filter(80, -1, 1),))
            with self.subTest(topology=topology), self.assertRaises(ValueError):
                externaldsp.build_plan(topology, sub_filters=(Filter(80, -1, 1),))

    def test_rejects_route_crossfeed_unlinked_pairs_and_input_processing(self):
        active = externaldsp.build_plan("active-2x4")
        cases = []
        bad = deepcopy(active)
        bad["routes"][3]["input"] = "left"
        cases.append(bad)
        bad = deepcopy(active)
        bad["outputs"][1]["delay_ms"] = 0.1
        cases.append(bad)
        bad = deepcopy(active)
        bad["outputs"][3]["peq"] = [{"kind": "peaking", "frequency_hz": 50.0, "gain_db": -1.0, "q": 1.0}]
        cases.append(bad)
        bad = deepcopy(active)
        bad["input_stages"]["gain_db"] = 0.5
        cases.append(bad)
        bad = deepcopy(active)
        bad["outputs"][0]["limiter"] = {"threshold_dbfs": -1}
        cases.append(bad)
        bad = deepcopy(active)
        bad["outputs"][0]["delay_ms"] = 680
        bad["outputs"][1]["delay_ms"] = 680
        cases.append(bad)
        bad = deepcopy(active)
        bad["outputs"][0]["delay_ms"] = bad["outputs"][1]["delay_ms"] = 680.1
        cases.append(bad)
        for doc in cases:
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                externaldsp.validate(reseal(doc))

    def test_rejects_false_legacy_or_live_device_claims(self):
        self.assertNotIn("Sub8", [profile.model for profile in PROFILES])
        self.assertIn("Sub8 PRO", [profile.model for profile in PROFILES])
        plan = externaldsp.build_plan()
        for mutate in (
            lambda d: d.update(mode="apply"),
            lambda d: d.update(processor_profile="dsp204-live"),
            lambda d: d["equipment"].update(sub="adam-sub8-pro"),
            lambda d: d["evidence"].update(a7v_advanced_filters="clear"),
        ):
            bad = deepcopy(plan)
            mutate(bad)
            with self.assertRaises(ValueError):
                externaldsp.validate(reseal(bad))

    def test_checksum_unknown_keys_and_nested_types_are_strict(self):
        plan = externaldsp.build_plan()
        bad = deepcopy(plan)
        bad["extra"] = True
        with self.assertRaises(ValueError):
            externaldsp.validate(reseal(bad))
        bad = deepcopy(plan)
        bad["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            externaldsp.validate(bad)
        bad = deepcopy(plan)
        bad["outputs"][0]["gain_db"] = False
        with self.assertRaises(ValueError):
            externaldsp.validate(reseal(bad))
        for path, value in (
            (("schema",), True),
            (("schema",), 1.0),
            (("routes", 0, "output"), True),
            (("routes", 0, "output"), 1.0),
            (("outputs", 0, "port"), True),
            (("outputs", 0, "port"), 1.0),
            (("input_stages", "gain_db"), False),
            (("input_stages", "mute"), 0),
        ):
            bad = deepcopy(plan)
            target = bad
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                externaldsp.validate(reseal(bad))
        for value in (True, 4.0):
            bad = externaldsp.build_plan("active-2x4")
            bad["outputs"][0]["high_pass"]["order"] = value
            with self.subTest(filter_order=value), self.assertRaises(ValueError):
                externaldsp.validate(reseal(bad))
        for version in ("C:\\Users\\private", "4.1.0\nprivate", "4.1.0:private"):
            bad = deepcopy(plan)
            bad["producer"]["version"] = version
            with self.subTest(version=version), self.assertRaises(ValueError):
                externaldsp.validate(reseal(bad))
        bad = deepcopy(plan)
        bad["warning_codes"].append(bad["warning_codes"][0])
        with self.assertRaises(ValueError):
            externaldsp.validate(reseal(bad))

        for mutate in (
            lambda d: d["warning_codes"].pop(),
            lambda d: d["warning_codes"].reverse(),
            lambda d: d["mapping"][0].update(reason="PRIVATE\ntext"),
            lambda d: d["mapping"][0].update(status="quantized"),
        ):
            bad = deepcopy(plan)
            mutate(bad)
            with self.assertRaises(ValueError):
                externaldsp.validate(reseal(bad))

        reordered = deepcopy(plan)
        reordered["ownership"] = dict(reversed(tuple(reordered["ownership"].items())))
        self.assertEqual(externaldsp.validate(reseal(reordered)), reordered)

    def test_rejects_resealed_source_digest_and_source_forgeries(self):
        for topology in externaldsp.TOPOLOGIES:
            plan = externaldsp.build_plan(topology)

            bad_digest = deepcopy(plan)
            bad_digest["source_digest"] = "0" * 64
            with self.subTest(topology=topology, mutation="digest"), self.assertRaises(
                ValueError
            ):
                externaldsp.validate(reseal(bad_digest))

            changed_source = deepcopy(plan)
            if topology == "transparent-front-end":
                changed_source["downstream_stages"][0]["value"] = 101.0
            else:
                for index in (0, 1):
                    changed_source["outputs"][index]["high_pass"]["frequency_hz"] = 101.0
                for index in (2, 3):
                    changed_source["outputs"][index]["low_pass"]["frequency_hz"] = 101.0
            with self.subTest(topology=topology, mutation="source"), self.assertRaises(
                ValueError
            ):
                externaldsp.validate(reseal(changed_source))

    def test_satellite_states_and_unknown_downstream_blockers_are_exact(self):
        plan = externaldsp.build_plan()
        for state, value, bypass in (
            ("flat", 85.0, True),
            ("85-hz", None, True),
            ("85-hz", 85.0, False),
        ):
            bad = deepcopy(plan)
            bad["downstream_stages"][1].update(
                state=state, value=value, bypass_available=bypass
            )
            with self.subTest(state=state, value=value, bypass=bypass), self.assertRaises(
                ValueError
            ):
                externaldsp.validate(reseal(bad))
        for index in range(2, 6):
            bad = deepcopy(plan)
            bad["downstream_stages"][index]["state"] = "clear"
            with self.subTest(index=index), self.assertRaises(ValueError):
                externaldsp.validate(reseal(bad))

    def test_new_file_only_round_trip_duplicate_and_size_limits(self):
        plan = externaldsp.build_plan("active-2x4")
        externaldspio.save(self.file, plan)
        original = self.file.read_bytes()
        self.assertEqual(externaldspio.load(self.file), plan)
        with self.assertRaises(FileExistsError):
            externaldspio.save(self.file, externaldsp.build_plan())
        self.assertEqual(self.file.read_bytes(), original)

        duplicate = self.folder / "duplicate.json"
        duplicate.write_text('{"format":"x","format":"y"}', encoding="utf8")
        with self.assertRaises(ValueError):
            externaldspio.load(duplicate)
        duplicate.write_bytes(b" " * (externaldspio.MAX_BYTES + 1))
        with self.assertRaises(ValueError):
            externaldspio.load(duplicate)
        for path in (r"\\server\share\handoff.json", r"\\?\C:\handoff.json"):
            with self.subTest(path=path), self.assertRaises((OSError, ValueError)):
                externaldspio.load(path)
            with self.subTest(path=path), self.assertRaises(ValueError):
                externaldspio.save(path, plan)
        self.assertEqual(self.file.read_bytes(), original)

    def test_text_is_redacted_and_never_claims_a_shared_protocol(self):
        text = externaldsp.describe(externaldsp.build_plan("active-2x4"))
        self.assertIn("apply unavailable", text)
        self.assertIn("Hardware · NOT RUN", text)
        self.assertIn("unrelated", text)
        self.assertIn("Input left → output 1 → main-left", text)
        self.assertIn("Out 1 · main-left · HP LR4 100.0 Hz", text)
        self.assertIn("sub low-pass · manual · 150 Hz", text)
        self.assertIn("mains advanced-eq · unknown", text)
        for private in ("192.168.", "VID_", "serial", str(self.folder)):
            self.assertNotIn(private, text)


if __name__ == "__main__":
    unittest.main()
