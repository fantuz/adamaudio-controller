"""Use fresh Qt processes so each scale applies before the app is created."""

import os
import subprocess
import sys
import unittest
from pathlib import Path


class SurveyScales(unittest.TestCase):
    def test_capture_lists_at_four_scales(self):
        for scale in ("1", "1.25", "1.5", "2"):
            with self.subTest(scale=scale):
                env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=scale)
                env["SURVEY_TEST_SCALE"] = scale
                env.pop("QT_SCREEN_SCALE_FACTORS", None)
                if sys.platform == "win32":
                    env["QT_QPA_FONTDIR"] = str(Path(env["WINDIR"]) / "Fonts")
                child = subprocess.run(
                    [sys.executable, "-m", "unittest", "-v", "tests.test_survey_popups"],
                    cwd=Path(__file__).resolve().parents[1],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    timeout=60,
                )
                self.assertEqual(child.returncode, 0, child.stdout.decode(errors="replace"))
