# Six offline workflows in v1.4.0

Start with the **DEMO** badge visible. The examples below need no speakers, microphone or playback. The lab uses temporary loopback ports on the same computer. Stay in Demo for the recovery exercise.

## Stereo health

Open **Tools → Stereo health…**. In the example, the two channels have intentionally different delays and trims. The right input and Presence differ from the reference. Select a row to see a proposed correction, then check **Needs review** to hide matches and expected differences.

![Stereo health example with two changes and expected trim and delay differences](../assets/health-140.png)

1. **Open pair…** reads a [stereo preset](PRESETS.md) as the current pair and clears previous attachments. **Reference…** loads another preset with the same models on the corresponding sides. From **Stereo presets → Stereo health…**, the current pair comes from the last readback. A comparison file, if loaded, is the reference. Unsaved edits are separate.
2. With no reference, use **Intentional differences** to acknowledge an expected EQ, delay, trim or LED offset for this review. Model, routing, mute and voicing differences still need review. With a reference, the inspector compares each side to its own target. A setting can drift even when Left and Right agree with one another.
3. **Explorer files** accepts one saved [Explorer report](AUDIT.md) per side. Use **Clear both** to remove the example attachments first. Each report must match its slot's model. Two reports cannot mix simulated and device data or identify the same visible serial. A preset carries no serial, so check the assignment and capture dates yourself. Firmware dates describe saved snapshots. Use the [official utility](../README.md#check-for-a-firmware-update) to verify available firmware.
4. **Export → HTML…** creates a printable report. **JSON…** saves the same findings for analysis. Exports include settings, whether attached evidence is simulated, the reference values and suggestions, including hidden rows. They omit serials, file paths, addresses and preset names. Review the contents before sharing.

| Result | Meaning |
| --- | --- |
| Drift | At least one known setting differs from its positional reference. Review the proposed change before editing anything. |
| Check | An unexpected difference needs investigation. A mismatch alone does not prove a fault. |
| Unknown | Missing trim, incomplete evidence or a property present on one side only. Missing readings are never treated as zero. |
| Expected | An asymmetric setting matches its reference or was marked intentional for this review. |
| Match | The available values agree. Matching capabilities alone cannot establish write support. |

The inspector sends no requests or changes. Stored Ext trim and acoustic sound pressure are separate quantities.

## Check a half-dB step

Open **Tools → Analysis & calibration → Live meter → Repeats…**. Run the **Reference** and **Built-in · compressed** examples. Both can repeat reliably, but only one produces the requested change. Compare them with **Gain drift**. The [measurement guide](MEASUREMENTS.md#repeated-step-checks) covers recording, screening limits and the CSV format.

## Try EQ at three positions

In **Analysis & calibration → EQ & compare → Project → Multi-position EQ…**, select **Example · Conflicting positions** and **Standard**. Review the position with a negative benefit and compare the Conservative result. [How to interpret per-filter benefit](EQ.md#multi-position-eq).

## Compare subwoofer alignments

In **Room planner**, tick **Include sub** and select **Optimise sub…**. Switch the listening point and compare the gold reference with the prediction. **Use in planner** changes the sketch only. See the [model and search limits](PLACEMENT.md#rank-subwoofer-alignments).

## Repeat a network failure

In **Tools → Virtual speaker lab… → Scenarios…**, select a model and run the eight cases. A pass means the controller handled the simulated failure as expected. Save and reopen a plan, or run `adamctl scenarios --json`. See the [case list and exit codes](LAB.md#run-fault-scenarios).

## Rehearse an interrupted recall

In **Tools → Stereo presets…**, change the brightness on each simulated side. Select **Simulate interruption after Left**, then **Recall in Demo…** and confirm. Quit the application fully. On the next launch, select the same model, inspect the checkpoint and review the original settings before confirming **Recover in Demo…**. Read the [recovery and storage guide](PRESETS.md#recover-after-restarting-the-app) for package import, integrity checks and interrupted recovery.

[Offline test results](TESTING.md#v140-offline-checks) · [Release tracker](https://github.com/fantuz/adamaudio-controller/issues/1)
