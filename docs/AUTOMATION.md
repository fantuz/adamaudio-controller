# Local automation

These instructions cover the main controller. For a simulated room, pair or group, see [Studio automation](STUDIO.md#automate-one-target). Entering Studio stops single-pair automation and disconnects MIDI.

Use the running desktop app as a local source of monitor status. Try [HTTPS](HTTPS.md), [Open Sound Control](OSC.md) or [Home Assistant](HOME_ASSISTANT.md) with a simulated pair. [MIDI mappings](MIDI.md) have a separate editor and work independently of the server.

![Local automation ready for read-only HTTP and OSC requests](../assets/automation-150.png)

## Automation rehearsal

In Demo, choose **Tools → Automation → Automation rehearsal** or **Studio → Automation → Rehearsal…**. Each replay starts with a private A7V pair at −9.0 / −8.5 dB and a 0 dB ceiling. No sockets, hardware, real credentials, Home Assistant deployment or audio devices are needed.

1. Choose **Conflicting commands** and **Load example**. At 0 ms the Home Assistant mute wins over the MIDI Dim and OSC step. At 750 ms Dim wins over a preset. Select a row to read its simulated input, outcome and pair state after that timestamp.
2. Choose **Clear** for your own sequence. Pick a source and set **After** to the time since the previous event. Zero puts two requests at the same instant. **Add event** appends and runs the sequence. Use **Undo last** and **Replay** to compare results. The timeline holds 256 inputs over up to one simulated hour.
3. For MIDI notes, **Press** and **Release** each add one event. A repeated press while held has no effect. For CC 16 use 1 for up or 127 for down. Moving the CC 7 virtual fader sets a target from −20 to 0 dB for the louder channel. Adding an event takes at most one half-step toward it. This is a rehearsal-only control.
4. For OSC or Home Assistant, vary **Queue age** from 499 to 500 ms. The latter expires. The rehearsal decodes OSC messages in memory and uses the six Home Assistant package actions. No command is sent.
5. Under **Session**, try the Quiet (−15.0 / −14.5 dB) or Reference (−9.0 / −8.5 dB) preset. Both preserve mute. Disconnect and Disarm block all later events. Choose **Rule priority** and load the example to see Mute win when three rising thresholds coincide. The rule cooldown is three seconds.

The simulator accepts one request per timestamp. In priority order these are Disarm, Disconnect, Mute, Dim, step down, Quiet, Reference, step up, Restore Dim and Unmute. Equal requests use the first event. Losers are marked as conflicts and dropped. Optional **Safety rules** run after the chosen request. This policy explores collisions without changing real gateway scheduling or your MIDI assignments.

## Try a level rule in Demo

1. Choose the simulated A7V pair. Open **Tools → Local automation… → Demo rules…**. Leave the server stopped. The editor watches the app's simulated Ext trim and has no microphone, network or hardware access.
2. With the default pair, check the preview for Left −9.0 dB and Right −8.5 dB. The first rule watches **Either** channel and requests **Cut 0.5 dB** at −8.0 dB. Editing and previewing do not change levels.
3. Choose **Arm rules**, leave the editor open and press **+** once in the controller. Right reaches −8.0 dB. Expect one linked cut, returning both channels to their starting values. Check the status and the levels. The status records requests, while the main controls show the result.
4. Choose **Disarm** to edit or **Close** to finish. Reopening always requires arming again. Switching targets, opening Studio, starting or stopping the server and quitting the app also end the session. Rules stay in memory only.

Select up to four different combinations of channel and threshold. Use 0.5 dB increments from −19.5 dB through the configured limit. **Either** follows the louder channel. A threshold already met when arming must first fall below, then reach or exceed the selected value. These levels cannot measure acoustic SPL.

All rules act on the linked pair. On simultaneous crossings **Mute** takes priority over **Dim**, then **Cut 0.5 dB**. Dim uses the controller's chosen attenuation. Rules never increase levels, restore Dim or unmute. The shared cooldown is 1–60 seconds and defaults to three. A busy controller, an unavailable control or a crossing during cooldown drops that request. There is no delayed retry. Changes to the level limit, missing Ext levels, stale data or readback taking 500 ms or longer disarm the rules when evaluated. Live, loopback lab and Studio sessions cannot arm these rules.

## Start a local session

1. Start the desktop app. Check for **DEMO** and choose a model before starting automation.
2. Open **Tools → Local automation…**. Leave **Allow Demo commands** clear to start with status only. Choose **Enable OSC** if needed.
3. Choose **Start**, then **Copy token**. Keep the token private and clear your clipboard after use. **Done** closes the dialog and leaves the service running. Look for **Running** in the Tools menu.
4. Run the example below on the same computer. For the default simulated A7V pair, expect Left −9.0 dB and Right −8.5 dB.
5. To try commands, **Stop**, check **Allow Demo commands**, start again and copy the new token. A signed step of −1 requests a linked reduction of 0.5 dB. Verify the returned levels before sending the opposite step.
6. **Stop** ends both services. Changing the connection or Demo model and quitting the app also stop them. They never start automatically. Hiding the app in the tray keeps it running.

The default ports are TCP 8765 and optional UDP 9000. Both bind to IPv4 loopback (`127.0.0.1`) and accept clients sharing that loopback interface. If a port is busy, choose another port in the range 1024–65535. A failed start leaves both services off. No inbound LAN exception or port forwarding is required.

## Check the status address

After **Start**, look for **READ ONLY** or **DEMO CONTROL**. If the app shows **NOT STARTED**, check the named service and port. For example, if OSC is busy the app also closes the HTTPS listener it just opened. Choose a free port or disable optional OSC, then retry. Another application already using a port keeps running.

Use the displayed HTTPS URL exactly. First check [client trust](HTTPS.md) under **TLS…**. Once the connection is verified, a request without a bearer header normally returns HTTP 401. Keep the token out of the URL. A reset alone cannot diagnose a busy port. Check the listener status, protocol and certificate.

| Purpose | Where to connect |
| --- | --- |
| Local automation | HTTPS, default port 8765, `/v1/status` with the local token |
| [Studio automation](STUDIO.md) | HTTPS, default port 8766, `/v1/studio/<id>/status` with the selected target's token |
| [Interactive Demo controls](REMOTE.md) | **Tools → Browser remote… → Start → Open browser** on this computer |
| [Phone microphone](MOBILE.md) | **Room survey → Phone → Start pairing**, HTTPS, default port 8767 |

Changing the port does not change the route. For example, local automation moved to 8766 still uses `/v1/status`.

## Python example

Save the public issuer as `ADAM-session.pem` in your working folder using **TLS…**. Run this from a local terminal with Python 3. It bypasses HTTP proxies. Leave the last line commented for a read-only check.

```python
import getpass
import json
import os
import ssl
import urllib.request

base = "https://127.0.0.1:8765/v1"
token = os.getenv("ADAM_CONTROLLER_TOKEN") or getpass.getpass("Controller token > ")
context = ssl.create_default_context(cafile="ADAM-session.pem")
client = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))


def request(action=None, value=None):
    route = "/status" if action is None else "/command"
    body = None if action is None else json.dumps({"action": action, "value": value}).encode()
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    req = urllib.request.Request(base + route, data=body, headers=headers)
    with client.open(req, timeout=2) as response:
        return json.load(response)


print(request())
# print(request("step", -1))
```

## HTTP interface

Use `Authorization: Bearer <token>` with each request. The service generates a random token at each start unless you explicitly set `ADAM_CONTROLLER_TOKEN` before launching the desktop app. This optional variable must contain 48 randomly generated lowercase hexadecimal digits. Generate one locally with `python -c "import secrets; print(secrets.token_hex(24))"`. Keep it out of scripts, source control, logs and shared files. Anyone with the token and access to that loopback interface has the permissions selected in the dialog. HTTPS protects the web API. Optional OSC uses plaintext UDP on loopback. Avoid forwarding the ports.

**GET `/v1/status`** returns the latest controller snapshot. Reading status does not issue a monitor query. The response excludes names, addresses, serials, credentials and device reports.

```json
{
  "connected": true,
  "mode": "demo",
  "model": "A7V",
  "left_db": -9.0,
  "right_db": -8.5,
  "muted": false,
  "dimmed": false,
  "controls": false,
  "age_ms": 42
}
```

- `mode` is `demo` or `live`. Connected lab endpoints follow live read-only rules. Different profiles report `mixed`. Unrecognized profiles report `unknown`.
- The level fields represent **Ext digital trim in dB**. They cannot measure acoustic SPL or the rear potentiometer. Each absent side, unassigned single speaker, unknown trim or non-Ext channel yields `null` for the affected field.
- `muted` means every connected channel is muted. `dimmed` describes the controller's Dim state.
- `age_ms` measures time since the last live channel readback or simulated state refresh. Missing, failed or stale readbacks return HTTP 503. Treat them as unavailable. A previous level is unsafe to assume.
- `controls` reports Demo permission and immediate readiness. The individual buttons, balance and level limit still apply.

**POST `/v1/command`** accepts only a JSON object with these two fields.

| Example body | Request |
| --- | --- |
| `{"action":"step","value":-1}` | One linked half-step down. Use integer `1` to step up. |
| `{"action":"mute","value":true}` | Mute both simulated channels. Use `false` to unmute. |
| `{"action":"dim","value":true}` | Dim the simulated pair. Use `false` to restore. |

A 202 response means the command is queued. Check status after the worker completes. A newer manual action, disabled control, dialog, connection change or busy session can cancel the command. Commands expire after 500 ms. Repeating a step without checking can move the level twice.

## Troubleshooting

| HTTP status | What to check |
| --- | --- |
| 400, 404, 415 | Check the path, HTTP method, JSON fields and types. Send `Content-Type: application/json` and a fixed content length. The body limit is 512 bytes. |
| 401 | Copy the current token. Keep the `Bearer ` prefix in the HTTP header. |
| 403 | Live sessions always reject commands. Use an authorized local client with the correct Host header. Browser Origin, transfer encoding and Expect headers are refused. |
| 409 | A command is pending or the desktop is busy. Wait for a fresh status. |
| 429 | HTTPS and OSC share a limit of 40 authenticated requests and six accepted commands per rolling second. Wait before polling again. |
| 503 | No current snapshot is available. Check the desktop session. Live readings expire at seven seconds. |

The service accepts one short request per connection with a 4 KiB header limit and a 750 ms read deadline. Use a local client without a proxy. For the Home Assistant package and same-host setup, follow the [configuration guide](HOME_ASSISTANT.md).
