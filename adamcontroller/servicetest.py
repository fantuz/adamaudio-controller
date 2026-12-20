"""Disposable HTTPS services. Never contact a configured service or send a command."""

import errno
import hashlib
import json
import re
import secrets
import socket
import ssl
from dataclasses import dataclass
from enum import Enum
from http.client import HTTPSConnection
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from . import __version__
from .automation import HOST, Gateway, HttpServer
from .homeassistant import home_assistant_dashboard, home_assistant_yaml
from .phone import PhoneServer
from .phonecert import make_context, public_issuer
from .remote import Remote, RemoteServer


class Service(Enum):
    LOCAL = "Local automation"
    STUDIO = "Studio"
    BROWSER = "Browser remote"
    PHONE = "Phone pairing"


DEFAULT_PORTS = dict(zip(Service, (8765, 8766, 0, 8767), strict=True))


class Port(Enum):
    FREE = "Available now"
    AUTO = "Automatic"
    INVALID = "Use 1024–65535"
    DUPLICATE = "Duplicate port"
    BUSY = "In use"
    BLOCKED = "In use or blocked"
    ERROR = "Cannot bind"


def port_check(service, ports):
    """A momentary bind only. Never query the process already using a port."""
    port = ports[service]
    if type(port) is not int:
        return Port.INVALID
    if service is Service.BROWSER and port == 0:
        return Port.AUTO
    if not 1024 <= port <= 65535:
        return Port.INVALID
    if list(ports.values()).count(port) > 1:
        return Port.DUPLICATE
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind((HOST, port))
    except OSError as exc:
        code = getattr(exc, "winerror", None) or exc.errno
        if code in (errno.EADDRINUSE, 10048):
            return Port.BUSY
        if code in (errno.EACCES, errno.EPERM, 10013):
            return Port.BLOCKED
        return Port.ERROR
    return Port.FREE


class Result(Enum):
    PASSED = "Verified · key rotated"
    IDENTITY = "Certificate invalid · check clock and TLS"
    AUTH = "Authentication or status check failed"
    ROTATION = "Repeated certificate or key"
    TIMEOUT = "Timed out · retry"
    FAILED = "Service unavailable · check TLS and temporary storage"


@dataclass(frozen=True)
class Certificate:
    fingerprint: str
    public_key: bytes
    expires: str
    protocol: str


@dataclass(frozen=True)
class Check:
    port: Port
    result: Result
    certificate: Certificate | None = None


class _UnexpectedReply(ValueError):
    pass


class _Client:
    def __init__(self, port, context, fingerprint):
        self.port = port
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.tls.minimum_version = ssl.TLSVersion.TLSv1_2
        self.tls.load_verify_locations(cadata=public_issuer(context))
        self.fingerprint = fingerprint

    def request(self, route, *, token="", post=None, expected=200):
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization

        conn = HTTPSConnection(HOST, self.port, timeout=3, context=self.tls)
        try:
            conn.connect()
            der = conn.sock.getpeercert(binary_form=True)
            if hashlib.sha256(der).hexdigest() != self.fingerprint:
                raise ssl.SSLError("Unexpected HTTPS identity")
            leaf = x509.load_der_x509_certificate(der)
            self.certificate = Certificate(
                self.fingerprint,
                leaf.public_key().public_bytes(
                    serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
                ),
                leaf.not_valid_after_utc.strftime("%Y-%m-%d %H:%M UTC"),
                conn.sock.version(),
            )
            headers = {}
            if token:
                headers["Authorization"] = "Bearer " + token
            if post is None:
                conn.request("GET", route, headers=headers)
            else:
                headers.update(
                    {"Origin": f"https://{HOST}:{self.port}", "Content-Type": "application/json"}
                )
                conn.request("POST", route, json.dumps(post), headers)
            with conn.getresponse() as response:
                body = response.read(8193)
                if response.status != expected or len(body) > 8192:
                    raise _UnexpectedReply
                if expected == 200:
                    data = json.loads(body)
                    if not isinstance(data, dict):
                        raise _UnexpectedReply
                    return data
        finally:
            conn.close()


def _api(studio):
    target = secrets.token_hex(16) if studio else ""
    gateway = Gateway(False, target=target, ephemeral=True)
    server = HttpServer(gateway)
    try:
        server.start(diagnostic=True)
        client = _Client(server.port, server.context, server.fingerprint)
        route = gateway.http_base + "/status"
        client.request(route, expected=401)
        reading = dict(mode="demo", model="A7V", connected=True, left_db=-9.0, right_db=-8.5)
        if studio:
            reading["target_id"] = target
        gateway.publish(reading, monotonic())
        status = client.request(route, token=gateway.token)
        if status.get("controls") is not False or not reading.items() <= status.items():
            raise _UnexpectedReply
        return client.certificate
    finally:
        gateway.close()
        server.close()


