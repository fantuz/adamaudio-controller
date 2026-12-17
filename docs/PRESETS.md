# Stereo presets

To test interrupted recall without using your current pair, open **Tools → Calibration workbench… → Recall rehearsal**. Try a complete recall, a stop after Left, a stale preview or a change before restore. The [rehearsal guide](CALIBRATION.md#7-rehearse-stereo-recall) explains the checks and disposable backup.

Open **Tools → Stereo presets…** with a left and right pair. Demo works without a LAN connection. On a live pair, opening the dialog locks monitor control and reads both channels. All edits stay in the preset draft. **Stereo recall is available in Demo only.**

## Save or compare a pair

![Current and proposed settings for two Demo monitors](../assets/presets-120.png)

1. Check the model and the **Left · now** and **Right · now** columns. **Refresh pair** reads both channels again. **Use current** replaces the draft with the latest reading.
2. Enter a preset name, for example *Desk at night*. Edit either preset column. The table marks changed settings in green and their previous values in amber. Select **Changes only** to hide matching rows.
3. Select **Save as…** to write a local JSON file. **Duplicate** creates an independent draft with a suggested name. Save that draft separately to keep both versions. Unsaved edits are discarded when you close the dialog.
4. **Open…** loads a preset into the editable columns. Select **Compare file…** to use another file as the baseline. The heading shows its name and the number of differences across both sides. **Compare pair** returns to the last monitor readings. Loading or comparing files never triggers recall.
5. **Stereo health…** reviews the last pair reading and the optional comparison file. Draft edits stay separate. Choose a reference with the same models on the corresponding sides.

Each channel stores its A Series model, input, voicing, Ext trim, mute, Bass, Desk, Presence, Treble, delay and three LED settings. The trim is a stored DSP setting in Pure or UNR. A missing trim is shown as **Unavailable**. It is never assumed to be zero. Presets exclude sleep state, physical knob position, serial numbers, network addresses and calibration data. The name you enter is saved in the file.

The JSON format is `adamaudio-controller/stereo-preset`, schema 1. It uses signed half-dB steps for trim, the same integer settings as [rear-panel backups](../README.md#configuration-history) and separate `left` and `right` records. A SHA-256 checksum detects accidental changes. File loading rejects duplicate or unexpected fields, unsupported models, invalid values and files larger than 16 KiB. A single-monitor backup or Explorer report cannot be loaded as a stereo preset.

## Recall and recover in Demo

1. Use a simulated A4V, A44H, A7V, A77H or A8H pair. Each preset channel must match the model on that side. Restore Dim, wake both monitors and enable control first. Changes to Ext trim must fit the selected ceiling.
2. Make a change on each side, for example reduce Left brightness and change Right delay. To rehearse a partial operation, check **Simulate interruption after Left**.
3. Select **Recall in Demo…** and review the before and after values. Cancel leaves the pair unchanged. On confirmation, the worker rechecks both identities and settings, saves each panel to history and saves the complete pair before changing either monitor.
4. During recall, a changed simulated channel is muted temporarily. EQ is applied in UNR, delay and trim in Ext. The requested voicing and mute state are restored last. Both channels are read back and compared with the complete preset. After success, **Preview backup** shows the previous pair for review before undoing the recall.
5. After an interruption, the **now** columns show the actual partial state. The preset columns show the original backup. Select **Recover in Demo…** and confirm to restore it. **Preview recovery** reopens this comparison if you edited the draft. Other recalls are blocked while recovery is pending. No automatic retry or rollback occurs.

![An interrupted Demo recall showing the verified Left brightness of 40 and the original value of 128 ready for review](../assets/recovery-140.png)

## Recover after restarting the app

The desktop app keeps the latest stereo operation for each Demo model. To try recovery, step the simulated level down by 0.5 dB before opening **Stereo presets…**, then interrupt a recall after Left as described above. Close the dialog and quit the app. Start the app again.

1. Select the same **Demo model**. The main window flags unfinished operations for that pair. Open **Tools → Stereo presets…**. The **now** columns show the new simulation, which starts at its defaults. The preset columns show the original backup.
2. Check the status below the table. **Pair backed up** means the original settings were saved. **Left verified** means both channels matched the expected state after the first stage. The right channel may have changed since that check. **Both channels verified** means the final readback matched. Each stage is saved before the next one starts.
3. Choose **Recovery → Preview last verified pair** to see the latest confirmed state. Return to **Preview recovery** to restore the original settings. If you reduce the trim ceiling, the original settings must still fit it.
4. Select **Recover in Demo…**, review both sides and confirm. Even if the fresh pair already matches the backup, confirmation is required to close the unfinished operation. Cancel leaves it available for later. If recovery itself is interrupted, the original recovery target is preserved.

The journal covers Demo stereo recalls and recovery only. The ordinary Demo panel history remains temporary. LAN pairs and local network simulators cannot recall these settings.

### Recovery packages and storage

- **Recovery → Export recovery package…** saves the current journal for transfer. Select **Open package backup…** or **Open package checkpoint…** to load the corresponding pair into the draft. Review and confirm any changes separately. Imports never replace a pending journal or send commands.
- The local journal lives in the `demo-recovery` directory beside the [configuration history](../README.md#configuration-history). On Windows the default A7V file is `%LOCALAPPDATA%\ADAM Controller\demo-recovery\A7V.json`. A writer lock prevents concurrent recalls for that model. The app rechecks the preview before writing, then atomically replaces each checkpoint. The next operation replaces the previous record, so export any earlier state you need.
- Journal and package files use `adamaudio-controller/demo-recovery`, schema 1. They contain the operation type, start time, stage and both sets of channel values. They exclude preset names, serials and endpoints. Files are unencrypted. SHA-256 checks detect accidental damage. The app rejects mismatched models, malformed settings, unknown fields and files over 16 KiB.
- A damaged journal blocks recall for its model. **Recovery → Set damaged journal aside…** asks for confirmation before preserving the original bytes in a `.damaged` file next to the journal. This clears the automatic recovery prompt. Import an intact exported package to review its settings.

## Verification

Run the following offline checks from the source tree with the project dependencies installed.

```sh
python -m unittest tests.test_presets tests.test_presetui tests.test_recovery tests.test_recovery_ui -v
```

The tests exercise five simulated pairs, mixed-model comparison, backup failure, stale readings, partial recall, restart and recovery, malformed files, and the Qt worker. One test exits a child process while it holds the writer lock after verifying Left. A new session detects the unfinished operation and restores the original pair after review. All test journals use temporary directories. The live read-only path uses test doubles. Physical stereo testing and live preset recall remain deferred.
