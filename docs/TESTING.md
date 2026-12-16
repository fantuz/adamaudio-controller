# A7V verification guide

See the [hardware test results](A7V-HARDWARE.md) for the tested values, LED observations, voicing changes and independent restoration checks on one A7V.

## Start with Demo

The app opens in Demo. Press minus once and check that both readouts decrease by 0.5 dB. Open Rear panel, save a backup and change delay or an LED setting. Apply the simulated change. Load the file, check the preview, apply it and confirm the original values return. Select UNR in the main window to try the EQ controls. Select Ext to try delay. Compare the two channels independently.

## Try a controller in Demo

1. Select **Tools → MIDI & controllers**, scan, connect and learn one button and a relative dial. Check that learning changes only the mapping. Use the encoder's matching direction codes with acceleration disabled.
2. Choose **Done**, wait a moment, then turn the dial one tick down and one tick up. Check for two separate 0.5 dB updates. Hold a mute button and check it toggles only once. Release and press to undo.
3. Alternatively, enable global shortcuts in Settings. Map the four displayed key chords to a programmable USB device or Stream Deck. Test down, up, mute and Dim in Demo. Undo mute and Dim before continuing. Turn off shortcuts if your system reserves those keys.
4. Change the monitor connection. MIDI should disconnect. Confirm read-only operation before reconnecting MIDI and enabling any physical controls.

## Read a physical A7V

1. Close other controllers. Keep a physical source level control available. Mute the audio source upstream before selecting voicings or testing the rear knob. Ext ignores the rear level knob.
2. Use **Connect monitors**, select one monitor or a pair and connect read-only. Check the serials against the physical speakers. Open **Rear panel**. Save a backup of each monitor before editing. Files contain four EQ indices, delay, three LED settings and source voicing for reference.
3. Turn the level knob down and back to its mark, then cycle voicings, pausing five seconds per mode. Return to the initial mode. A constant digital gain value does not establish potentiometer position.
4. Close the panel before enabling writes. Make one change at a time. Confirm the monitor, old value and intended new value. Check readback and the physical control indication. If the monitor rejects an operation, check all settings before retrying. Multiple UDP commands cannot be atomic.
5. To restore, load the appropriate profile, inspect changes and explicitly apply. Reopen the profile in the other mode if any inactive controls were skipped. Profiles never switch voicing, change gain, mute, power or input, or replace proprietary DSP filters. Compare final settings and check the physical level knob before gradually bringing up the source.

## Check the LEDs without changing audio

1. Select one verified monitor and save its original settings. Record its voicing, input, sleep state, mute and reported gain separately. Leave the voicing and audio controls alone during LED checks.
2. With a clear view of the back, toggle **Rear LEDs** once and apply. Check the physical indicators and the **Reported** column. After about ten seconds, restore the original value and check both again.
3. Move to the front before toggling **Alternate colours**. Observe the status LED in the same operating state. Restore the original setting and confirm the colour returns. Record the physical observation separately from the reported switch value.
4. Reconnect read-only, save a second profile under a different filename and compare all eight settings and the voicing with the original. Verify the remaining monitor state separately. If a request times out, read the current state before attempting another change.

## Read-only command line

Run the executable from its extracted directory, using `./adamctl` or `.\adamctl.exe` as appropriate. Replace the sample IP with the discovered address.

```sh
adamctl discover
adamctl inspect 192.0.2.10 --json > before.json
adamctl panel 192.0.2.10 --seconds 60
adamctl inspect 192.0.2.10 --json > after.json
adamctl diff before.json after.json
```

## Coverage

One physical A7V confirmed discovery, identity, the Identify flash, physical selector and EQ reporting, and remote switching between UNR and Ext. All eight panel settings passed individual write and restore checks. Separate read-only sessions reproduced the original backup byte for byte. The UNR knob sweep produced no change in raw gain.

Automated tests use synthetic monitors, local UDP fixtures and offline Qt dialogs. Hardware coverage is limited to the [tested settings and modes](A7V-HARDWARE.md). The desktop restore workflow, stereo writes and MIDI mappings have been exercised in simulation. An acoustic test is still needed to measure the EQ response, delay or SPL. Use ADAM Control for firmware updates and proprietary calibration filters.
