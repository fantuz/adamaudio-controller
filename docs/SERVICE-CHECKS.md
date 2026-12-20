# Services & Security

Open **Tools → Automation → Services & Security**, or use the shortcut on the
**Services** tab in [Connection checks](CONNECTION-CHECKS.md). It also works
with Demo disabled. Opening the window starts no listeners.

## Check this computer

1. Enter the TCP ports you intend to use or keep the defaults. These entries
   are temporary. They do not change your other windows or preferences.
2. Select **Run all services**. Each row reports port availability and a
   separate HTTPS test. You can keep using the desktop while it runs.
3. Select a service name to inspect its second test certificate. The details
   show the negotiated TLS version, validity at test time, UTC expiry and
   SHA-256 fingerprint. For an actual running service, use its own **TLS…**
   panel and the [HTTPS guide](HTTPS.md). Never use a test fingerprint to
   identify a running service.
4. Choose **Save report…** and a new JSON filename to share results. The
   report contains the app version, test scope and fixed result codes.
   Addresses, port numbers, authentication tokens, certificates, fingerprints,
   target IDs, filenames, requests, responses and system errors stay out.

The port check briefly tries to bind each proposed TCP port on IPv4 loopback.
It sends no requests to an existing listener. **Available now** means the
port could be bound at that instant. **In use** can be expected if you have
already started that service. **In use or blocked** can also indicate a
Windows reservation or an exclusive listener. Choose another port for a new
listener, or check which service you already started. **Duplicate port**
means two proposed services would compete. Browser port **Auto** delegates
selection to the operating system. Changing a port clears prior results.

## What the HTTPS checks cover

Each check starts and stops a temporary instance twice on automatically
assigned loopback ports. A busy proposed port can coexist with a successful
HTTPS test. The client uses only the temporary issuer, verifies the address,
certificate chain and validity period, and matches the leaf fingerprint
before sending credentials. All eight leaf public keys and fingerprints must
be distinct. The issuer can be shared within the app session.

| Service | Initial port | Required behavior on each start |
| --- | --- | --- |
| Local automation | 8765 | Reject missing credentials, then return a read-only synthetic status over HTTPS. |
| Studio | 8766 | Reject missing credentials, then return the correct temporary target and read-only status. |
| Browser remote | Auto | Reject an invalid token, pair with a one-use invitation and confirm pending permission with control disabled. |
| Phone pairing | 8767 | Reject an invalid token, pair in check-only mode and return the expected selection. |

The worker uses disposable tokens and automatic test identities. It does
not read configured service keys, restart real listeners, grant browser
control, register trust, change the firewall, contact speakers or open audio
devices. Closing the window cancels remaining checks after the current
start and shutdown. If a certificate fails, check the system clock and
temporary storage. Keep HTTPS verification enabled. A repeated certificate
or public key warrants investigation before using the service.

## Check Home Assistant files

Select **Check YAML…** and open a local UTF-8 package or dashboard exported
by ADAM Controller, up to 128 KiB. The comparison accepts Windows line
endings and a UTF-8 byte order mark. For packages it checks the complete
generated template, including the loopback HTTPS status URL, Studio target
where applicable, secret references, sensors and optional Demo actions. A
valid package using a different port gets a separate warning. A customized
file can differ even when it is valid YAML.

The check never follows includes, resolves secrets or fetches a URL.
Verify trust, secrets and entity IDs separately in
[Home Assistant](HOME_ASSISTANT.md). Physical clients, LAN reachability,
browser trust and audio remain outside these checks.

## Reproduce the software checks

In Windows Sandbox with external networking and input redirection disabled,
run the focused checks and then the separate stress run.

```console
python -B -m unittest tests.test_servicetest tests.test_servicetestui tests.test_https tests.test_connectionchecks
python -B -m tests.stress_https
```

The stress run requires 125 complete cycles per service, 500 distinct keys
and certificates, 500 credential rejections and 500 authenticated reads.
The UI suite covers Demo disabled, passive opening, a running worker,
close during a check, certificate selection, report creation, YAML feedback
and settled frames. Repeat in fresh processes at `QT_SCALE_FACTOR` values
1, 1.25, 1.5 and 2. Record offscreen frames separately from visible testing.