def _browser():
    remote = Remote()
    server = RemoteServer(remote)
    try:
        server.start()
        client = _Client(server.port, server._context, server.fingerprint)
        client.request("/status", post={}, token="invalid", expected=401)
        paired = client.request("/pair", post={"invite": remote.invite()})
        status = client.request("/status", post={}, token=paired["token"])
        if status.get("permission") != "pending" or status.get("ready") is not False:
            raise _UnexpectedReply
        return client.certificate
    finally:
        server.close()


def _phone():
    context, pin = make_context(HOST)
    server = PhoneServer(HOST, 0, context, check_only=True)
    task = dict(stage="Before", mode="Check", zone="Desk", side="Left")
    try:
        server.configure(task)
        address = urlsplit(server.start().url)
        client = _Client(address.port, context, pin)
        client.request("/pair", post={}, token="invalid", expected=401)
        paired = client.request("/pair", post={}, token=address.fragment)
        status = client.request("/task", post={}, token=paired["session"])
        if status.get("task") != task:
            raise _UnexpectedReply
        return client.certificate
    finally:
        server.stop()


def cycle(service):
    """One real start, rejected credential, authorized read and shutdown."""
    if service is Service.BROWSER:
        return _browser()
    if service is Service.PHONE:
        return _phone()
    if service in (Service.LOCAL, Service.STUDIO):
        return _api(service is Service.STUDIO)
    raise ValueError("Unknown service")


def check_services(ports, stop, progress):
    """Run in the background. Stop at the next shutdown boundary."""
    if stop.is_set():
        return
    availability = {service: port_check(service, ports) for service in Service}
    keys, pins = set(), set()
    for service in Service:
        if stop.is_set():
            return
        port = availability[service]
        try:
            for _ in range(2):
                cert = cycle(service)
                if stop.is_set():
                    return
                if cert.public_key in keys or cert.fingerprint in pins:
                    check = Check(port, Result.ROTATION)
                    break
                keys.add(cert.public_key)
                pins.add(cert.fingerprint)
            else:
                check = Check(port, Result.PASSED, cert)
        except ssl.SSLError:
            check = Check(port, Result.IDENTITY)
        except (KeyError, _UnexpectedReply, json.JSONDecodeError):
            check = Check(port, Result.AUTH)
        except TimeoutError:
            check = Check(port, Result.TIMEOUT)
        except Exception:
            # Fail per service. Never relay a raw exception or credential to the GUI.
            check = Check(port, Result.FAILED)
        progress(service, check)


class Package(Enum):
    DASHBOARD = "Matches the local dashboard export · check entity IDs separately"
    LOCAL = "Matches local status package"
    LOCAL_COMMANDS = "Matches local package with Demo actions"
    LOCAL_PORT = "Local package uses a different port from the selection above"
    STUDIO = "Matches Studio status package"
    STUDIO_COMMANDS = "Matches Studio package with Demo actions"
    STUDIO_PORT = "Studio package uses a different port from the selection above"
    OTHER = "Different from this version’s export · review before use"
    ERROR = "Choose a readable UTF-8 package up to 128 KiB"


def validate_package(text, ports=None):
    """Match canonical controller exports without resolving YAML tags or fetching URLs."""
    if text == home_assistant_dashboard():
        return Package.DASHBOARD
    match = re.search(
        r'^  - resource: "https://127\.0\.0\.1:([1-9][0-9]{3,4})/v1(?:/studio/([a-f0-9]{32}))?/status"$',
        text,
        re.MULTILINE,
    )
    if not match or not 1024 <= int(match[1]) <= 65535:
        return Package.OTHER
    commands = "\nrest_command:\n" in text
    target = match[2] or ""
    expected = home_assistant_yaml(int(match[1]), commands, target=target)
    if text != expected:
        return Package.OTHER
    service = Service.STUDIO if target else Service.LOCAL
    if ports is not None and ports[service] != int(match[1]):
        return Package.STUDIO_PORT if target else Package.LOCAL_PORT
    if target:
        return Package.STUDIO_COMMANDS if commands else Package.STUDIO
    return Package.LOCAL_COMMANDS if commands else Package.LOCAL


def check_package(path, ports=None):
    try:
        file = Path(path)
        if file.is_file():
            with file.open("rb") as stream:
                data = stream.read(131073)
            if len(data) <= 131072:
                return validate_package(data.decode("utf-8-sig").replace("\r\n", "\n"), ports)
    except (OSError, ValueError):
        pass
    return Package.ERROR


def export_report(path, checks, package):
    """Closed vocabulary only. Exclude addresses, ports, fingerprints, files and traffic."""
    report = {
        "format": "adamcontroller-service-checks",
        "version": __version__,
        "schema": 1,
        "scope": "temporary-loopback",
        "checks": {
            service.name: {
                "port": Port(checks[service].port).name,
                "https": Result(checks[service].result).name,
            }
            for service in Service
            if service in checks
        },
        "package": Package(package).name if package is not None else "NOT_RUN",
    }
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
