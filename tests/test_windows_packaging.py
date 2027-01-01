"""Keep hosted Windows uninstall diagnostics bounded and fail closed."""

import queue
import shutil
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

PWSH = shutil.which("pwsh") if sys.platform == "win32" else None


class WindowsPackagingPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).parents[1]
        cls.script = (root / "packaging" / "windows.ps1").read_text(encoding="utf-8")
        cls.installer = (root / "packaging" / "windows.iss").read_text(encoding="utf-8")
        cls.workflow = (root / ".github" / "workflows" / "build.yml").read_text(
            encoding="utf-8"
        )
        cls.diagnostic = cls.script.split("function Get-UninstallResidue", 1)[1].split(
            "function Assert-DemoPreference", 1
        )[0]
        cls.host_selector = (
            "function Get-HostedInstallerArchitecture"
            + cls.script.split("function Get-HostedInstallerArchitecture", 1)[1].split(
                "$nativeArchitecture = Get-HostedInstallerArchitecture", 1
            )[0]
        )

    def run_probe(
        self,
        root,
        timeout=100,
        poll=20,
        after_snapshot=None,
        registration_present=False,
        expected_root=None,
    ):
        with TemporaryDirectory() as temporary:
            probe = Path(temporary) / "probe.ps1"
            registration = Path(temporary) / "registration"
            if registration_present:
                registration.write_text("present", encoding="utf-8")
            probe.write_text(
                "Set-StrictMode -Version Latest\n"
                "$ErrorActionPreference = 'Stop'\n"
                "function Get-UninstallResidue"
                + self.diagnostic
                + "\ntry {\n"
                "    Wait-UninstallCleanup $args[0] $args[1] $args[2] "
                f"{timeout} {poll}\n"
                "    exit 0\n"
                "} catch {\n"
                "    Write-Output $_.Exception.Message\n"
                "    exit 1\n"
                "}\n",
                encoding="utf-8",
            )
            arguments = [
                PWSH,
                "-NoProfile",
                "-File",
                str(probe),
                str(root),
                str(Path(root).resolve() if expected_root is None else expected_root),
                str(registration),
            ]
            if after_snapshot is None:
                return subprocess.run(
                    arguments,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
            process = subprocess.Popen(
                arguments,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            first_lines = queue.Queue()
            reader = threading.Thread(
                target=lambda: first_lines.put(process.stdout.readline()), daemon=True
            )
            reader.start()
            try:
                first_line = first_lines.get(timeout=5)
                after_snapshot(registration)
                stdout, stderr = process.communicate(timeout=5)
            except BaseException:
                process.kill()
                process.communicate()
                raise
            reader.join(timeout=1)
            return subprocess.CompletedProcess(
                arguments,
                process.returncode,
                first_line + stdout,
                stderr,
            )

    def test_installer_execution_remains_hosted_native_only(self):
        self.assertIn("$env:GITHUB_ACTIONS -cne 'true'", self.host_selector)
        self.assertIn("$env:RUNNER_ENVIRONMENT -cne 'github-hosted'", self.host_selector)
        self.assertIn("$env:RUNNER_OS -cne 'Windows'", self.host_selector)
        self.assertIn("switch -CaseSensitive ($env:RUNNER_ARCH)", self.host_selector)
        self.assertIn("'X64' { return 'x86_64' }", self.host_selector)
        self.assertIn("'ARM64' { return 'arm64' }", self.host_selector)
        self.assertIn("default { return $null }", self.host_selector)
        self.assertIn("param([switch]$AcceptanceOnly)", self.script)
        self.assertIn("if (!$AcceptanceOnly)", self.script)
        compile_block = self.script.split("if (!$AcceptanceOnly)", 1)[1].split(
            "# Never run Setup", 1
        )[0]
        self.assertIn("Get-Command ISCC.exe", compile_block)
        self.assertIn("foreach ($arch in 'arm64', 'x86_64')", compile_block)
        self.assertIn(
            "$nativeArchitecture = Get-HostedInstallerArchitecture", self.script
        )
        self.assertIn("if ($null -eq $nativeArchitecture)", self.script)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_hosted_architecture_selector_rejects_untrusted_contexts(self):
        with TemporaryDirectory() as temporary:
            probe = Path(temporary) / "selector.ps1"
            probe.write_text(
                "$env:GITHUB_ACTIONS = $args[0]\n"
                "$env:RUNNER_ENVIRONMENT = $args[1]\n"
                "$env:RUNNER_OS = $args[2]\n"
                "$env:RUNNER_ARCH = $args[3]\n"
                + self.host_selector
                + "\n$result = Get-HostedInstallerArchitecture\n"
                "if ($null -eq $result) { '<none>' } else { $result }\n",
                encoding="utf-8",
            )
            cases = (
                (("true", "github-hosted", "Windows", "X64"), "x86_64"),
                (("true", "github-hosted", "Windows", "ARM64"), "arm64"),
                (("false", "github-hosted", "Windows", "X64"), "<none>"),
                (("true", "self-hosted", "Windows", "ARM64"), "<none>"),
                (("true", "github-hosted", "Linux", "ARM64"), "<none>"),
                (("true", "github-hosted", "Windows", "x64"), "<none>"),
                (("true", "github-hosted", "Windows", "RISCV64"), "<none>"),
            )
            for arguments, expected in cases:
                with self.subTest(arguments=arguments):
                    result = subprocess.run(
                        [PWSH, "-NoProfile", "-File", str(probe), *arguments],
                        check=False,
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip(), expected)

    def test_uninstall_wait_is_bounded_and_reports_relative_residue(self):
        self.assertIn("[Diagnostics.Stopwatch]::StartNew()", self.script)
        self.assertIn(
            "Wait-UninstallCleanup $installDir $expectedInstallRoot "
            "$uninstallRegistration 15000 250",
            self.script,
        )
        self.assertIn("Start-Sleep -Milliseconds ([Math]::Min", self.script)
        self.assertIn("$visited -gt 4096", self.script)
        self.assertIn("$relative.Length -gt 1024", self.script)
        self.assertIn("[\\p{Cc}\\p{Cf}\\p{Zl}\\p{Zp}]", self.script)
        self.assertIn("[IO.Path]::GetRelativePath($rootFull, $itemFull)", self.script)
        self.assertIn("[Array]::Sort($paths, [StringComparer]::Ordinal)", self.script)
        self.assertIn("[int]$MaxPaths = 20", self.script)
        self.assertIn("Immediate uninstall residue", self.script)
        self.assertIn("Persistent uninstall residue", self.script)
        self.assertIn("$omitted omitted", self.script)

    def test_residue_check_rejects_links_and_checks_registration(self):
        self.assertIn("[IO.FileAttributes]::ReparsePoint", self.script)
        self.assertIn("$itemFull.StartsWith($rootPrefix", self.script)
        self.assertIn("[IO.Path]::IsPathRooted($relative)", self.script)
        self.assertIn("unexpected-root:.", self.script)
        self.assertIn("reparse:.", self.script)
        self.assertIn("inspection-error:.", self.script)
        self.assertIn("$entries['.'] = 'directory'", self.script)
        self.assertIn(
            "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\"
            "io.github.fantuz.adamcontroller_is1",
            self.script,
        )
        self.assertIn("HKCU:\\Software\\fantuz\\ADAM Controller", self.script)
        self.assertIn(
            "Assert-UninstallRegistration $uninstallRegistration $uninstall $version",
            self.script,
        )
        self.assertIn("Get-ItemPropertyValue -LiteralPath $Key -Name DisplayVersion", self.script)
        self.assertEqual(self.script.count("Remove-Item"), 1)
        self.assertIn("Remove-Item -LiteralPath $savedNotice", self.script)
        self.assertIn(
            "Wait-UninstallCleanup $installDir $expectedInstallRoot "
            "$uninstallRegistration 15000 250\nAssert-DemoPreference 0",
            self.script,
        )
        diagnostic = self.script.split("function Get-UninstallResidue", 1)[1].split(
            "function Assert-UninstallRegistration", 1
        )[0]
        self.assertNotIn("Remove-Item", diagnostic)

    def test_diagnostics_do_not_echo_host_paths(self):
        diagnostic = self.script.split("function Write-UninstallResidue", 1)[1].split(
            "function Assert-DemoPreference", 1
        )[0]
        for value in ("$Root", "$ExpectedRoot", "$RegistrationKey", "$itemFull"):
            self.assertNotIn(f'Write-Host "{value}', diagnostic)
            self.assertNotIn(f'Write-Host "${{{value[1:]}}}', diagnostic)
        self.assertIn("registration=$registration", diagnostic)
        self.assertIn("paths=$details", diagnostic)

    def test_pr_job_runs_diagnostic_without_entering_release_publish(self):
        installers = self.workflow.split("  installers:", 1)[1].split(
            "  windows_arm64_acceptance:", 1
        )[0]
        arm64 = self.workflow.split("  windows_arm64_acceptance:", 1)[1].split(
            "  publish:", 1
        )[0]
        publish = self.workflow.split("  publish:", 1)[1]
        self.assertIn("runs-on: windows-latest", installers)
        self.assertIn("./packaging/windows.ps1", installers)
        self.assertIn("runs-on: windows-11-arm", arm64)
        self.assertIn("needs: installers", arm64)
        self.assertIn("architecture: arm64", arm64)
        self.assertIn("name: installers", arm64)
        self.assertIn("path: installers", arm64)
        self.assertIn("./packaging/windows.ps1 -AcceptanceOnly", arm64)
        self.assertNotIn("actions/upload-artifact", arm64)
        self.assertIn("needs: [installers, windows_arm64_acceptance]", publish)
        self.assertIn("github.event_name == 'push'", publish)
        self.assertIn("startsWith(github.event.head_commit.message, 'Release v')", publish)

    def test_upgrade_inputs_are_architecture_and_release_bound(self):
        self.assertIn("windows_upgrade_v391_arm64.json", self.script)
        self.assertIn("windows_upgrade_v391_x86_64.json", self.script)
        self.assertIn("(Join-Path $payload 'installation.json') $version", self.script)
        self.assertIn("/DUpgradeDeleteInclude=$upgradeDeleteInclude", self.script)
        self.assertIn("/DUpgradeCodeInclude=$upgradeCodeInclude", self.script)
        self.assertIn("[InstallDelete]\n#include UpgradeDeleteInclude", self.installer)
        self.assertIn("#include UpgradeCodeInclude", self.installer)
        self.assertNotIn('#include "{#Upgrade', self.installer)

    def test_upgrade_preflight_fails_closed_before_exact_cleanup(self):
        for value in (
            "CleanupV391Enabled := False;",
            "function PrepareToInstall",
            "RegQueryStringValue(HKCU, UninstallKey, 'DisplayVersion'",
            "RegQueryStringValue(HKCU, UninstallKey, 'InstallLocation'",
            "RegQueryStringValue(HKCU, UninstallKey, 'UninstallString'",
            "DisplayVersion = '3.9.1'",
            "DisplayVersion <> '4.2.5'",
            "GetSHA256OfFile(InventoryPath)",
            "GetSHA256OfFile(TargetPath)",
            "FileAttributeReparsePoint",
            "CleanupV391Enabled := True;",
            "upgrade preflight raised an exception and failed closed",
            "could not be safely verified",
        ):
            self.assertIn(value, self.installer)
        preflight = self.installer.split("function PrepareToInstall", 1)[1].split(
            "procedure InitializeWizard", 1
        )[0]
        self.assertLess(
            preflight.index("Result := ValidateV391Upgrade(AppRoot)"),
            preflight.index("CleanupV391Enabled := True"),
        )
        self.assertIn("except", preflight)
        self.assertNotIn("GetExceptionMessage", preflight)

    def test_hosted_upgrade_checks_public_predecessor_and_preservation(self):
        for architecture, checksum in (
            (
                "arm64",
                "b43803f13a49f8d3a7460a5ce6828edcf2b0c25cdf36110cacb7bd0cec57e713",
            ),
            (
                "x86_64",
                "20cbc0742931b401a334406f87c9e857ab0a6e740c95f08fadf5b2e960091a93",
            ),
        ):
            self.assertIn(
                f"ADAM-Controller-3.9.1-windows-{architecture}-setup.exe",
                self.script,
            )
            self.assertIn(checksum, self.script)
        for value in (
            "Invoke-InstallerCheck $predecessorSetup",
            "Assert-ExactInstalledPayload",
            "adam_controller.yaml",
            "recorder.html",
            "upgradeSentinel",
            "Upgrade retained a reviewed obsolete v3.9.1 runtime file.",
            "Wait-PreservedExports",
            "preserved both exports",
        ):
            self.assertIn(value, self.script)
        hosted = self.script.split(
            "$nativeArchitecture = Get-HostedInstallerArchitecture", 1
        )[1]
        self.assertIn(
            '"ADAM-Controller-$version-windows-$nativeArchitecture-setup.exe"',
            hosted,
        )
        self.assertIn("$nativeTarget = $targets[$nativeArchitecture]", hosted)
        self.assertIn("$nativeTarget.PredecessorName", hosted)
        self.assertIn("$nativeTarget.PredecessorSha256", hosted)
        self.assertIn("$nativeTarget.Upgrade", hosted)
        self.assertIn("The expected native installer artifact is missing or unsafe.", hosted)
        self.assertGreaterEqual(
            hosted.count("Assert-ExecutableArchitecture $gui $nativeTarget.Machine"), 2
        )
        self.assertGreaterEqual(
            hosted.count("Assert-ExecutableArchitecture $cli $nativeTarget.Machine"), 2
        )
        self.assertNotIn("$targets.x86_64", hosted)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_passes_for_absent_root(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "already-removed"
            result = self.run_probe(root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("filesystem=0 registration=absent paths=<none>", result.stdout)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_reports_persistent_relative_path_and_fails(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "install"
            leftover = root / "nested" / "left.txt"
            leftover.parent.mkdir(parents=True)
            leftover.write_text("left", encoding="utf-8")
            result = self.run_probe(root, timeout=1000, poll=25)
            absolute = str(root.resolve())
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("product:nested/left.txt", result.stdout)
        self.assertIn("Uninstall cleanup remained incomplete after 1000 ms.", result.stdout)
        self.assertNotIn(absolute, result.stdout + result.stderr)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_reports_reparse_without_following_target(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "install"
            target = Path(temporary) / "target"
            link = root / "linked"
            root.mkdir()
            target.mkdir()
            (target / "outside.txt").write_text("outside", encoding="utf-8")
            junction_script = Path(temporary) / "junction.ps1"
            junction_script.write_text(
                "param([string]$Link, [string]$Target)\n"
                "New-Item -ItemType Junction -Path $Link -Target $Target "
                "-ErrorAction Stop | Out-Null\n",
                encoding="utf-8",
            )
            made = subprocess.run(
                [
                    PWSH,
                    "-NoProfile",
                    "-File",
                    str(junction_script),
                    str(link),
                    str(target),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if made.returncode != 0:
                self.skipTest("Junction creation is unavailable")
            result = self.run_probe(root, timeout=1000, poll=25)
            target_path = str(target.resolve())
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("reparse:linked", result.stdout)
        self.assertNotIn("outside.txt", result.stdout + result.stderr)
        self.assertNotIn(target_path, result.stdout + result.stderr)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_rejects_unicode_format_name_without_leaking_it(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "install"
            root.mkdir()
            unsafe_name = "private-\u202edo-not-log.txt"
            try:
                (root / unsafe_name).write_text("unsafe", encoding="utf-8")
            except OSError:
                self.skipTest("Unicode format filename is unavailable")
            result = self.run_probe(root, timeout=1000, poll=25)
            absolute = str(root.resolve())
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("inspection-error:.", result.stdout)
        self.assertNotIn(unsafe_name, result.stdout + result.stderr)
        self.assertNotIn("do-not-log", result.stdout + result.stderr)
        self.assertNotIn(absolute, result.stdout + result.stderr)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_rejects_root_regular_file(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "install"
            root.write_text("not a directory", encoding="utf-8")
            result = self.run_probe(root, timeout=50, poll=10)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("unexpected-root:.", result.stdout)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_fails_closed_for_root_identity_mismatch(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "install"
            root.mkdir()
            result = self.run_probe(
                root,
                timeout=50,
                poll=10,
                expected_root=root.parent / "different-root",
            )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("inspection-error:.", result.stdout)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_rejects_empty_install_root(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "install"
            root.mkdir()
            result = self.run_probe(root, timeout=50, poll=10)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("directory:.", result.stdout)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_fails_for_persistent_registration(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "already-removed"
            result = self.run_probe(root, registration_present=True)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("filesystem=0 registration=present paths=<none>", result.stdout)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_waits_for_transient_registration(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "already-removed"
            result = self.run_probe(
                root,
                timeout=1000,
                poll=25,
                registration_present=True,
                after_snapshot=lambda registration: registration.unlink(),
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("filesystem=0 registration=present paths=<none>", result.stdout)
        self.assertIn("Uninstall cleanup completed after", result.stdout)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_allows_only_bounded_transient_removal(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "install"
            root.mkdir()
            leftover = root / "unins000.dat"
            leftover.write_text("transient", encoding="utf-8")
            result = self.run_probe(
                root,
                timeout=2000,
                poll=25,
                after_snapshot=lambda _: (leftover.unlink(), root.rmdir()),
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("inno:unins000.dat", result.stdout)
        self.assertIn("Uninstall cleanup completed after", result.stdout)

    @unittest.skipUnless(PWSH, "PowerShell is unavailable")
    def test_probe_caps_persistent_evidence(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "install"
            root.mkdir()
            for number in range(25):
                (root / f"left-{number:02}.txt").write_text("left", encoding="utf-8")
            result = self.run_probe(root, timeout=1000, poll=25)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("filesystem=25", result.stdout)
        self.assertIn("(5 omitted)", result.stdout)


if __name__ == "__main__":
    unittest.main()
