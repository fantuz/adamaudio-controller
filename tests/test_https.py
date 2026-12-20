"""TLS boundaries on loopback only. Each verified client has a private trust store."""

import hashlib
import http.client
import socket
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import serialization

from adamcontroller.automation import Gateway, HttpServer
from adamcontroller.phone import PhoneServer
from adamcontroller.phonecert import make_context, public_issuer
from adamcontroller.remote import Remote, RemoteServer
from adamcontroller.trustui import save_public

HOST = "127.0.0.1"


def client(server):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=public_issuer(server))
    return context


class ManagedHTTPS(unittest.TestCase):
    def test_independent_listener_keys_and_rotation(self):
        api = HttpServer(Gateway(False)).start()
        self.addCleanup(api.close)
        studio = HttpServer(Gateway(False)).start()
        self.addCleanup(studio.close)
        remote = RemoteServer(Remote()).start()
        self.addCleanup(remote.close)
        context, pin = make_context(HOST)
        phone = PhoneServer(HOST, 0, context, check_only=True).start()
        self.addCleanup(phone.stop)
        keys = set()
        for port, fingerprint in (
            (api.port, api.fingerprint),
            (studio.port, studio.fingerprint),
            (remote.port, remote.fingerprint),
            (urlsplit(phone.url).port, pin),
        ):
            with socket.create_connection((HOST, port), timeout=3) as sock:
                with client(context).wrap_socket(sock, server_hostname=HOST) as secure:
                    self.assertIn(secure.version(), ("TLSv1.2", "TLSv1.3"))
                    der = secure.getpeercert(True)
                    self.assertEqual(hashlib.sha256(der).hexdigest(), fingerprint)
                    leaf = x509.load_der_x509_certificate(der)
                    keys.add(leaf.public_key().public_numbers())
            with self.assertRaises((OSError, http.client.HTTPException)):
                plain = http.client.HTTPConnection(HOST, port, timeout=3)
                try:
                    plain.request("GET", "/")
                    plain.getresponse()
                finally:
                    plain.close()
        self.assertEqual(len(keys), 4)
        old = api.fingerprint
        api.close()
        api.start()
        self.assertNotEqual(api.fingerprint, old)
        self.assertEqual(public_issuer(context), public_issuer(api.context))

    def test_no_untrusted_or_wrong_host_access(self):
        api = HttpServer(Gateway(False)).start()
        self.addCleanup(api.close)
        for trust, host in (
            (ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT), HOST),
            (client(api.context), "another.invalid"),
        ):
            with socket.create_connection((HOST, api.port), timeout=3) as sock:
                with self.assertRaises(ssl.SSLCertVerificationError):
                    trust.wrap_socket(sock, server_hostname=host)
        verified = http.client.HTTPSConnection(
            HOST, api.port, context=client(api.context), timeout=3
        )
        self.addCleanup(verified.close)
        verified.request("GET", "/v1/status")
        self.assertEqual(verified.getresponse().status, 401)

    def test_export_and_temporary_key_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("tempfile.tempdir", folder):
                context, _ = make_context(HOST)
            self.assertFalse(list(Path(folder).iterdir()))
            der = public_issuer(context)
            for suffix in ("pem", "cer"):
                path = Path(folder) / ("public." + suffix)
                save_public(path, der)
                with self.assertRaises(FileExistsError):
                    save_public(path, der)
                expected = x509.load_der_x509_certificate(der).public_bytes(
                    serialization.Encoding.PEM if suffix == "pem" else serialization.Encoding.DER
                )
                self.assertEqual(expected, path.read_bytes())
        with patch("adamcontroller.phonecert._issuer", None):
            new_context, _ = make_context(HOST)
            self.assertNotEqual(der, public_issuer(new_context))

    def test_credential_error_never_opens_listener(self):
        for cause in (ImportError(), OSError("private-path"), ValueError()):
            api = HttpServer(Gateway(False))
            with patch("adamcontroller.automation.make_context", side_effect=cause):
                with self.assertRaisesRegex(RuntimeError, "HTTPS not started"):
                    api.start()
            self.assertIsNone(api._server)
            api.close()

    def test_explicit_identity_never_falls_back_or_exposes_the_key_path(self):
        for gateway, prefix in (
            (Gateway(False), "ADAM_CONTROLLER"),
            (Gateway(False, target="a" * 32), "ADAM_STUDIO"),
        ):
            with patch.dict("os.environ", {prefix + "_HTTPS_KEY": "private-path"}):
                api = HttpServer(gateway)
                with self.assertRaisesRegex(RuntimeError, prefix) as caught:
                    api.start()
                self.assertNotIn("private-path", str(caught.exception))
                self.assertIsNone(api._server)
