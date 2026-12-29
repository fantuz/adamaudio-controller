import io
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import adamcontroller
from adamcontroller.nativebridge import FORMAT, MAX_FRAME, NativeBridge, serve


class NativeBridgeTests(unittest.TestCase):
    def setUp(self):
        self.bridge = NativeBridge()
        self.number = 0

    def request(self, method, *, params=None, revision=None, protocol=1, extra=None):
        self.number += 1
        request = {
            "protocol": protocol,
            "id": f"r{self.number}",
            "method": method,
        }
        if params is not None:
            request["params"] = params
        if revision is not None:
            request["expected_revision"] = revision
        if extra:
            request.update(extra)
        return self.bridge.handle(request)

    def test_hello_starts_offline_and_lists_profiles(self):
        result = self.request("hello", extra={"future": "ignored"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["format"], FORMAT)
        self.assertFalse(result["state"]["demo_enabled"])
        self.assertFalse(result["state"]["controls_enabled"])
        self.assertEqual(
            [row["model"] for row in result["state"]["profiles"]],
            ["A4V", "A44H", "A7V", "A77H", "A8H", "Sub8 PRO", "Sub10 PRO"],
        )

    def test_swift_fixture_matches_python_contract(self):
        fixture = json.loads(
            (
                Path(__file__).parents[1]
                / "native/macos/Tests/ADAMControllerBridgeTests/Fixtures/hello.json"
            ).read_text(encoding="utf-8")
        )
        actual = self.request("hello")
        self.assertEqual(fixture["format"], actual["format"])
        self.assertEqual(fixture["protocol"], actual["protocol"])
        self.assertEqual(fixture["capabilities"], actual["capabilities"])
        self.assertEqual(fixture["state"]["revision"], actual["state"]["revision"])
        by_model = {row["model"]: row for row in actual["state"]["profiles"]}
        for profile in fixture["state"]["profiles"]:
            self.assertEqual(profile, by_model[profile["model"]])

    def test_demo_controls_use_half_steps_and_revision_checks(self):
        result = self.request("enable_demo", params={"profile": "A7V"}, revision=0)
        self.assertEqual(result["state"]["revision"], 1)
        self.assertTrue(result["state"]["controls_enabled"])
        result = self.request("step_gain", params={"delta_db": -0.5}, revision=1)
        self.assertEqual(result["state"]["gain_db"], -0.5)
        stale = self.request("set_mute", params={"value": True}, revision=1)
        self.assertFalse(stale["ok"])
        self.assertEqual(stale["error"]["code"], "stale_revision")
        result = self.request("set_mute", params={"value": True}, revision=2)
        result = self.request("set_dim", params={"value": True}, revision=3)
        self.assertTrue(result["state"]["muted"])
        self.assertTrue(result["state"]["dimmed"])
        result = self.request("reset", revision=4)
        self.assertEqual(result["state"]["gain_db"], 0.0)
        self.assertFalse(result["state"]["muted"])
        self.assertFalse(result["state"]["dimmed"])

    def test_all_a_series_profiles_are_active_and_subs_are_read_only(self):
        revision = 0
        for model in ("A4V", "A44H", "A7V", "A77H", "A8H"):
            method = "enable_demo" if revision == 0 else "set_profile"
            result = self.request(method, params={"profile": model}, revision=revision)
            revision += 1
            self.assertTrue(result["state"]["controls_enabled"], model)
        result = self.request("set_profile", params={"profile": "Sub8 PRO"}, revision=revision)
        self.assertFalse(result["state"]["controls_enabled"])
        refused = self.request("step_gain", params={"delta_db": -0.5}, revision=revision + 1)
        self.assertEqual(refused["error"]["code"], "controls_unavailable")

    def test_invalid_duplicate_and_incompatible_requests_fail_closed(self):
        first = {"protocol": 1, "id": "same", "method": "hello"}
        self.assertTrue(self.bridge.handle(first)["ok"])
        self.assertEqual(self.bridge.handle(first)["error"]["code"], "duplicate_id")
        self.assertEqual(self.request("hello", protocol=2)["error"]["code"], "incompatible_protocol")
        self.assertEqual(self.request("missing")["error"]["code"], "unknown_method")
        self.assertEqual(
            self.request("enable_demo", params={"profile": "Other"}, revision=0)["error"]["code"],
            "invalid_profile",
        )

    def test_self_test_keeps_network_audio_and_files_closed(self):
        session = types.ModuleType("adamcontroller.session")
        session.Speaker = Mock(side_effect=AssertionError("adamcontroller.session.Speaker"))
        audio = types.ModuleType("adamcontroller.audioio")
        audio.audio_api = Mock(side_effect=AssertionError("adamcontroller.audioio.audio_api"))
        self.enterContext(
            patch.dict(
                sys.modules,
                {"adamcontroller.session": session, "adamcontroller.audioio": audio},
            )
        )
        self.enterContext(patch.object(adamcontroller, "session", session, create=True))
        self.enterContext(patch.object(adamcontroller, "audioio", audio, create=True))
        for target in ("socket.socket", "pathlib.Path.open"):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        self.addCleanup(session.Speaker.assert_not_called)
        self.addCleanup(audio.audio_api.assert_not_called)
        result = self.request("self_test")
        self.assertTrue(result["ok"])
        self.assertEqual(result["report"]["status"], "passed")
        self.assertEqual(len(result["report"]["results"]), 11)

    def test_stream_recovers_from_invalid_and_oversized_frames(self):
        valid = json.dumps({"protocol": 1, "id": "ok", "method": "hello"}).encode() + b"\n"
        source = io.BytesIO(b"not-json\n" + b"x" * (MAX_FRAME + 1) + b"\n" + valid)
        target = io.BytesIO()
        self.assertEqual(serve(source, target), 0)
        rows = [json.loads(line) for line in target.getvalue().splitlines()]
        self.assertEqual(
            [row.get("error", {}).get("code") for row in rows],
            ["invalid_json", "frame_too_large", None],
        )
        self.assertTrue(rows[-1]["ok"])


if __name__ == "__main__":
    unittest.main()
