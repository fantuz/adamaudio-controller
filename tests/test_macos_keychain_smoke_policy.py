import json
import os
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.serialization import pkcs12

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "build.yml"
SCRIPT = ROOT / "packaging" / "macos_keychain_smoke.sh"
HELPER = ROOT / "packaging" / "macos_keychain_smoke.py"
SPEC = spec_from_file_location("macos_keychain_smoke", HELPER)
smoke = module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


class MacosKeychainSmokePolicy(unittest.TestCase):
    def test_workflow_runs_smoke_before_native_and_full_tests(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        desktop = workflow.split("  desktop:", 1)[1].split("\n  installers:", 1)[0]
        tls = desktop.index("- name: Preflight macOS TLS dependency")
        integration = desktop.index(
            "- name: Smoke-test the macOS temporary signing keychain"
        )
        native = desktop.index(
            "- name: Compile and test the native macOS preview contract"
        )
        full = desktop.index("- name: Run offline tests")
        self.assertLess(tls, integration)
        self.assertLess(integration, native)
        self.assertLess(integration, full)
        step = desktop[integration:native]
        self.assertIn("if: runner.os == 'macOS'", step)
        self.assertIn("run: bash packaging/macos_keychain_smoke.sh", step)
        self.assertEqual(desktop.count("name: macos-"), 2)

    def test_shell_reuses_production_lifecycle_without_secrets_or_trust_changes(self):
        source = SCRIPT.read_text(encoding="utf-8")
        helper = HELPER.read_text(encoding="utf-8")
        for required in (
            'source "$script_dir/apple_keychain_search.sh"',
            "snapshot_apple_user_keychains",
            "activate_apple_user_keychain",
            "restore_before_apple_keychain_delete",
            "set-key-partition-list",
            "--timestamp=none",
            "--extract-certificates",
            "default-keychain -d user",
            'select_apple_identity.py" materialize-probe',
            'macos_keychain_smoke.py" verify-materialized',
            '"$private/search-before.json.active.expected"',
            '"$private/search-before.json.restore.emit"',
            "ADAM_MACOS_KEYCHAIN_SMOKE phase=complete predicate=passed "
            "cleanup=completed",
        ):
            self.assertIn(required, source)
        for forbidden in (
            "APPLE_CERTIFICATE_P12",
            "APPLE_CERTIFICATE_PASSWORD",
            "APPLE_API_KEY_P8",
            "APPLE_SIGN_ID",
            "add-trusted-cert",
            "default-keychain -s",
            "sudo ",
            "security_tool=security",
            "set -x",
        ):
            self.assertNotIn(forbidden, source)
        self.assertNotIn("shutil.copy2", helper)
        self.assertNotIn("copyfileobj", helper)
        self.assertNotRegex(source, r"\$\{[^}]+(?:\^\^|,,)\}")
        self.assertLess(source.index("probe_adhoc"), source.index("probe_identity"))
        self.assertLess(source.index("probe_identity"), source.index("phase=restore"))

    def test_ephemeral_pkcs12_and_public_metadata_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundle = root / "identity.p12"
            metadata = root / "identity.json"
            password = "a" * 64
            with patch.dict(os.environ, {"ADAM_SMOKE_P12_PASSWORD": password}):
                smoke.generate(bundle, metadata)
            key, certificate, additional = pkcs12.load_key_and_certificates(
                bundle.read_bytes(), password.encode("ascii")
            )
            self.assertIsNotNone(key)
            self.assertIsNotNone(certificate)
            self.assertEqual(additional, [])
            public = json.loads(metadata.read_text(encoding="ascii"))
            self.assertEqual(public["format"], smoke.FORMAT)
            self.assertRegex(public["sha1"], r"^[0-9A-F]{40}$")
            self.assertRegex(public["sha256"], r"^[0-9A-F]{64}$")
            pem = root / "identity.pem"
            pem.write_bytes(certificate.public_bytes(smoke.serialization.Encoding.PEM))
            der = root / "identity.der"
            der.write_bytes(certificate.public_bytes(smoke.serialization.Encoding.DER))
            smoke.verify_certificate(metadata, pem, "pem")
            smoke.verify_certificate(metadata, der, "der")
            inventory = root / "inventory.txt"
            inventory.write_text(
                f'  1) {public["sha1"]} "{smoke.COMMON_NAME}"\n'
                "     1 identities found\n",
                encoding="utf-8",
            )
            smoke.verify_inventory(metadata, inventory)
            inventory.write_text(
                f'  1) {public["sha1"]} "{smoke.COMMON_NAME}" '
                "(CSSMERR_TP_NOT_TRUSTED)\n"
                "     1 identities found\n",
                encoding="utf-8",
            )
            smoke.verify_inventory(metadata, inventory)

    def test_search_readback_requires_temp_first_and_exact_original_order(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            keychain = root / "smoke.keychain-db"
            before = root / "before.json"
            active = root / "active.json"
            original = [
                "/Users/runner/login.keychain-db",
                "/A path/second.keychain-db",
            ]
            before.write_text(json.dumps(original), encoding="utf-8")
            active.write_text(json.dumps([str(keychain), *original]), encoding="utf-8")
            smoke.verify_search(before.resolve(), active.resolve(), keychain.resolve())
            active.write_text(json.dumps([*original, str(keychain)]), encoding="utf-8")
            with self.assertRaises(ValueError):
                smoke.verify_search(before.resolve(), active.resolve(), keychain.resolve())

    def test_fresh_inode_verifier_rejects_mode_or_metadata_drift(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source"
            destination = root / "probe"
            source.write_bytes(b"fresh fixture")
            destination.write_bytes(source.read_bytes())
            destination.chmod(0o700)
            with patch.object(smoke.stat, "S_IMODE", return_value=0o700):
                smoke.verify_materialized(source.resolve(), destination.resolve())
            with patch.object(smoke.stat, "S_IMODE", return_value=0o755):
                with self.assertRaises(ValueError):
                    smoke.verify_materialized(source.resolve(), destination.resolve())


if __name__ == "__main__":
    unittest.main()
