# Open Sound Control on this computer

Read a controller snapshot over OSC or try linked controls on a simulated pair. **Live monitoring is read-only.** The OSC service starts disabled and uses no microphone, audio stream or speaker connection of its own.

## Start and stop

1. In **Tools → Local automation…**, select **Enable OSC**. The UDP port defaults to `9000`. If necessary choose an unused port.
2. For simulated controls only, select **Allow Demo commands** while in Demo. Leave it clear for status only.
3. Select **Start**, then **Copy token**. HTTPS starts alongside OSC. Both services use the same token.
4. Configure a local client to send to `127.0.0.1` at the displayed OSC port and read replies on the same client socket.
5. Use **Stop** to end both services. Closing the dialog keeps them running. Changing the monitor connection stops them.

A new start normally generates a new token. To keep the same token across restarts, set `ADAM_CONTROLLER_TOKEN` to 48 random lowercase hexadecimal digits before starting the application. Keep the token private and clear the clipboard after use. OSC over UDP sends it in clear text on loopback. Keep the port local and avoid forwarding it.

## Wire format

Send one OSC 1.0 message per UDP datagram. Each single-pair request below is exactly 72 bytes. Strings (`s`) are ASCII with a terminating NUL and zero padding to a multiple of four bytes. Integers (`i`) are signed 32-bit and floats (`f`) are 32-bit, both big-endian. The first argument is always the 48-character token string, without any prefix.

| Address | Type tags | Arguments in order |
| --- | --- | --- |
| `/adam/status` | `,s` | token |
| `/adam/watch` | `,si` | token, lifetime in whole seconds from `1` to `60`. Send `0` to cancel. |
| `/adam/step` | `,si` | token, `-1` or `1` to lower or raise both channels by one 0.5 dB step |
| `/adam/mute` | `,si` | token, `1` to mute or `0` to unmute |
| `/adam/dim` | `,si` | token, `1` for Dim on or `0` for Dim off |

A successful status request returns `/adam/state` with tags `,sisffiiif`. Its nine ordered fields are

| Position | Field | Meaning |
| --- | --- | --- |
| 1 | `mode` | `demo` or `live` |
| 2 | `connected` | `1` for a connected snapshot |
| 3 | `model` | Profile name, `mixed` or `unknown` |
| 4, 5 | `left_db`, `right_db` | Ext trim in dB for each assigned side. A missing channel, unavailable trim or other voicing produces OSC Nil (`N`, no argument bytes) in place of that `f`. |
| 6 | `muted` | `1` if all channels are muted, else `0` |
| 7 | `dimmed` | `1` if Dim is on, else `0` |
| 8 | `controls` | `1` when the Demo controls are enabled and ready, else `0` |
| 9 | `age_ms` | Age of the snapshot in milliseconds |

For example, a missing left trim yields `,sisNfiiif`. Clients without support for the optional Nil tag can read the HTTPS status endpoint instead. Trim is a digital setting. It cannot establish acoustic SPL or the rear knob position.

Commands, watch cancellations and errors return `/adam/result` with tags `,si`, the bare action name (`status`, `watch`, `step`, `mute` or `dim`) and a numeric code.

| Code | Meaning |
| --- | --- |
| 200 | Watch cancelled for this client socket |
| 202 | Queued for Demo. Check a later status for the result. |
| 400 | Invalid command rejected by the controller |
| 403 | Read-only session |
| 409 | Busy or another command pending |
| 429 | Shared request or command limit reached, or four other clients are already watching |
| 503 | No fresh snapshot, including live readback at least seven seconds old |

The server silently drops unknown addresses, malformed packets, wildcards, bundles, failed authentication and traffic above 32 well-formed packets per rolling second across OSC clients. HTTPS and OSC share a further limit of 40 authenticated requests and six accepted commands per second. They share one pending command slot. Commands expire after 500 ms and may be discarded if the interface becomes busy.

UDP delivery and ordering are not guaranteed. Wait for each response, poll status sparingly and check state after a timeout before deciding whether to send another step. Repeating a step can change the level twice.

## Watch for changes

A meter or control surface can receive feedback without continuously requesting status. Watching starts only when a client sends `/adam/watch`. It grants no control permissions. Use a dedicated UDP socket bound to loopback, keep it open, and read replies there. The server accepts no forwarding address or destination port.

1. Send the current token and a lifetime, for example 30 seconds. A fresh `/adam/state` confirms the watch. Up to four local sockets can watch at once.
2. Handle subsequent `/adam/state` messages with the same parser. Each socket receives up to four unsolicited updates per second. Rapid changes are combined into the latest snapshot. Changes to `age_ms` alone produce no traffic. This feed is unsuitable for recording every intermediate step.
3. A `watch` result of `503` means the display should indicate unavailable data. An existing watch receives one warning per stale period and resumes on the next fresh snapshot if the watch is still active. A new request that gets `503` has not renewed or started a watch.
4. Renew from the same socket before expiry, for example after 20 seconds on a 30-second watch. Each renewal returns a current snapshot and counts toward the normal request limits. Silence alone cannot confirm that the server is still running.
5. Send lifetime `0` before closing the socket to release the slot immediately. If the cancellation is lost, the lease expires automatically. Until then the local port could be reused by a different process. Stopping the service clears all watches, including when restarting with the same token and port.

For Studio, use the exact target prefix shown by the service, for example `/adam/<target-id>/watch`. Replies have the matching prefix. Use the selected target's own token and start a new watch after switching targets. A token for another target or an earlier selection with different members cannot authorize this watch.

## Python 3 status check

This example needs only the standard library. It asks for the token if the environment variable is absent. Adjust the port if you changed it in the dialog.

```python
import getpass
import os
import socket
import struct


def string(text):
    raw = text.encode("ascii")
    return raw + bytes(4 - len(raw) % 4)


token = os.getenv("ADAM_CONTROLLER_TOKEN") or getpass.getpass("Local token > ")
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
    client.settimeout(1)
    client.connect(("127.0.0.1", 9000))
    client.send(string("/adam/status") + string(",s") + string(token))
    try:
        packet = client.recv(1024)
    except TimeoutError:
        raise SystemExit("No reply. Check the service, port and token.")


def read_string(offset):
    end = packet.index(0, offset)
    return packet[offset:end].decode("ascii"), 4 * (end // 4 + 1)


address, offset = read_string(0)
tags, offset = read_string(offset)
values = []
for tag in tags[1:]:
    if tag == "s":
        value, offset = read_string(offset)
    elif tag == "N":
        value = None
    elif tag in ("i", "f"):
        value = struct.unpack_from("!" + tag, packet, offset)[0]
        offset += 4
    else:
        raise ValueError("Unexpected OSC type")
    values.append(value)

fields = "mode connected model left_db right_db muted dimmed controls age_ms".split()
print(address, dict(zip(fields, values)) if address == "/adam/state" else values)
```

See the [wire fixtures and loopback tests](../tests/test_osc.py) for byte-level examples.

To subscribe from the example above, replace the status send with the following call. Keep the socket open for subsequent messages and parse each datagram independently. Use `0` in place of `30` when cancelling.

```python
client.send(string("/adam/watch") + string(",si") + string(token) + struct.pack("!i", 30))
```
