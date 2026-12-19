# Connection checks

Choose **Tools → Automation → Connection checks…**. Opening this window starts no servers. It works with Demo off. The Services tab compares the controller with the in-process snapshot used by HTTP and OSC. Match the mode, model, available Left and Right trim, mute and Dim. A stale or unavailable reading cannot produce a match. The live monitor interface remains read-only.

- **HTTP and OSC** show whether each local service is listening. Start or stop them in [Local automation](AUTOMATION.md). A matching reading does not prove an external client received it.
- **Home Assistant** needs a fresh local status. Validate the [actual deployment](HOME_ASSISTANT.md) separately.
- **MIDI** reports attachment only. Verify each [mapping](MIDI.md) on a simulated target.
- **Browser remote** counts pending, viewing and controlling clients. Approve or revoke them in [Browser remote](REMOTE.md). Browser control remains limited to simulated targets.

Choose **Save report…** and a new JSON file. Reports include the app version, UTC time and service summaries. They exclude addresses, invitation links, certificates, clients’ names and access tokens.

## Try an iPhone or Android phone without audio

1. Select **Phone · no audio**. Choose the computer’s private address on trusted Wi-Fi and an available port. Stop any existing phone recorder using that port.
2. Use a matching certificate trusted by the phone for that address. A temporary certificate is suitable for controlled tests. If the browser cannot verify the site, stop and check certificate trust. Do not bypass a browser warning.
3. Select **Start pairing**, scan the private QR code and tap **Pair with desktop**. Verify **Before · Check · Desk · Left** on the phone. This test uses a fixed example. It cannot request microphone access, play sound or accept recordings.
4. Inspect **Services → Phone check** for completed page, pairing and selection requests. The elapsed time includes the operator’s actions. The phone shows a separate round trip for its selection request. Neither time measures acoustic delay.
5. After a Wi-Fi interruption select **Check again**. If the invitation has expired, stop and start a new one. Close the window to end pairing. Start a separate [Room survey](MOBILE.md) only when ready to record.

A successful connection test establishes the pairing path for that client and network. Microphone permission, recording, uploads and acoustic accuracy remain untested.
