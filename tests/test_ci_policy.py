"""Keep one expensive native workflow per pull-request revision."""

import re
import unittest
from pathlib import Path


class CiPolicy(unittest.TestCase):
    def setUp(self):
        self.text = (Path(__file__).parents[1] / ".github/workflows/build.yml").read_text(
            encoding="utf-8"
        )

    def test_pr_main_and_manual_triggers_do_not_duplicate_branch_pushes(self):
        header = self.text.split("jobs:", 1)[0]
        self.assertRegex(header, r"push:\s*\n\s*branches: \[main\]")
        self.assertIn("pull_request:", header)
        self.assertIn("workflow_dispatch:", header)
        self.assertNotIn("branches: ['**']", header)
        self.assertIn("github.event.pull_request.number || github.ref", header)
        self.assertNotIn("github.head_ref", header)
        self.assertIn("github.event_name == 'pull_request'", header)

    def test_complete_matrix_and_release_chain_stay_intact(self):
        platforms = re.findall(r"- \{os: ([^,]+), arch: ([^}]+)\}", self.text)
        self.assertEqual(len(platforms), 6)
        self.assertEqual(len(set(platforms)), 6)
        self.assertRegex(self.text, r"installers:\s*\n(?:.*\n){0,4}\s*needs: desktop")
        self.assertRegex(self.text, r"publish:\s*\n(?:.*\n){0,4}\s*needs: installers")
        self.assertIn("startsWith(github.event.head_commit.message, 'Release v')", self.text)


if __name__ == "__main__":
    unittest.main()
