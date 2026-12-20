"""Local HTTPS. One in-memory issuer per desktop session, fresh keys per listener."""

import ipaddress
import secrets
import ssl
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

_issuer_lock = threading.Lock()
_issuer = None


def _authority(now):
    """Keep the signer in this process only. Leave all client trust decisions external."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec

    global _issuer
    with _issuer_lock:
        if _issuer and now + timedelta(hours=1) < _issuer[1].not_valid_after_utc:
            return _issuer
        private = ec.generate_private_key(ec.SECP256R1())
        title = "ADAM Controller session " + secrets.token_hex(5)
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, title)])
        root = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(private.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=7))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(private.public_key()), False)
            .add_extension(
                x509.KeyUsage(False, False, False, False, False, True, True, False, False), True
            )
            .sign(private, hashes.SHA256())
        )
        _issuer = private, root
        return _issuer


def public_issuer(context):
    """Return only the public certificate that signed this particular listener."""
    return getattr(context, "session_issuer_der", None)


def make_context(host, cert=None, key=None):
    """Load an optional operator identity or create an independent server key."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    address = ipaddress.IPv4Address(host)
    if bool(cert) != bool(key):
        raise ValueError("Choose both the certificate chain and its private key.")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    now = datetime.now(timezone.utc)
    if cert:
        if Path(cert).stat().st_size > 262144 or Path(key).stat().st_size > 262144:
            raise ValueError("Use PEM files smaller than 256 KiB.")
        leaf = x509.load_pem_x509_certificate(Path(cert).read_bytes())
        try:
            names = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        except x509.ExtensionNotFound:
            raise ValueError("Certificate needs the selected IP address in its SAN.") from None
        if address not in names.get_values_for_type(x509.IPAddress):
            raise ValueError("Certificate does not cover this IP address.")
        if not leaf.not_valid_before_utc <= now < leaf.not_valid_after_utc:
            raise ValueError("Certificate is outside its validity period.")
        ctx.load_cert_chain(str(cert), str(key), password=lambda: b"")
    else:
        if not (address.is_private or address.is_loopback) or address.is_unspecified:
            raise ValueError("Use a loopback or private address for automatic HTTPS.")
        issuer_key, issuer = _authority(now)
        private = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "ADAM Controller")])
        names = [x509.IPAddress(address)]
        if address == ipaddress.IPv4Address("127.0.0.1"):
            names.append(x509.DNSName("localhost"))
        leaf = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(issuer.subject)
            .public_key(private.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(issuer.not_valid_after_utc)
            .add_extension(x509.SubjectAlternativeName(names), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .add_extension(
                x509.KeyUsage(True, False, False, False, False, False, False, False, False), True
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), False
            )
            .sign(issuer_key, hashes.SHA256())
        )
        ctx.session_issuer_der = issuer.public_bytes(serialization.Encoding.DER)
        password = secrets.token_bytes(32).hex().encode("ascii")
        with tempfile.TemporaryDirectory() as folder:
            pem = Path(folder, "listener.pem")
            pem.write_bytes(
                leaf.public_bytes(serialization.Encoding.PEM)
                + private.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.BestAvailableEncryption(password),
                )
            )
            ctx.load_cert_chain(str(pem), password=password)
    return ctx, leaf.fingerprint(hashes.SHA256()).hex()


def qr_matrix(url):
    import qrcode

    qr = qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(url)
    qr.make(fit=True)
    return qr.get_matrix()
