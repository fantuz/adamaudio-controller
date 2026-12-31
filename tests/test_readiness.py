import io
import json
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import adamcontroller
from adamcontroller import __version__
from adamcontroller.cli import main
from adamcontroller.readiness import self_test
from adamcontroller.studio import Studio


class ReadinessTests(unittest.TestCase):
    def command(self, *args):
        with redirect_stdout(io.StringIO()) as stream:
            rc = main(args)
        return rc, stream.getvalue()

    def test_no_session_files_network_or_audio(self):
        workspace = Studio()
        original = workspace.document()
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
        report = self_test()
        self.assertEqual(workspace.document(), original)
        self.assertEqual(report["version"], __version__)
        self.assertEqual(report["status"], "passed")
        self.assertTrue(report["simulated"])
        self.assertEqual(len(report["results"]), 11)
        self.assertEqual(
            [r["name"] for r in report["results"][:5]], ["A4V", "A44H", "A7V", "A77H", "A8H"]
        )
        stereo = next(row for row in report["results"] if row["name"] == "Stereo match")
        self.assertIn("+1.50 dB", stereo["detail"])
        review = next(row for row in report["results"] if row["name"] == "Studio review")
        self.assertIn("22-check crosswalk", review["detail"])
        self.assertTrue(all(r["elapsed_ms"] >= 0 for r in report["results"]))
        self.assertEqual(len(report["not_run"]), 4)

    def test_faults_are_isolated_and_private(self):
        with patch(
            "adamcontroller.readiness._linked", side_effect=ValueError("private-device-xyz")
        ):
            rc, text = self.command("self-test", "--json")
        self.assertEqual(rc, 1)
        self.assertNotIn("private-device-xyz", text)
        report = json.loads(text)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(
            [r["name"] for r in report["results"] if r["status"] == "FAIL"], ["Linked pairs"]
        )
        self.assertEqual(report["results"][-1]["status"], "PASS")

    def test_false_positive_boost_and_drift_rejected(self):
        for delta, trim in ((1.61, -1.5), (1.5, 1.5)):
            fixture = dict(left_minus_right_db=delta, suggested_db=dict(left=trim, right=0.0))
            with patch("adamcontroller.readiness.assessment", return_value={"current": fixture}):
                result = next(
                    row for row in self_test()["results"] if row["name"] == "Stereo match"
                )
                self.assertEqual(result["status"], "FAIL")

    def test_readable_and_json_output(self):
        rc, text = self.command("self-test")
        self.assertEqual(rc, 0)
        self.assertIn("NOT RUN", text)
        self.assertIn("Stereo match", text)
        rc, text = self.command("self-test", "--json")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(text)["status"], "passed")

    def test_unavailable_install(self):
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "private-folder-name")
            rc, text = self.command("verify-install", path)
            self.assertEqual(rc, 1)
            self.assertIn("unavailable", text)
            self.assertNotIn("private-folder-name", text)
            rc, text = self.command("verify-install", path, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(text)["checked"], 0)
            self.assertNotIn("private-folder-name", text)
