# Room survey

Use **Tools → Room survey…** to find out whether a change helped at the listening position and around it. A phone can compare two placements when the mic, device settings and playback chain stay the same. The survey sits alongside [stereo balance](BALANCE.md) and the [calibration workbench](CALIBRATION.md). It has no speaker write, automatic EQ, trim or delay control.

## Start with Demo off

Open **Tools → Calibration → Room survey…**. Select **Check**, **Guided** or **Roaming**, then choose the speaker, position and stage. Import a WAV or open **Phone** and follow [the pairing instructions](MOBILE.md). You can check the connection and measurement heading before any microphone access or playback.

If a survey already contains simulated takes, save it if needed and choose **New** for recordings. Editing permissions for speaker settings are independent of the survey.

## Try the workflow in silence

On **Capture**, open **Measurement**, **Position or area**, **Speaker** or **Stage** to see all available choices. Click a row or use the arrow keys and Enter. Escape closes the list and keeps the previous value. **Check** fixes the position at **Seat**. Choose **Guided** for the five positions or **Roaming** for the six areas.

1. Enable [Demo](../README.md#optional-demo) and open **Room survey…**. Leave **Check**, **Left**, **Seat** and **Before** selected. Choose **Simulate take**. Review the step error, signal-to-noise ratio, peak and drift.
2. Use **Next missing** to select Right. Simulate that check, then switch to **Guided**. Each position has a separate Left and Right take. Use **Next missing** after each successful take, or select a position to repeat it. **Undo last** removes the most recent take.
3. Switch to **After** and repeat the checks and the positions you want to compare. The stage only labels the measurement. The controller never changes a placement or a setting for you.
4. Open **Review**. Select a side and frequency, then compare **Change** and the individual **Takes**. Try **Roaming** for a wider listening area. The [map guide](SURVEY-MAP.md) explains how to interpret colour, missing readings, repeatability and variation along a route.
5. Open **Retakes** for a prioritized list of issues. Choose **Select target** to set up Capture without starting it. Use **Listening area** (**Area** on narrow windows) to compare all 24 bands across the five Guided positions. [See an offline example and how to interpret the ranges](SURVEY-MAP.md#compare-the-listening-area).
6. **Save as…** retains up to 120 takes as JSON. **Export…** writes a local HTML report or CSV. Use a new filename each time. Files contain derived readings and warnings and omit recordings, addresses and credentials. **New** clears the survey and stops pairing.

A simulated take uses generated samples. The same simulated take repeated twice supplies no additional evidence. Once a survey contains simulated data, pairing, audio playback and recording import are disabled for that survey. An empty survey can still open real tools, even if the controller shows DEMO. For a silent rehearsal use **Simulate take** only.

## Recover a survey draft

On **Capture**, scroll below **Latest take**. Autosave starts off. Choose **Keep draft…** and pick a new `.adamdraft` file in a private local folder. The app writes the current survey immediately, even if empty. It updates that file after each completed take, replacement, undo or change in the Readiness warning. The counter shows the number of saved takes. An analysis failure leaves the draft alone. Undoing the final take saves an empty survey.

After **Undo last**, read the message at the bottom of Capture. With autosave on,
the draft should contain one fewer take. If the update fails, autosave stops and
the window keeps the edited readings. With autosave off, Undo leaves the file
alone. A separately saved JSON survey stays unchanged in all three cases.
When you select a new draft, the old stop or failure message clears. Check
the saved count next to **Stop autosave**. A failed write shows a warning.

The draft contains the derived readings, replacement choices, Capture target at the last checkpoint and a flag for changed monitor settings. It excludes audio, device identifiers, snapshots, network addresses and credentials. The app checks the staged data before replacing its own previous revision. If the file changes elsewhere, becomes unreadable or cannot be updated, autosave stops and displays a warning. Keep the window open and choose a fresh draft name or **Save as…**.

**Latest take** rounds step error to hundredths of a dB and marker drift to
whole ppm. Values that round to zero appear as +0.00 dB or +0 ppm. The stored
readings retain their original precision.
The take count in Review, the HTML report and the command-line summary
also distinguishes a single take from multiple takes. Numeric JSON and
CSV values are unchanged.

1. To rehearse, choose **Keep draft…** in an empty Demo survey. Open **Retakes → Retake example**, replace take #2 with #3, then return to Capture. Verify the draft shows three takes.
2. Choose **Stop autosave** and **New**. Confirm the discard only for this rehearsal. The draft stays on disk. **New**, **Open…** and closing the window also end autosave.
3. Choose **Recover draft…** and select the file. Enable Demo first for simulated takes. A damaged draft leaves the current survey intact. Recovery restores the target and readings, stops phone sharing and clears the playback route. No device check runs. Verify the setup again before recording.
4. Inspect **Retakes → Take history…**. The replacement remains selected. **Undo replacement** changes the recovered copy only. Use **Keep draft…** with a new name to resume autosave or **Save as…** to keep a normal survey JSON. The unsaved indicator refers to the normal survey.

The [mobile companion](MOBILE.md#review-a-recording-on-the-phone) shows the selected position and checks input levels before upload. Only completed desktop analyses enter the draft. Save any unsent WAV separately before leaving the phone page.

## Plan retakes

**Retakes** reads the current survey. Choose a recommendation to see its stage, position, channel and input setup. **Select target** changes the Capture selection only. Match the input source, sample rate and voice processing manually. Stop phone sharing before changing targets from this page. **Next missing** on Capture remains useful for starting a new side or route.

| Reason | Next step |
|---|---|
| Settings changed | Open Readiness and inspect the differences. Verify the original setup before comparing again. |
| Clipping, noise, timing or gain | Reduce clipping or background noise, check clock drift and both markers, and keep gain fixed. Repeat both stages if gain changes. |
| Processing, failed Check or Check first | Verify voice processing and obtain a clean Check before measuring the same side, stage and input setup. A later Check cannot qualify earlier takes. |
| Duplicate or insufficient | Make two independent takes at each position and stage. A relabelled copy cannot count as evidence for another target. |
| Variable | Recheck mic position, noise and gain where the repeat span exceeds 1 dB. |
| Missing or incompatible | Supply the missing stage or position with the matching source, processing and sample rate. Roaming routes are optional. |

Adding a clean take preserves earlier warnings. Multiple recommendations can apply to the same measurement. A clear list alone cannot verify physical conditions.

### Keep and replace attempts

Open **Retakes → Take history…**. For a silent example, start with an empty survey in Demo and choose **Retakes → Retake example**. Select clipped take #2, then **Use replacement** to count clean take #3 once. The original stays visible with its warning. **Undo replacement** includes both attempts again. This example uses invented readings and starts no audio.

- For your own survey, stop phone sharing before editing history. Select an original to see eligible later attempts. The mode, side, position, stage, source, processing and sample rate must match. A clean Check must precede a replacement Guided or Roaming take on the same side, stage and setup. Confirm mic, gain and routing separately.
- Only a clean, independent later take can replace an original. Reusing an earlier measurement, chaining replacements or assigning one replacement twice is blocked. The original stops contributing to the comparison. Replacing a failed Check cannot qualify earlier measurements retroactively. Repeat those measurements after the clean Check.
- **Review → Takes** and the full survey HTML report identify replaced originals. CSV and Listening area compare the active takes. To remove the last take if it is a replacement, undo the choice first. A rejected or unreadable recording with no derived readings adds no take.
- **Save as…** keeps the history and choices in a new file. Reopen it and choose **Take history… → Resume target** to load the selected task into Capture. This does not activate the phone, microphone or playback. Leaving Capture or changing target clears its setup reminder.

Surveys without replacements still use the original JSON format. A survey with replacement choices uses schema 2 and requires v3.3.0 or later. Keep the original if you need it in an older release. The 120-take limit includes replaced attempts.

## Calibration readiness

![Demo A7V readings with matched settings, unknown bootloaders and a synthetic fault rehearsal](../assets/compared-310.png)

Choose **Room survey → Readiness**. Opening this tab starts no listener, connects to no monitor and accesses no audio devices. Use **Capture** to choose a mode, location and side. **Survey evidence** summarizes the selected target, even with Demo off and no monitors connected. It flags missing stages, incompatible takes and the weakest band’s evidence. See [Review](SURVEY-MAP.md) for individual bands.

1. For monitor checks, connect read-only before opening Room survey. In **Readiness**, select **Read Before**. This explicitly requests a fresh, identity-checked snapshot. Repeat with **Read After** at the other stage. The time beside each reading is UTC. Re-read After if conditions change.
2. For a previously saved [Snapshot & recovery](PAIR-RECOVERY.md) file, read After first and choose **Open Before…**. Only a valid earlier or simultaneous snapshot for the same devices, order and connection type can be compared. **Clear readings** lets you start over.
3. Review each side’s model, firmware, input, voicing, digital trim, delay, EQ, mute and power. Changes appear first and trigger a warning across the survey. A missing value stays unknown. A failed read or a result arriving 60 seconds or more after the request invalidates the current After comparison. The tab flags the last monitor reading as historical after one minute. These manual checkpoints cannot establish the settings at the exact instant of a recording. Verify the physical controls, interface and mic positions yourself.
4. If using [Phone](MOBILE.md), check the latest display receipt against the actual phone. After a minute, refresh the measurement on the phone. The elapsed time includes browser rendering and network delays. It cannot establish acoustic timing or continuous connectivity.

Snapshots stay in memory while this survey is open. **New**, **Open…** or closing the dialog clears them. Neither survey files nor exports include the private readings. With Demo enabled, **Rehearse faults** analyzes a generated clean reference, clock drift, noise, clipping and an interruption. This silent exercise adds no takes and does not qualify physical equipment.

## Plan a measurement

Start with one change you can reverse, such as moving the listening chair. Select **Before**, mark the starting position and write down the input, voicing and gain. Keep the same phone, browser, orientation, microphone, routing and output level. Measure both channels separately. Make one change and repeat the same path and checks under **After**.

| Capture | Reference | What to do |
| --- | --- | --- |
| **Check** | 5 seconds, pink noise at three levels with keyed white-noise markers | Hold still at ear height. The middle segment falls 6 dB, then returns. Check both sides before each stage. |
| **Guided** | 4.4 seconds, sweep on the selected side with two timing chirps on Left | Keep both monitors connected. Stay still at the seat and 20 cm left, right, forward and back. Record each side at each position. |
| **Roaming** | 24 seconds, level check and three white-noise markers with an 18-second pink-noise section | Stay still for the first five seconds. Move slowly during steady noise and keep recording through the final marker. Repeat at a similar pace. |

Choose the listening area, room or one of four quadrants for each route. The average weights time spent along the route. One slow section contributes more than a section you pass quickly. The six tiles identify selected areas. No coordinates, absolute sound pressure, phase or time of flight are measured.

## Use a phone or a local file

See the [phone guide](MOBILE.md) for QR pairing over trusted HTTPS and for the standalone web recorder. A paired phone needs a fresh task after a target change. The desktop also accepts a mono 16-bit PCM WAV at 44.1 or 48 kHz, up to 40 seconds. Select the matching mode, side, position and stage **before** importing. Imported files have unknown voice processing.

For an audible test, first lower the interface level, remove headphones, check the selected outputs and disable microphone monitoring. Ext bypasses the rear level knob. The digital peak limit of −36 dBFS does not establish how loud the sound will be in the room.

- **Save test WAV…** writes a stereo 48 kHz reference for separate playback. Keep the original level and channel routing. Start recording first.
- For desktop playback choose **Audio output…** and **Play test…**. Check the named device and side. Start the recorder, then confirm **Play now** within five seconds. **Stop** or **Esc** interrupts playback on the desktop. Network and microphone warnings cannot stop an audible test.
- Read the analysis on the desktop before moving. If a take fails, fix the cause and repeat. Earlier takes are preserved. For a repeatability check make two separate recordings at the same target. Do not copy an earlier take.

## What the numbers mean

Timing probes describe the network. Markers in the recorded sound locate the useful signal even if the recording starts early or arrives late. The first two noise markers estimate sample-clock drift while the phone is still. The last roaming marker checks consistency because motion also changes the travel time. Strong drift, a distorted level step, clipping, low signal quality or a lost marker can make a measurement unusable.

Compare relative response over 24 bands from 50 Hz to 10 kHz. A wide spread can indicate that placement matters. A dip at one point alone is a poor basis for changing EQ. Check nearby positions and verify any conclusion with a fixed, calibrated mic before changing a monitor. Physical phone and acoustic validation remain pending.

## Command line

These offline examples require no audio device. The first pair creates and reopens a complete simulated survey. The remaining commands generate a reference and a self-contained web recorder. The reference is a playback file. A measurement requires a separate microphone recording.

```sh
adamctl survey --example --mode Guided --output seats.json
adamctl survey --session seats.json --output seats.html
adamctl survey --mode Roaming --side Right --signal walk-right.wav
adamctl survey --page recorder.html
```

For existing recordings, create one file per revision. Keep the originals private.

```sh
adamctl survey --mode Check --side Right --capture check.wav --output baseline.json
adamctl survey --session baseline.json --mode Roaming --zone "Listening area" --side Right --stage Before --capture walk.wav --output room.json
adamctl survey --session room.json --output room.csv --json
```
