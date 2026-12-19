# Snapshot & recovery

Open **Tools → Studio → Snapshot & recovery…** with one connected A Series monitor or a pair. Try it first with a Demo pair. On a live connection, opening the window locks control. Refreshing, comparing, saving a baseline and reviewing a journal entry send no changes to either monitor.

## Capture the state you want to keep

1. Check the assignment against the physical monitors. A snapshot binds to the connected models, serial fingerprints, positions and connection type. It cannot prove which cabinet is on the left or how the audio cables are routed.
2. Select **Refresh**. The application checks each monitor separately. It compares two panel reads and checks the channel state and identity around the read. The two devices are sampled sequentially. An unavailable side prevents saving a pair, while the other reading remains visible.
3. Review **Left** and **Right**. Optionally enter the rear LEVEL position for each by sight. Refresh clears these manual entries. The network trim is a stored DSP setting and cannot establish the physical knob angle or sound pressure.
4. Choose **Set baseline** to remember these readings locally. Confirm only if you intend to replace the previous reference. For example, after deliberately setting both LEDs to 255, verify those values before adopting the new baseline.
5. Use **Save copy…** to create a separate private JSON file of the *current readings*. Choose a new file. Keep your individual [rear-panel backups](TESTING.md#verify-history-and-one-click-restore) too.

The snapshot records the UTC read time, model, four EQ settings, delay, the three LED settings, input, voicing, mute, power, digital trim, application ID when available on an A7V, bootloader component 0 and the optional manual position. It excludes recordings, network addresses, raw serial numbers and proprietary filters. Missing firmware or trim values stay unknown.

## Compare after a change or interruption

Reopen the window using the same assignment. The local baseline loads automatically. Select **Compare file…** for a saved copy or **Local baseline** to switch back. **Hide matches** keeps differences and unresolved observations in view. Check both sides separately. A different device, order or connection type invalidates a comparison even when both monitors are the same model.

A private snapshot is a read-only recovery preview. It cannot be loaded as a writable preset. **Live stereo recall and group writes remain disabled.** If a setting differs, check whether someone changed it intentionally. For an authorized correction, mute or disconnect audio upstream, verify the physical target, use only the appropriate individual control and follow the [independent restoration checks](VALIDATION-v1.0.0.md). Never infer successful recovery from a command acknowledgement alone.

## Review recent operations

For LAN controls the session keeps a bounded local journal, including linked trim commands, mute, input, voicing, power and rear-panel edits. The journal records the latest stage per side. For level changes it includes both original trims and the target value for each attempted change. Identify pulses are separate. Demo preset rehearsals retain their own [recovery workflow](PRESETS.md).

| Entry | Meaning |
| --- | --- |
| No request | No attempt recorded on that side. |
| Requested | The controller recorded its intent before dispatch. A command may or may not have reached the monitor. |
| Acknowledged | A scalar setter returned, but the direct readback has not been confirmed. |
| Verified | The requested control or panel matched its direct readback at the time. Check the whole operation too. |
| Check | The worker did not record successful completion. Even two verified side readings can have an incomplete final check. |
| Reviewed | The operator acknowledged an interruption. This makes no claim about restoration. |

On reconnect, a reminder points to any outstanding operations on the same ordered assignment. Open **Operation history**, check the UTC time and compare fresh settings before selecting **Mark reviewed**. That clears the reminder for the selected entry only. A partial read blocks this action. Existing controls retain their own immediate failure handling. Restarting or opening this view never resumes an interrupted command.

The history shows at most 96 recent entries per assignment. Older completed and reviewed entries roll off as new ones arrive. Outstanding entries are retained. At 32 outstanding operations, a warning replaces new journal entries until you review an interruption. A damaged journal blocks replacing the local baseline. A storage failure can leave gaps. A journal warning never triggers a retry or prevents an emergency mute. Keep the source muted while restoration is uncertain.

For trim changes the controller rechecks the expected starting trim, awake state and Ext voicing after recording its intent. It repeats these checks before reversing an unconfirmed increase. An intervening level change blocks that write. Independent LAN requests cannot exclude a change between the last read and the write.

## Privacy and checks

The local review database sits beside configuration history. Demo and the built-in loopback lab use temporary storage. The standalone file format is `adamaudio-controller/private-baseline`, schema 1, limited to 16 KiB. Checksums detect accidental edits. The file is unencrypted and contains linkable fingerprints, settings and any manual notes. Keep it private. Use redacted qualification reports for sharing.

Run `python -m unittest -v tests.test_pairreview` for offline checks using synthetic monitors. They cover unsupported readings, interrupted commands, identity replacement, stale state, file rejection, bounded storage and review without replay. Physical and acoustic results are recorded separately in the [hardware record](A7V-HARDWARE.md).
