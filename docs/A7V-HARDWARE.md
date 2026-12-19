# A7V hardware test results

## v2.9.0 brightness backup and restore

**19 December 2026 · Windows x64 · [Release code](https://github.com/fantuz/adamaudio-controller/tree/ab9ba12) · [Results sheet](VALIDATION-v2.9.0-A7V.csv) · [Readbacks and retest](https://github.com/fantuz/adamaudio-controller/issues/133#issuecomment-7873839638)**

**Right’s configuration was restored.** Left stayed at 128 throughout the test. Both final panel exports matched their own original backups byte for byte. The operator independently checked 128 on both, then chose 255 on both after the test. Those later settings are outside the restore comparison.

The [offline rehearsal](https://github.com/fantuz/adamaudio-controller/issues/133#issuecomment-7873787961) rejected locked and stale edits and a restore from the wrong monitor’s history. A valid edit and restore produced four entries. All 37 focused backup, backplate and history tests passed without skips.

With the source muted or disconnected upstream, we verified both A7Vs against the saved layout and checked each JSON backup before editing. Both were awake in Ext. The v2.9.0 session started locked and used a separate history database. Only Right’s front LED brightness could be written. Left was monitored read-only.

| History entry on Right | Left readback (0–255) | Right readback (0–255) |
| --- | ---: | ---: |
| Before edit | 128 | 128 |
| Verified edit | 128 | 32 |
| Before restore | 128 | 32 |
| Verified restore | 128 | 128 |

Right read 32 twice, 12.1 seconds apart. Its **Before edit** entry matched the independent backup. Restoring that entry by ID sent the second and final write. A separate process reopened the history and confirmed the four Right entries and zero Left entries.

After locking and reconnecting read-only, we checked all eight settings and the reference voicing on each side. Trim, mute, input and power also matched their separate baselines. The installed inspector initially returned no Left model, so the comparison stopped. A read-only retry identified both A7Vs and returned zero differences per side. No write was repeated.

**Visual comparison.** Right appeared brighter at 128 even when viewed straight on from a similar distance. Ten paired samples over 9.5 seconds showed 128 on both with Identify inactive. Colour mode and rear LED settings also agreed. No pre-edit visual baseline or optical measurement was available. At 255 the operator said both looked as before. The cause of the earlier impression is unknown. [Observation and follow-up](https://github.com/fantuz/adamaudio-controller/issues/134#issuecomment-7873903513)

This exercise used the session API and installed inspector. Desktop interaction, automatic locking after a lost connection, microphone input and playback were **NOT RUN**. The [release-time results](VALIDATION-v2.9.0.csv) remain separate.

## v2.9.0 paired controls

On 19 December 2026, with the source disconnected, we used the [same release on Windows x64](https://github.com/fantuz/adamaudio-controller/issues/132#issuecomment-7873697453) to check two A7Vs. The initial generic role check stopped at `Input Gain`. We verified the A7V object, class, signed range and value on each monitor before proceeding. The rear LEVEL positions were unknown and left untouched.

- **Identify.** Both monitors acknowledged separate pulses. Each flag was clear on the first sample within 63 ms. Neither trim changed. The observer saw Left flash first, then Right.
- **Trim.** Right alone went down 0.5 dB and returned. Both then went down 0.5 dB and returned via sequential linked commands. Each of the six writes was acknowledged and checked on both monitors. Neither exceeded its baseline. Both linked moves preserved the original offset on completion.
- **Recovery.** New read-only connections confirmed each monitor’s original trim, input, mute, power and voicing. Both panel files matched their originals byte for byte.

These are LAN control checks. Automatic step flashes, desktop interaction, stereo preset recall and acoustic response were **NOT RUN**.

## v2.9.0 read-only follow-up

**19 December 2026 · Windows x64 · [Published CLI](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.9.0) · [Results and retests](https://github.com/fantuz/adamaudio-controller/issues/131#issuecomment-7872793292)**

After publication we inspected two physical A7Vs one at a time. A separate private serial comparison matched both to the selected ADAM Control layout. The first check stopped on a session heartbeat. Waiting for the actual serial reply confirmed both assignments. This checks the saved layout only. Cabinet labels and analog routing were not checked.

| Observation | Left | Right |
| --- | --- | --- |
| Application ID on both reads | `0x12BEC6C0` | `0x12BEC6C0` |
| Bootloader component 0 | 0.1.9999 | 0.1.9999 |
| Median successful reply time on each pass | 7.00 and 7.05 ms | 7.02 and 7.10 ms |
| Stable panel samples over five seconds | 14 | 15 |
| Detected transitions or changes between inspections | 0 | 0 |

Each inspection returned 59 successful replies. Device revision was unavailable (OCA 11). The recursive listing was unsupported (OCA 8), so Explorer listed the blocks individually and found 29 objects on each monitor. Both application builds matched the locally installed ADAM Control package. Only the official utility can check for an applicable update.

The redacted snapshot comparison found no changed fields and correctly left identity unknown. A local test adapter converted the four inspection reports into two anonymous inventories, preserving position order and estimating age at the original pair export. Both application and bootloader comparisons matched. The [verification plan](VERIFICATION-PLAN.md) kept eight steps pending and hardware marked **NOT RUN**. An Explorer snapshot cannot be opened directly as an inventory.

This follow-up covers only the read-only observations in [H1](VALIDATION-v1.0.0.md). No settings commands, Identify, firmware installation, recovery, listening or acoustic tests were performed. The release-time results remain separate.

## Earlier direct Ethernet tests

**16 December 2026 · Two ADAM Audio A7Vs tested separately · Windows x64 · Direct Ethernet**

The right A7V passed all eight panel write and restore checks. The left A7V was tested for firmware and position reporting, event registration and read-only delay preview. The two speakers were never connected simultaneously during these tests.

## Application firmware and speaker positions

The owner updated the left monitor using ADAM Control 1.0.2. A private capture of that connection contained three pre-update and two post-update application replies from the same serial. The values matched the manufacturer's local state files. No capture, firmware image, personal system file or device identifier is distributed with the project.

| Monitor and source | Application build | Firmware ID |
| --- | --- | --- |
| Left, before update in the manufacturer's connection | 2022-07-06 09:28:01 | `0x09CC9701` |
| Left, after update in that connection and directly in v0.7.0 | 2024-10-31 12:27:00 | `0x12BEC6C0` |
| Right, last saved ADAM Control record | 2024-10-31 12:27:00 | Matches the bundled image timestamp |

The [decoder](../adamcontroller/firmware.py) validates the observed application response structure and calendar fields. There is no time zone in this build identifier. The bootloader remained a distinct component. The application build alone cannot establish a marketing release name or update availability.

**Positions.** ADAM Control's selected system held both A7Vs in `devicesByPosition` with distinct serials. The assignment-time exchange repeated the initial 51 queries and added seven event subscriptions. No separate position-setting command was identified. The internal file reflected the new assignment earlier than the separate save file. Both agreed after ADAM Control was closed.

**Read-only GUI verification.** With the manufacturer's utility closed, the Windows v0.7.0 Qt interface connected to the left A7V alone, matched it to Left, marked Right offline and read the new build over LAN. Flat delay preview matched the monitor at 0.0 ms. All eight reported EQ, delay and LED values matched the pre-update profile. Voicing was UNR before ADAM Control connected and Ext after the manufacturer's update. The open-source controller left the settings unchanged.

**Event coverage.** The first GUI session registered four subscriptions within a short startup deadline. With a longer bounded deadline the GUI registered all seven. The tests used simulated events to verify an idle refresh with the normal polling timer stopped. A physical change triggering a live event, simultaneous stereo operation and nonzero imported delay writes still need hardware testing.

## One-click restore after the firmware update

**Passed on one physical A7V in Ext.** The owner reported a completed update in ADAM Control. On the next read the same A7V was in Ext. The earlier tests ended in UNR. The v0.6.0 test used a new Ext backup as its baseline and left the voicing alone.

1. Qt Test drove the v0.6.0 Windows GUI offscreen with isolated preferences, a live Ethernet connection and the regular local history database. The device panel identified the expected monitor, showed the separate version fields below and kept the redacted summary free of the serial, address and local note.
2. The GUI saved a read-only profile. After enabling control, a single edit changed front brightness from 128 to 96, rear LEDs from on to off and alternate colours from off to on. The monitor reported all three changes on readback and again on refresh.
3. **Rear panel → History** showed exactly three differences against the automatic **Before edit** backup. One click on **Restore selected** returned brightness to 128, rear LEDs to on and alternate colours to off. All eight settings passed readback. The test refreshed again, exported the result and locked controls.
4. A fresh read-only connection checked the monitor twice. The baseline, original GUI backup, restored GUI backup and independent export matched byte for byte. A separate process reopened the database and verified **Before edit**, **Verified edit**, **Before restore** and **Verified restore** in order. The backup immediately before restore contained the temporary LED settings.

The monitor stayed in Ext on XLR, awake, unmuted, with raw gain zero. Bass stayed at −2 dB, Desk at 0 dB, Presence at +1 dB, Treble at 0 dB and delay at 0.0 ms. This run checked LAN readings. The visual observations below came from the earlier tests. No firmware or audio setting was written by v0.6.0. See [how to repeat the history check](TESTING.md#verify-history-and-one-click-restore).

## Multi-setting restore through the GUI

**Passed on one physical A7V in UNR.** The test ran the [v0.5.0 Qt interface](https://github.com/fantuz/adamaudio-controller/tree/v0.5.0/adamcontroller) from source on Windows x64. Qt Test drove the widgets offscreen, including Qt file pickers, the restore preview and both confirmation dialogs. The controller used its normal LAN worker with the real speaker. The test used isolated preferences and left the user's desktop settings alone.

| Setting | Initial backup | Applied together | Restored together |
| --- | ---: | ---: | ---: |
| Front brightness | 128 | 96 | 128 |
| Rear LEDs | On | Off | On |
| Alternate front LED colours | Off | On | Off |

1. The GUI connected to one serial-verified monitor in read-only mode. **Back up…** produced a new profile that matched the earlier baseline byte for byte.
2. After enabling control, **Apply 3…** confirmed the three temporary LED changes. The monitor reported the new values on readback and a subsequent refresh. A second backup captured that state.
3. **Restore…** opened the initial GUI backup. **Restore preview** showed exactly three differences. The second **Apply 3…** restored those values. The GUI verified the reply, refreshed the panel and saved the restored profile. Controls were locked again.
4. A new read-only connection checked the monitor twice. The earlier baseline, initial GUI backup, restored GUI backup and independent export were byte-for-byte identical. The temporary profile differed in only the three LED settings. EQ, delay, voicing, input, mute, sleep and gain readings stayed unchanged.

Each Apply confirmation covers a sequence of verified writes. A network interruption can leave some changes applied. Read the current state before retrying. See the [repeatable test](TESTING.md#restore-three-led-settings-together).

## Individual panel writes and restoration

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

## Version and update checks

Checked on **16 December 2026**. The controller, manufacturer software and speaker firmware use separate version numbers.

| Item | Finding |
| --- | --- |
| Open-source ADAM Controller | The device and history tests ran [v0.6.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v0.6.0) from source. The earlier file restore used [v0.5.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v0.5.0). Its Windows x64 portable archive matched GitHub's SHA-256 digest and all 241 extracted files matched the archive. |
| ADAM Control from ADAM Audio | The device panel detected Windows app version 1.0.2, consistent with [ADAM's A7V downloads](https://downloads.adam-audio.com/adam-audio/series/a7v). |
| A7V hardware and bootloader | The monitor reported hardware revision `HW v1.5` and a single component `#0 0.1.9999`. [AES70 assigns component 0 to the bootloader](https://docs.deuso.de/AES70-OCC/Data%20Types/Management%20Datatypes.html). |
| Installed speaker firmware | The standard component list and device revision query did not reveal the application build in v0.6.0. A separate A7V query in v0.7.0 confirmed the left application build directly. See [the build comparison](#application-firmware-and-speaker-positions). |

The latest A Series speaker firmware identified by name in [ADAM's change log](https://www.adam-audio.com/en/adam-control-version-change-log/) was **M4R2**, bundled with the earlier A Control 1.1.1. The 1.0.3 firmware entry concerns Sub8 PRO and Sub10 PRO. These entries cannot establish whether this A7V needs an update.

For a device-specific check, mute the source upstream and close other controllers before connecting ADAM Control. ADAM's change log warns that connection can select Ext, which bypasses the rear Level knob. Check [Global Settings in ADAM Control](https://www.adam-audio.com/content/uploads/2026/10/adam-audio-sub8-pro-sub10-pro-subwoofer-user-manual-english.pdf#page=7) for a firmware offer. Verify the voicing and settings before resuming playback.

## Final state and limits

The earlier v0.5.0 sessions ended in UNR. The v0.6.0 session began and ended in Ext. Each session finished with XLR, awake, mute off and raw gain zero. All eight profile values matched the corresponding original file. No gain command was sent during these tests. Keep the audio source muted upstream when changing voicing because Ext bypasses the rear Level knob.

Both GUI tests covered three LED settings. Windows native file pickers, mixed EQ and delay restores across voicings, EQ writes in Pure, stereo operation, physical MIDI and Stream Deck input, and persistence across power cycles remain unverified on hardware. Measuring the actual frequency response, delay or listening level requires an acoustic test.

See the [verification guide](TESTING.md) to repeat a check on another monitor. Keep private diagnostic exports and device identifiers out of public reports.
