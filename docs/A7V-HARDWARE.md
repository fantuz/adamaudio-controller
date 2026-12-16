# A7V hardware test results

**16 December 2026 · One ADAM Audio A7V · Windows x64 · Direct Ethernet**

All eight panel controls accepted a change, held it and returned to their saved values. After each test session, a separate read-only connection produced a profile identical to the original backup, byte for byte. These results cover one monitor and the values below.

## Panel writes and restoration

The tests used the [v0.5.0 controller](https://github.com/fantuz/adamaudio-controller/tree/v0.5.0) and its [panel write and readback code](../adamcontroller/backplate.py). Each test started by verifying the model, serial, voicing and eight saved values. The controller checked the object's role, class and limits, changed one setting and checked both the acknowledgement and the reported value. Further reads confirmed the change during the hold. The test then restored that field from the original backup using the [profile reader](../adamcontroller/backup.py) and checked the full panel before continuing.

| Control | AES70 object | Voicing | Original | Test | Restored | Hold |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Front brightness | `0x03030079` | UNR | 128 | 32 | 128 | 6 s |
| Bass | `0x03010065` | UNR | −2 dB | −4 dB | −2 dB | 3 s |
| Desk | `0x03010066` | UNR | 0 dB | −2 dB | 0 dB | 3 s |
| Presence | `0x03010067` | UNR | +1 dB | 0 dB | +1 dB | 3 s |
| Treble | `0x03010068` | UNR | 0 dB | −1.5 dB | 0 dB | 3 s |
| Delay | `0x03010063` | Ext | 0.0 ms | 0.1 ms | 0.0 ms | 3 s |
| Rear LEDs | `0x0303007A` | UNR | On | Off | On | 10 s, then 12 s |
| Alternate front LED colours | `0x0303007B` | UNR | Off | On | Off | 10 s, then 12 s |

Hold times are the requested observation intervals. The last two tests ran twice with a complete restore between runs. Front brightness uses a 0–255 scale. The table gives EQ and delay in the units shown in the editor. Profile files store integer steps.

### What was visible

- **Identify** produced a white front LED flash in UNR. The monitor cleared the Identify flag itself. Reported gain stayed unchanged.
- **Front brightness** visibly dimmed during the 128 → 32 → 128 test.
- **Rear LEDs** visibly went out and came back on during the repeat.
- **Alternate colours** visibly changed the front LED colour and restored its previous appearance during the repeat. The specific hues were not recorded.

### What the network reported

- **Discovery and identity.** The monitor reported A7V, HW v1.5, OCA version 1 and firmware component `#0 0.1.9999`. This component string alone cannot establish firmware update availability.
- **Explorer.** The snapshot listed 29 objects. No standard sensor objects were identified. Demo meters are synthetic. LAN readback provided no measurement of acoustic output.
- **Physical controls.** LAN readings followed three manual UNR → Ext → Pure → UNR cycles and changes to the rear Presence and Treble switches. During a separate UNR Level knob sweep, raw gain stayed at zero across 719 samples. Knob angle remains unknown.
- **Remote voicing.** With the source muted or disconnected upstream, the monitor accepted UNR → Ext and Ext → UNR. Delay was restored in Ext before returning to UNR. The profile itself never switches voicing.
- **Read-only CLI.** The packaged Windows `adamctl panel` command returned nine stable UNR samples in a three-second capture with no changes.
- **Connection recovery.** Two new-session read attempts timed out, one after EQ restoration and one before the Ext test. Fresh reads confirmed the expected state before testing continued. No write was replayed to resolve a timeout.

## Final state and limits

After the EQ and delay session and after both LED sessions, the monitor reported UNR, XLR, awake, mute off and raw gain zero. All eight profile values matched the original file. No gain command was sent during these tests. Keep the audio source muted upstream when changing voicing because Ext bypasses the rear Level knob.

The hardware tests exercised individual settings through the controller library. The desktop restore dialog was exercised in Demo. A full multi-setting restore through that dialog, EQ writes in Pure, stereo operation, physical MIDI and Stream Deck input, and persistence across power cycles remain unverified on hardware. Measuring the actual frequency response, delay or listening level requires an acoustic test.

See the [verification guide](TESTING.md) to repeat a check on another monitor. Keep private diagnostic exports and device identifiers out of public reports.
