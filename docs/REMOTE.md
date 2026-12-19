# Browser remote

Use a browser on your computer, tablet or phone to check a simulated pair or control a Studio selection. The desktop decides what each browser can do. The remote starts off and works only in **DEMO**. It cannot connect to physical speakers, record audio or play a signal. For microphone capture, see the separate [phone recorder](MOBILE.md).

## Choose a target on the desktop

From **OFFLINE**, open **Settings**, select **Enable Demo mode** and choose **Save**. Check for the **DEMO** badge.

| Target | Where to start |
| --- | --- |
| Main controller pair | Open **Tools → Browser remote…**. |
| Studio pair, room or group | Open **Tools → Studio • rooms and groups…**, select **Target**, then choose **Automation → Browser remote…**. |

Check the target in the remote window. You can leave [local automation](AUTOMATION.md), OSC and MIDI off. Changing the Studio target ends browser access. [Studio](STUDIO.md) saves changes to its simulated pairs, so make a note of the original settings.

## Pair a browser

On **Pairing**, leave **Port** on **Automatic** and choose one connection.

- **This computer** — Click **Start → Open browser**. The default listener uses HTTP on `127.0.0.1` and accepts connections only from this computer.
- **Phone or tablet** — Select **Allow a phone or tablet**. On a trusted network, enter the computer’s private IPv4 address. For HTTPS, choose a PEM **Certificate chain** trusted by the device and the matching unencrypted PEM **Private key**. The certificate must be valid and include that IP address in its subject alternative names. Keep the key private. Choose **Start** and scan the QR code. Never bypass certificate warnings or forward the port. Use the computer-only option if device trust is unavailable.

If **NOT STARTED** names a busy port, choose **Automatic** or another free port and try again. Only use the link from a successful start. The [automation API](AUTOMATION.md#check-the-status-address) has separate ports and credentials.

Tap **Pair with desktop** within two minutes. On the desktop, open **Browsers** and match the browser number. Choose **View only** for readings or **Control** to enable changes. Revoke unfamiliar requests.

Each invitation works once. **New invitation** replaces an unused link. Pair up to four browsers, including pending requests. Keep codes private. If using **Copy link**, clear the clipboard afterwards. Refreshing the page requires another invitation.

## Try a linked step

With **Control**, start with Dim off and check **Left**, **Right** and **Limit**. Choose **−**, wait for **Confirmed**, then choose **+** to reverse the 0.5 dB step. **Linked trim** shows the higher channel setting. These digital trims do not measure room loudness or the rear knob position.

- **Mute** and **Dim** toggle the selected target. A level step cancels the saved Dim restore point.
- In Studio, a side shows a dash if its pairs disagree. **Not all** means at least one pair has that switch off. The limit shown is the lowest ceiling. Each pair keeps its own limits and a blocked step leaves the whole selection unchanged.
- Confirmation follows a check of the simulated settings. The browser waits for readback before accepting another action. If another controller changes the target, the desktop can reject a step based on an older reading. A lost reply never triggers an automatic repeat. Check the displayed settings before trying again.

## Troubleshoot and disconnect

**Connection details** shows status round trips, jitter, sample age and missed polls. Jitter tracks changes in round-trip duration. Backgrounding the page pauses polling. A connection failure or a reading seven seconds old pauses controls until a fresh reading arrives. For connection problems, check the network, certificate, firewall and Wi-Fi client isolation.

On the desktop, **Activity → Export report…** saves counts, numbered browser permissions and up to 128 recent events with elapsed times. It omits addresses, credentials, invitations and project names. Session credentials stay in browser memory.

Use **Leave** in the browser or **Revoke** on the desktop. Browser access expires after five minutes without contact or one hour total. **Done** leaves the service running. Choose **Stop all** to end the session and invalidate all invitations and browser access.

Physical phones, tablets, Wi-Fi performance and live monitors remain unverified.
