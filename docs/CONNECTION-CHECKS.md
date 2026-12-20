# Connection checks

Choose **Tools → Automation → Connection checks…**. Opening this window starts no servers. It works with Demo off. The Services tab compares the controller with the in-process snapshot used by HTTPS and OSC. Match the mode, model, available Left and Right trim, mute and Dim. A stale or unavailable reading cannot produce a match. The live monitor interface remains read-only.

- **HTTPS and OSC** show whether each local service is listening. Start or stop them in [Local automation](AUTOMATION.md). A matching reading does not prove an external client received it.
- **Home Assistant** needs a fresh local status. Validate the [actual deployment](HOME_ASSISTANT.md) separately.
- **MIDI** reports attachment only. Verify each [mapping](MIDI.md) on a simulated target.
- **Browser remote** counts pending, viewing and controlling clients. Approve or revoke them in [Browser remote](REMOTE.md). Browser control remains limited to simulated targets.

Choose **Save report…** and a new JSON file. Reports include the app version, UTC time and service summaries. They exclude addresses, invitation links, certificates, clients’ names and access tokens.

## Try an iPhone or Android phone without audio

1. Select **Phone · no audio**. Choose the computer’s private address on trusted Wi-Fi and an available port. Stop any existing phone recorder using that port.
2. Leave both PEM fields empty and select **Start pairing** for a new server key and certificate. Open **TLS…** to inspect the public issuer for this desktop session. The phone must trust the certificate for the chosen address. See [HTTPS trust](HTTPS.md) for automatic HTTPS and optional existing certificates. Trust stays under your control.
3. Scan the private QR code. Stop at any certificate warning. Tap **Pair with desktop**. Verify **Before · Check · Desk · Left** on the phone. This test uses a fixed example. It cannot request microphone access, play sound or accept recordings.
4. Inspect **Services → Phone check**. The desktop tracks Page → Pair → Selection → Display confirmed. The last step means the visible browser page acknowledged the current selection after rendering. Check the heading yourself too. A missing receipt leaves the display unconfirmed. The total time includes operator actions, while the display interval includes rendering and network delays. Neither measures acoustic delay.
5. After a Wi-Fi interruption select **Check again**. Each successful selection request clears the previous receipt. A failed connection may leave the desktop showing the last successful attempt. Check that the phone also confirms the new attempt. If the invitation has expired, stop and start a new one. Close the window to end pairing. For the separate [Room survey](MOBILE.md) path, confirm its own selection and stop before enabling the microphone.

A successful connection test establishes the pairing path for that client and network. Microphone permission, recording, uploads and acoustic accuracy remain untested.
