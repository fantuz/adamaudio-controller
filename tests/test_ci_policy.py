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
        platforms = re.findall(
            r"- \{name: ([^,]+), os: ([^,]+), retry_os: ([^,]+), "
            r"arch: ([^,]+), timeout: ([^}]+)\}",
            self.text,
        )
        self.assertEqual(len(platforms), 6)
        self.assertEqual(len(set(platforms)), 6)
        by_name = {item[0]: item[1:] for item in platforms}
        self.assertEqual(
            by_name["macos-arm64"], ("macos-15", "macos-26", "arm64", "30")
        )
        self.assertEqual(
            by_name["macos-intel"],
            ("macos-15-intel", "macos-26-intel", "x64", "65"),
        )
        desktop = self.text.split("  desktop:", 1)[1].split("  installers:", 1)[0]
        self.assertIn("name: ${{ matrix.name }}", desktop)
        self.assertIn("github.run_attempt", desktop)
        self.assertIn("matrix.retry_os || matrix.os", desktop)
        self.assertIn("timeout-minutes: ${{ matrix.timeout }}", desktop)
        self.assertIn("name: desktop-${{ matrix.name }}", desktop)
        self.assertNotIn("name: desktop-${{ matrix.os }}", desktop)
        self.assertIn("-attempt-${{ github.run_attempt }}", desktop)
        installers = self.text.split("  installers:", 1)[1].split(
            "  windows_arm64_acceptance:", 1
        )[0]
        arm64 = self.text.split("  windows_arm64_acceptance:", 1)[1].split(
            "  publish:", 1
        )[0]
        self.assertIn("pattern: desktop-windows-*", installers)
        self.assertRegex(self.text, r"installers:\s*\n(?:.*\n){0,4}\s*needs: desktop")
        self.assertIn("runs-on: windows-11-arm", arm64)
        self.assertIn("needs: installers", arm64)
        self.assertIn("name: installers", arm64)
        self.assertIn("./packaging/windows.ps1 -AcceptanceOnly", arm64)
        self.assertNotIn("actions/upload-artifact", arm64)
        self.assertRegex(
            self.text,
            r"publish:\s*\n(?:.*\n){0,4}\s*needs: "
            r"\[installers, windows_arm64_acceptance\]",
        )
        self.assertIn("startsWith(github.event.head_commit.message, 'Release v')", self.text)

    def test_macos_tls_preflight_precedes_native_and_full_tests(self):
        desktop = self.text.split("  desktop:", 1)[1].split("  installers:", 1)[0]
        install = desktop.index("- name: Install Python packages")
        preflight = desktop.index("- name: Preflight macOS TLS dependency")
        native = desktop.index("- name: Compile and test the native macOS preview contract")
        full = desktop.index("- name: Run offline tests")
        self.assertLess(install, preflight)
        self.assertLess(preflight, native)
        self.assertLess(native, full)
        step = desktop[preflight:native]
        self.assertIn("if: runner.os == 'macOS'", step)
        self.assertIn("from cryptography import x509", step)
        self.assertIn(
            "from cryptography.hazmat.bindings._rust import x509 as rust_x509",
            step,
        )
        self.assertNotIn("brew install", step)
        self.assertNotIn("ln -s", step)


if __name__ == "__main__":
    unittest.main()
