"""Opt-in Edge pairing check. Run python -m tests.check_phone_browser in Windows Sandbox."""

import argparse
import base64
import hashlib
import json
import ssl
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from adamcontroller import phone
from adamcontroller.phonecert import make_context
from tests.check_remote_browser import find_browser

HOST = "127.0.0.1"

# Exercise the shipped page's own fetch handlers. Never click Enable microphone.
DRIVER = """
<script>
(async () => {
  const result = document.createElement('pre');
  result.id = 'result';
  document.body.append(result);
  const node = id => document.getElementById(id);
  if (!isSecureContext || location.hash || node('pair').hidden || !node('arm').hidden) return;
  await node('pair').onclick();
  if (node('badge').textContent !== 'Paired' || node('refresh').hidden || node('arm').hidden ||
      node('stage').textContent !== 'After · Guided' ||
      node('name').textContent !== 'Desk · Right' || node('peak').textContent !== 'Mic off') return;
  result.textContent = 'PASS';
})();
</script>
"""


def public_key_pin(port: int, fingerprint: str) -> str:
    """Validate the ephemeral leaf before trusting only this public key in the test profile."""
    pem = ssl.get_server_certificate((HOST, port), timeout=4)
    leaf = x509.load_pem_x509_certificate(pem.encode("ascii"))
    if leaf.fingerprint(hashes.SHA256()).hex() != fingerprint:
        raise SystemExit("Unexpected loopback certificate")
    key = leaf.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return base64.b64encode(hashlib.sha256(key).digest()).decode("ascii")


def check(browser: str) -> None:
    context, fingerprint = make_context(HOST)
    with ExitStack() as stack:
        page = phone.PAGE.replace(b"</html>", DRIVER.encode() + b"</html>")
        stack.enter_context(patch.object(phone, "PAGE", page))
        server = phone.PhoneServer(HOST, 0, context).start()
        stack.callback(server.stop)
        server.configure(dict(mode="Guided", zone="Desk", side="Right", stage="After"))
        pin = public_key_pin(urlsplit(server.url).port, fingerprint)
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        # Keep the single-use invitation out of process arguments, logs and browser output.
        start = tmp / "start.html"
        start.write_text(
            f"<script>location.replace({json.dumps(server.url)})</script>", encoding="utf-8"
        )
        try:
            run = subprocess.run(
                [
                    browser,
                    "--headless=new",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-background-networking",
                    "--disable-component-update",
                    "--disable-sync",
                    "--disable-extensions",
                    "--disable-gpu",
                    "--no-proxy-server",
                    "--deny-permission-prompts",
                    f"--user-data-dir={tmp / 'profile'}",
                    f"--ignore-certificate-errors-spki-list={pin}",
                    "--virtual-time-budget=3000",
                    "--dump-dom",
                    start.as_uri(),
                ],
                capture_output=True,
                timeout=60,
            )
        except subprocess.TimeoutExpired:
            raise SystemExit("Phone pairing timed out") from None
        if run.returncode or b'<pre id="result">PASS</pre>' not in run.stdout:
            raise SystemExit(f"Phone pairing failed (exit {run.returncode}). {server.progress()}")
        if server.url or not server.status().startswith("Paired") or server.poll() is not None:
            raise SystemExit("Unexpected recorder state")
        if not server.progress().startswith("Measurement requested"):
            raise SystemExit("No desktop measurement request")
    print("PASS phone HTTPS pairing, measurement heading and microphone off")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", default=find_browser(), help="Path to Edge or Chromium")
    args = parser.parse_args()
    if not args.browser:
        parser.error("Browser unavailable. Specify --browser PATH")
    check(args.browser)


if __name__ == "__main__":
    main()
