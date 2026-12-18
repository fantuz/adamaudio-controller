# MIDI mapping editor

Open **Tools → MIDI & controllers → Mapping editor…**. You can build a layout,
test messages and exchange profiles without a MIDI device, RtMidi, a microphone
or a speaker connection. The editor opens without scanning for inputs.

Version 2.5 adds four banks per input. A bank holds one set of assignments
and its own relative dial format. Your existing layout opens in **Bank A**.
Only one bank handles input at a time.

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
5. Select **Bank B**. Select **Mute / unmute**, choose Note 36 and click
   **Assign**. The same key requests level down in A and mute in B. Verify
   each with **Test message**. Changing the bank shown only changes the
   editor view. Press **Set active** to choose which bank the draft uses.
6. **Keep draft** keeps all four banks and the selection in memory until
   you quit. Reopen the editor to check the selected bank. **Cancel**
   discards unsaved changes. **Reset draft** restores all four banks and
   the selection from when the editor opened.

## Preview a sequence

**Test message** runs one fresh message. **Sequence…** opens a separate
preview for the channel, type and number shown in the editor. It uses the
draft for the displayed bank, even when a different bank is active.
Enter up to 32 values separated by spaces or commas, then choose **Preview**.
Each run starts with all keys released. Presses stay held between steps.

| Example | Values | Expected preview |
| --- | --- | --- |
| Assigned Note | `127 127 off 127 0` | Press, held, release, press, release |
| Momentary CC | `64 127 63 64 0` | Press, held, release, press, release |
| Relative dial using 1/127 | `1 1 127 64` | Two +0.5 dB requests, one −0.5 dB request, one ignored value |

Both previews run the same decoder as the input. They send no MIDI,
monitor commands or shortcuts. They cannot check hardware debounce,
a controller’s actual message format or the monitor’s response.

## Save or share layouts

| Choose | Effect |
| --- | --- |
| **Export bank…** | Save the displayed bank as a version 1 profile for previous releases or a Studio Automation target. |
| **Import bank…** or **Example** | Replace the displayed draft bank only. |
| **Export all…** | Save the four banks together as a version 2 file. |
| **Import all…** or **Use offline draft** | Replace all four draft banks. The selected active bank stays unchanged. |

Files never select the active bank. Choose **Set active** explicitly after
import if needed. The separate Studio Automation editor keeps one profile
per Demo target and supports **Sequence…** with single-profile import and export.

## Use a layout with an input

1. Start in Demo. In **Tools → MIDI & controllers**, select **Scan inputs**,
   choose a uniquely named device and **Connect**. Reopen **Mapping editor…**.
2. Back up the current assignments with **Export all…**. Choose
   **Use offline draft** if you kept a layout earlier in this session.
   Review the **Current** and **Draft** columns and the dial format in
   each modified bank. Select the bank you want and choose **Set active**.
3. Release all buttons. **Apply to input…** lists the changed banks and
   the proposed active bank. Confirm to save the whole set for this input.
   Blank rows clear existing mappings. If the input disconnects or its
   mappings change during review, export the draft, reconnect and review again.
4. Check **Active bank** in the outer dialog. Close it to enable mapped
   actions. Switching banks clears pressed state and suppresses old button
   messages until release. Wait for the initial 350 ms pause and the first
   empty input queue after a switch or dialog close. Check the directions in
   Demo. Level and Dim require Ext. Mute the audio source before switching
   to Ext, which bypasses the rear Level knob.

Opening the editor cancels any pending **Learn**. **Learn**, **Clear** and
dial changes in the outer MIDI dialog save directly to the active bank.
If another instance changes the stored layout, the editor refuses to overwrite it.
An attempted direct change in that situation disconnects MIDI. Reconnect
to reload the saved banks and review them before editing again.
Switching monitors or leaving Demo disconnects MIDI. Reconnect explicitly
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

Version 2 uses the same format name and 16 KiB limit. Its three top-level
fields are `format`, `version` and `banks`. The latter contains exactly
`A`, `B`, `C` and `D`, each with its own `dial` and `commands` as above.
Device identifiers, held keys and the active selection stay out of the file.
Invalid fields, repeated keys, duplicate assignments within a bank and
unknown commands reject the entire import, including errors in inactive
banks. A failed import leaves the draft and the active input
unchanged. The automated checks use simulated messages and temporary settings.
Physical MIDI devices, Stream Deck and live speakers still need a separate test.
