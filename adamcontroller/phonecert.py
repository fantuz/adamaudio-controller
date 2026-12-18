"""Per-session TLS identity and local QR generation. Never install trust roots."""

import ipaddress
import ssl
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


def make_context(host, cert=None, key=None):
    """Load a matching PEM pair or create a short-lived development certificate."""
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
        private = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "ADAM Controller survey")])
        leaf = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(private.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(minutes=25))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(address)]), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .sign(private, hashes.SHA256())
        )
        with tempfile.TemporaryDirectory() as folder:
            pem = Path(folder, "survey.pem")
            pem.write_bytes(
                leaf.public_bytes(serialization.Encoding.PEM)
                + private.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            ctx.load_cert_chain(str(pem))
    return ctx, leaf.fingerprint(hashes.SHA256()).hex()


def qr_matrix(url):
    import qrcode

    qr = qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(url)
    qr.make(fit=True)
    return qr.get_matrix()
