import base64
import os
import stat
import subprocess
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "packaging" / "apple_secret_material.py"
SPEC = spec_from_file_location("adam_apple_secret_material", SCRIPT)
material = module_from_spec(SPEC)
SPEC.loader.exec_module(material)


def der_sequence(payload: bytes = b"\x02\x01\x00\x04\x03key") -> bytes:
    return bytes((0x30, len(payload))) + payload


def encoded(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def pem(value: bytes) -> str:
    body = encoded(value)
    return f"{material.P8_BEGIN}\n{body}\n{material.P8_END}\n"


class AppleSecretMaterialTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.der = der_sequence()
        self.pem = pem(self.der)

    def test_p12_accepts_base64_with_ascii_whitespace_and_complete_der(self):
        value = " \n" + encoded(self.der)[:4] + "\t" + encoded(self.der)[4:] + "\r\n"
        self.assertEqual(material.decode_p12(value), self.der)

    def test_p12_rejects_wrong_or_broken_material(self):
        cases = (
            "not base64!",
            self.pem,
            encoded(b"not DER"),
            encoded(b"\x30\x02\x05\x00"),
            encoded(b"\x30\x05abc"),
            encoded(b"\x30\x81\x01x"),
            encoded(encoded(self.der).encode("ascii")),
            encoded(self.der) + "\x00",
            "A" * (material.MAX_SECRET_CHARS + 1),
        )
        for value in cases:
            with self.subTest(value=value[:20]), self.assertRaisesRegex(
                ValueError, "material rejected"
            ):
                material.decode_p12(value)

    def test_p8_accepts_raw_base64_missing_newline_and_crlf(self):
        values = (
            self.pem,
            self.pem.rstrip("\n"),
            self.pem.replace("\n", "\r\n"),
            encoded(self.pem.encode("ascii")),
            "\n".join(
                (
                    encoded(self.pem.encode("ascii"))[:12],
                    encoded(self.pem.encode("ascii"))[12:],
                )
            ),
        )
        for value in values:
            with self.subTest(kind=value[:20]):
                self.assertEqual(material.decode_p8(value), self.pem.encode("ascii"))

    def test_p8_rejects_extra_text_wrong_pem_double_base64_and_garbage(self):
        certificate = self.pem.replace("PRIVATE KEY", "CERTIFICATE")
        cases = (
            "prefix\n" + self.pem,
            self.pem + "suffix\n",
            certificate,
            encoded(encoded(self.pem.encode("ascii")).encode("ascii")),
            f"{material.P8_BEGIN}\n@@@@\n{material.P8_END}\n",
            f"{material.P8_BEGIN}\n{encoded(b'not DER')}\n{material.P8_END}\n",
            f"{material.P8_BEGIN}\n{encoded(self.der)}\n",
            self.pem.replace("\n", "\r", 1),
            self.pem.replace("\n", "\v", 1),
            self.pem + "\x00",
            "A" * (material.MAX_SECRET_CHARS + 1),
        )
        for value in cases:
            with self.subTest(value=value[:20]), self.assertRaisesRegex(
                ValueError, "material rejected"
            ):
                material.decode_p8(value)

    def test_identifiers_are_exact_and_emit_nothing(self):
        material.validate_identifiers("AB12CD34EF", "d3b00b4d-a4a5-4e28-8045-c31b4d9bcf4c")
        for key_id, issuer in (
            ("short", "d3b00b4d-a4a5-4e28-8045-c31b4d9bcf4c"),
            ("ab12cd34ef", "d3b00b4d-a4a5-4e28-8045-c31b4d9bcf4c"),
            ("AB12CD34EF", "not-a-uuid"),
            ("AB12CD34EF", " D3B00B4D-A4A5-4E28-8045-C31B4D9BCF4C"),
        ):
            with self.subTest(key_id=key_id, issuer=issuer), self.assertRaisesRegex(
                ValueError, "material rejected"
            ):
                material.validate_identifiers(key_id, issuer)

    def test_owner_only_atomic_output_never_replaces_a_path(self):
        output = self.folder / "key.p8"
        material.write_new(output, self.pem.encode("ascii"))
        self.assertEqual(output.read_bytes(), self.pem.encode("ascii"))
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
        with self.assertRaisesRegex(ValueError, "material rejected"):
            material.write_new(output, b"replacement")
        self.assertEqual(output.read_bytes(), self.pem.encode("ascii"))
        self.assertEqual(list(self.folder.glob(".key.p8.*.tmp")), [])

    def test_output_rejects_relative_and_linked_paths(self):
        with self.assertRaisesRegex(ValueError, "material rejected"):
            material.write_new(Path("relative.p8"), b"fixture")
        target = self.folder / "target"
        target.write_bytes(b"original")
        linked = self.folder / "linked"
        try:
            linked.symlink_to(target)
        except (OSError, NotImplementedError):
            return
        with self.assertRaisesRegex(ValueError, "material rejected"):
            material.write_new(linked, b"replacement")
        self.assertEqual(target.read_bytes(), b"original")

    def run_cli(self, command: str, value_name: str, value: str, *extra: str):
        environment = {
            **os.environ,
            value_name: value,
            "APPLE_API_KEY_ID": "AB12CD34EF",
            "APPLE_API_ISSUER": "d3b00b4d-a4a5-4e28-8045-c31b4d9bcf4c",
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), command, *extra],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_cli_reads_environment_and_never_prints_values(self):
        p12_canary = encoded(self.der)
        p12 = self.folder / "identity.p12"
        result = self.run_cli("p12", "APPLE_CERTIFICATE_P12", p12_canary, str(p12))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((result.stdout, result.stderr, p12.read_bytes()), ("", "", self.der))

        p8_canary = encoded(self.pem.encode("ascii"))
        p8 = self.folder / "notary.p8"
        result = self.run_cli("p8", "APPLE_API_KEY_P8", p8_canary, str(p8))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (result.stdout, result.stderr, p8.read_bytes()),
            ("", "", self.pem.encode("ascii")),
        )

        bad_canary = "PRIVATE-CANARY-NOT-A-KEY"
        failed = self.run_cli("p8", "APPLE_API_KEY_P8", bad_canary, str(self.folder / "bad"))
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(failed.stdout, "")
        self.assertEqual(failed.stderr, material.ERROR + "\n")
        self.assertNotIn(bad_canary, failed.stderr)

        identifiers = self.run_cli("identifiers", "APPLE_API_KEY_P8", p8_canary)
        self.assertEqual(
            (identifiers.returncode, identifiers.stdout, identifiers.stderr),
            (0, "", ""),
        )


if __name__ == "__main__":
    unittest.main()
