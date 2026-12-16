# Stereo presets

Open **Tools → Stereo presets…** with a left and right pair. Demo works without a LAN connection. On a live pair, opening the dialog locks monitor control and reads both channels. All edits stay in the preset draft. **Stereo recall is available in Demo only.**

## Save or compare a pair

![Current and proposed settings for two Demo monitors](../assets/presets-120.png)

1. Check the model and the **Left · now** and **Right · now** columns. **Refresh pair** reads both channels again. **Use current** replaces the draft with the latest reading.
2. Enter a preset name, for example *Desk at night*. Edit either preset column. The table marks changed settings in green and their previous values in amber. Select **Changes only** to hide matching rows.
3. Select **Save as…** to write a local JSON file. **Duplicate** creates an independent draft with a suggested name. Save that draft separately to keep both versions. Unsaved edits are discarded when you close the dialog.
4. **Open…** loads a preset into the editable columns. Select **Compare file…** to use another file as the baseline. The heading shows its name and the number of differences across both sides. **Compare pair** returns to the last monitor readings. Loading or comparing files never triggers recall.

Each channel stores its A Series model, input, voicing, Ext trim, mute, Bass, Desk, Presence, Treble, delay and three LED settings. The trim is a stored DSP setting in Pure or UNR. A missing trim is shown as **Unavailable**. It is never assumed to be zero. Presets exclude sleep state, physical knob position, serial numbers, network addresses and calibration data. The name you enter is saved in the file.

The JSON format is `adamaudio-controller/stereo-preset`, schema 1. It uses signed half-dB steps for trim, the same integer settings as [rear-panel backups](../README.md#configuration-history) and separate `left` and `right` records. A SHA-256 checksum detects accidental changes. File loading rejects duplicate or unexpected fields, unsupported models, invalid values and files larger than 16 KiB. A single-monitor backup or Explorer report cannot be loaded as a stereo preset.

## Recall and recover in Demo

1. Use a simulated A4V, A44H, A7V, A77H or A8H pair. Each preset channel must match the model on that side. Restore Dim, wake both monitors and enable control first. Changes to Ext trim must fit the selected ceiling.
2. Make a change on each side, for example reduce Left brightness and change Right delay. To rehearse a partial operation, check **Simulate interruption after Left**.
3. Select **Recall in Demo…** and review the before and after values. Cancel leaves the pair unchanged. On confirmation, the worker rechecks both identities and settings, saves each panel to history and saves the complete pair before changing either monitor.
4. During recall, a changed simulated channel is muted temporarily. EQ is applied in UNR, delay and trim in Ext. The requested voicing and mute state are restored last. Both channels are read back and compared with the complete preset. After success, **Preview backup** shows the previous pair for review before undoing the recall.
5. After an interruption, the **now** columns show the actual partial state. The preset columns show the original backup. Select **Recover in Demo…** and confirm to restore it. **Preview recovery** reopens this comparison if you edited the draft. Other recalls are blocked while recovery is pending. No automatic retry or rollback occurs.

Recovery remains available if you close and reopen the dialog in the same Demo session. The journal and Demo history use temporary storage. **Save as…** exports a durable copy before you switch pairs or quit. This feature does not recover a previous process after a crash.

## Verification

Run the following offline checks from the source tree with the project dependencies installed.

```sh
python -m unittest tests.test_presets tests.test_presetui -v
```

The tests exercise five simulated pairs, mixed-model comparison, backup failure, stale readings, partial recall and recovery, malformed files, and the Qt worker. The live read-only path uses test doubles. Physical stereo testing and live preset recall remain deferred.
