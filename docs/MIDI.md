# MIDI mapping editor

![Offline MIDI mapping editor with a simulated mute button](../assets/mapping-150.png)

Open **Tools → MIDI & controllers → Mapping editor…**. You can build a layout,
test messages and exchange profiles without a MIDI device, RtMidi, a microphone
or a speaker connection. The editor opens without scanning for inputs.

## Try it in Demo

1. Choose **Example**. The **Draft** column shows channel 1, Notes 36–40
   for the five buttons and CC 16 for the level dial.
2. Select **Mute / unmute**, then **Test message**. With Value 127 the preview
   should read **Would request Mute / unmute**. Change Value to 0 and test
   again to see **Button release**. The on-screen speaker mute stays unchanged.
3. Select **Level dial**. On the default 1/127 format, try values 1, 127 and
   64. Expect a +0.5 dB request, a −0.5 dB request and an ignored value.
4. To move a button, select its row, choose a channel, type and number, then
   choose **Assign**. **Value** only affects the test message. To reuse a key,
   **Clear** its previous row first.
5. **Keep draft** saves your offline layout in memory until you quit. Use
   **Export…** for a file you can reopen after restarting or share with another
   computer. **Cancel** discards unsaved edits.

Each preview runs one fresh message through the MIDI decoder using the draft.
It reports the action assigned to that channel, type and number, even if a
different row is selected. It sends no MIDI, monitor commands or shortcuts.
Each click starts with all buttons released. The preview cannot check hardware
debounce, a controller’s actual message format or the monitor’s response.

## Use a layout with an input

1. Start in Demo. In **Tools → MIDI & controllers**, select **Scan inputs**,
   choose a uniquely named device and **Connect**. Reopen **Mapping editor…**.
2. To keep a backup, choose **Export…** before making changes. **Current** shows
   the assignments when the editor opened. **Use offline draft** appears if
   you kept a layout earlier in this session. Alternatively, use **Import…**.
   These actions and **Example** replace the draft. **Reset draft** restores
   the layout from when the editor opened.
3. Compare every row and the relative dial format. **Apply to input…** asks for
   confirmation and replaces all mappings for that input, including clearing
   any blank rows. If the input disconnects or changes during review, export
   your draft, reconnect and review again.
4. Close the MIDI dialog to enable mapped actions. Check the directions in
   Demo. Level and Dim require Ext. Mute the audio source before switching
   to Ext, which bypasses the rear Level knob.

Opening the editor cancels any pending **Learn**. **Learn**, **Clear** and
dial changes in the outer MIDI dialog still save directly for the connected
input. Switching monitors or leaving Demo disconnects MIDI. Reconnect explicitly
each session. Windows ARM64 supports the offline editor and keyboard shortcuts.
Live MIDI requires the optional RtMidi backend.

## Message and file limits

| Control | Accepted messages on channels 1–16 |
| --- | --- |
| Button | Note 0–127 with a positive velocity. Note Off or zero velocity releases it. |
| Momentary CC button | CC 0–119. Values 64–127 press and 0–63 release. |
| Relative level dial | CC 0–119. Up/down pairs are 1/127, 65/63 or 1/65. All other values are ignored. |

Live buttons trigger once per press. Use a relative encoder with acceleration
disabled. An absolute fader can pass through the same values and trigger unwanted
steps. Each accepted dial tick requests one half-decibel step through the
existing level controls.

The version 1 `adamcontroller-midi` profile is UTF-8 JSON, up to 16 KiB.
It contains only the format, version, relative dial pair and action mappings.
It omits device names, monitor addresses, gain values and held-button state.
The supported action names are `down`, `up`, `mute`, `dim`, `sleep` and `dial`.
For example, this profile assigns one mute button and a relative dial.

```json
{
  "format": "adamcontroller-midi",
  "version": 1,
  "dial": [1, 127],
  "commands": {
    "mute": {"channel": 1, "type": "note", "number": 38},
    "dial": {"channel": 1, "type": "cc", "number": 16}
  }
}
```

Invalid fields, repeated keys, duplicate assignments and unknown commands
reject the entire import. A failed import leaves the draft and the active input
unchanged. The automated checks use simulated messages and temporary settings.
Physical MIDI devices, Stream Deck and live speakers still need a separate test.
