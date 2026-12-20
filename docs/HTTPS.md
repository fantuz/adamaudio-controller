# Automatic HTTPS

Starting a web service creates a fresh private key and certificate for that listener. No certificate files are needed on the desktop. An automatic identity covers the chosen IP address. The loopback identity also covers `localhost`. Use the displayed address so the request matches the service's host checks. Connections require TLS 1.2 or later. A failed setup leaves the listener off.

| Service | Default endpoint | Access |
| --- | --- | --- |
| Local automation | `https://127.0.0.1:8765/v1/status` | Bearer token, current computer only |
| Studio automation | `https://127.0.0.1:8766/v1/studio/<id>/status` | Target-specific bearer token, current computer only |
| Browser remote | HTTPS on an automatic port | Loopback by default. LAN requires explicit selection. Each simulated target needs an invitation and approval. |
| Phone check and Room survey | HTTPS on the selected address, port 8767 | Separate single-use invitations. Use **Phone · no audio** for a check without recording. |

The separate OSC listener uses UDP on loopback. Leave OSC off when all enabled automation transports must use TLS. This change does not alter speaker protocols, device firmware or the isolated simulator.

## Trust a session

1. Start the selected service. Leave optional file fields empty. Choose **TLS…** next to the running service to see the public issuer, its expiry and SHA-256 fingerprint.
2. Prefer a client that can restrict trust to this connection. Select **Save public issuer…** and save a new `.cer` file (DER) or use a `.pem` filename for the [Python example](AUTOMATION.md#python-example). Compare the client certificate fingerprint with the **issuer** fingerprint in the dialog. The phone panel separately shows the listener certificate fingerprint. Keep links and tokens private.
3. Connect only if the client verifies the certificate and address. A QR code carries an invitation. It cannot make an untrusted issuer trusted. Stop at a warning. On an iPhone, follow [Apple's trust guidance](https://support.apple.com/en-us/102390) if you administer the device. Trusting a root system-wide affects other apps. Prefer a managed certificate or skip pairing if you cannot restrict or verify trust.
4. Stop the service to end access. The app generates a new listener key each time. Automatic listeners in the same desktop process share an in-memory issuer for up to seven days. Restarting the app replaces that issuer. Remove temporary trust after testing. After expiration, restart the listener and check the new fingerprint.

The issuer signing key stays in process memory. The desktop uses a temporary encrypted key file while loading each listener, then removes it. The public export contains no private keys. ADAM Controller never installs a trust root or changes a firewall rule.

## Upgrading automation clients

Plain HTTP requests no longer work, even on loopback. Update the URL and establish trust **before** sending credentials. The bearer token, port, routes and application permissions still apply. Regenerate [Home Assistant packages](HOME_ASSISTANT.md) and keep verification on. A fixed bearer token does not pin a server identity.

For unattended automation with an existing trusted service identity, set both environment variables for the appropriate service before launch. Use paths to a PEM certificate chain and its matching unencrypted PEM key. Protect key files with account permissions. The certificate must be valid for the loopback IP `127.0.0.1` in its subject alternative names.

| Service | Certificate chain path | Key path |
| --- | --- | --- |
| Local | `ADAM_CONTROLLER_HTTPS_CERT` | `ADAM_CONTROLLER_HTTPS_KEY` |
| Studio | `ADAM_STUDIO_HTTPS_CERT` | `ADAM_STUDIO_HTTPS_KEY` |

Use separate keys. Clear both settings to return to automatic HTTPS. Phone and browser LAN sessions can instead select a trusted pair for the chosen private IP in their own windows. Incomplete or invalid pairs block startup.
