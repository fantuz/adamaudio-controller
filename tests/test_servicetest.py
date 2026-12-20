"""Loopback only. Run the normal server implementations with disposable identities."""

import json
import os
import socket
import ssl
import tempfile
import unittest
from pathlib import Path
from threading import Event
from time import monotonic
from unittest.mock import patch

from adamcontroller import servicetest as services
from adamcontroller.automation import HOST, Gateway, HttpServer
from adamcontroller.homeassistant import home_assistant_dashboard, home_assistant_yaml
from adamcontroller.servicetest import (
    DEFAULT_PORTS,
    Certificate,
    Check,
    Package,
    Port,
    Result,
    Service,
    check_package,
    check_services,
    export_report,
    port_check,
    validate_package,
)


def run_services(ports=DEFAULT_PORTS):
    results = {}
    check_services(ports, Event(), results.__setitem__)
    return results


class ServiceTests(unittest.TestCase):
    def test_real_tls_restarts_ignore_operator_credentials_and_leave_listener_untouched(self):
        gateway = Gateway(False, ephemeral=True)
        self.addCleanup(gateway.close)
        server = HttpServer(gateway).start(diagnostic=True)
        self.addCleanup(server.close)
        original = server.fingerprint
        env = {
            "ADAM_CONTROLLER_TOKEN": "invalid",
            "ADAM_CONTROLLER_HTTPS_CERT": "private",
            "ADAM_STUDIO_HTTPS_KEY": "private",
        }
        with patch.dict(os.environ, env):
            ports = {**DEFAULT_PORTS, Service.LOCAL: server.port}
            checks = run_services(ports)
        self.assertEqual(set(checks), set(Service))
        self.assertIn(checks[Service.LOCAL].port, (Port.BUSY, Port.BLOCKED))
        self.assertEqual(checks[Service.BROWSER].port, Port.AUTO)
        for check in checks.values():
            self.assertIs(check.result, Result.PASSED)
            self.assertIn(check.certificate.protocol, ("TLSv1.2", "TLSv1.3"))
            self.assertIn("UTC", check.certificate.expires)
            self.assertEqual(len(check.certificate.fingerprint), 64)
        self.assertEqual(len({c.certificate.public_key for c in checks.values()}), 4)
        self.assertEqual(server.fingerprint, original)
        gateway.publish({"mode": "demo", "unchanged": True}, monotonic())
        client = services._Client(server.port, server.context, original)
        self.assertTrue(client.request("/v1/status", token=gateway.token)["unchanged"])

    def test_diagnostic_mode_requires_ephemeral_read_only_and_auto_port(self):
        self.enterContext(patch("adamcontroller.automation.access_token", return_value="a" * 48))
        for gateway, port in (
            (Gateway(False), 0),
            (Gateway(True, ephemeral=True), 0),
            (Gateway(False, ephemeral=True), 8765),
        ):
            server = HttpServer(gateway, port)
            self.addCleanup(server.close)
            self.addCleanup(gateway.close)
            with self.assertRaises(ValueError):
                server.start(diagnostic=True)

    def test_invalid_duplicate_and_busy_port_then_retry(self):
        local = Service.LOCAL
        for value in (-1, 0, 1, 80, 65536, "8765", True):
            self.assertIs(port_check(local, {local: value}), Port.INVALID)
        self.assertIs(port_check(local, {**DEFAULT_PORTS, local: 8767}), Port.DUPLICATE)
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            sock.listen()
            ports = {local: sock.getsockname()[1]}
            self.assertIn(port_check(local, ports), (Port.BUSY, Port.BLOCKED))
        self.assertIs(port_check(local, ports), Port.FREE)
        self.assertIs(port_check(local, ports), Port.FREE)

    def test_fingerprint_mismatch_stops_before_request(self):
        gateway = Gateway(False, ephemeral=True)
        self.addCleanup(gateway.close)
        server = HttpServer(gateway).start(diagnostic=True)
        self.addCleanup(server.close)
        client = services._Client(server.port, server.context, "0" * 64)
        with patch.object(services.HTTPSConnection, "request") as send:
            with self.assertRaises(ssl.SSLError):
                client.request("/v1/status", token=gateway.token)
            send.assert_not_called()

    def test_failures_isolated_and_raw_errors_never_returned(self):
        failures = (
            ssl.SSLError("private"),
            services._UnexpectedReply("private"),
            TimeoutError("private"),
            OSError("private"),
        )
        with patch.object(services, "cycle", side_effect=failures):
            checks = run_services()
        self.assertEqual(
            [check.result for check in checks.values()],
            [Result.IDENTITY, Result.AUTH, Result.TIMEOUT, Result.FAILED],
        )
        self.assertNotIn("private", repr(checks))

    def test_renewed_certificate_with_reused_key_fails(self):
        leaves = [Certificate(str(i), b"same", "now", "TLSv1.3") for i in range(8)]
        with patch.object(services, "cycle", side_effect=leaves):
            checks = run_services()
        self.assertTrue(all(c.result is Result.ROTATION for c in checks.values()))

    def test_cancel_during_first_start_skips_restart_and_later_services(self):
        stop = Event()

        def interrupt(service):
            stop.set()
            return Certificate("pin", b"key", "now", "TLSv1.3")

        with patch.object(services, "cycle", side_effect=interrupt) as cycle:
            check_services(DEFAULT_PORTS, stop, lambda *args: self.fail("partial result"))
            cycle.assert_called_once_with(Service.LOCAL)

    def test_bounded_package_comparison_rejects_edits_and_external_references(self):
        self.assertIs(validate_package(home_assistant_dashboard()), Package.DASHBOARD)
        for target, controls, result in (
            ("", False, Package.LOCAL),
            ("", True, Package.LOCAL_COMMANDS),
            ("a" * 32, False, Package.STUDIO),
            ("b" * 32, True, Package.STUDIO_COMMANDS),
        ):
            text = home_assistant_yaml(9443, controls, target=target)
            self.assertIs(validate_package(text), result)
            mismatch = Package.STUDIO_PORT if target else Package.LOCAL_PORT
            self.assertIs(validate_package(text, DEFAULT_PORTS), mismatch)
        for edit in (
            text.replace("127.0.0.1", "example.invalid"),
            text.replace("https://", "http://"),
            text.replace("!secret", "Bearer"),
            text.replace("9443", "99999"),
            text.replace("method: GET", "method: GET\n    verify_ssl: false"),
            text + "!include secrets.yaml",
        ):
            self.assertIs(validate_package(edit), Package.OTHER)
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / "package.yaml"
        self.assertIs(check_package(path), Package.ERROR)
        for invalid in (b"\xff", b"a" * 131073):
            path.write_bytes(invalid)
            self.assertIs(check_package(path), Package.ERROR)
        path.write_bytes(text.replace("\n", "\r\n").encode("utf-8-sig"))
        self.assertIs(check_package(path), Package.STUDIO_COMMANDS)

    def test_export_uses_only_enums_and_refuses_overwrite(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "report.json"
        cert = Certificate("private pin", b"private key", "private date", "private protocol")
        checks = {Service.LOCAL: Check(Port.BUSY, Result.PASSED, cert), "private": "other"}
        export_report(path, checks, Package.OTHER)
        body = path.read_text()
        self.assertNotIn("private", body)
        self.assertNotIn(HOST, body)
        self.assertEqual(json.loads(body)["checks"], {"LOCAL": {"port": "BUSY", "https": "PASSED"}})
        with self.assertRaises(FileExistsError):
            export_report(path, {}, None)
