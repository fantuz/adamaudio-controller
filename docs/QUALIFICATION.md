# Hardware qualification

Open **Tools → Diagnostics → Hardware qualification…** for a 26-check bench log. Start with a Demo pair and rehearse the steps. The wizard listens to existing controller readings and records your decisions. It never enables editing, sends a command, starts a microphone or plays audio.

Use [Verification plan](VERIFICATION-PLAN.md) for offline inventory review. Its review marks cannot become hardware results. The qualification wizard has its own session format and keeps Demo, loopback Lab and LAN records separate.

## First session

1. Connect read-only or enter Demo, then open the wizard. If you opened it while disconnected, choose **New** after connecting. You can browse instructions without a connection.
2. Select a phase, case and monitor. **Back** and **Next** move through the checks. On a pair, record each side independently, including the side expected to remain unchanged. A single monitor can record **BLOCKED** for cases requiring a pair.
3. Perform the check in the controller and inspect its result. **Hide** keeps the log available from Tools for this app session. The wizard does not authorize an operation. Observe the [hardware procedure](VALIDATION-v1.0.0.md) and [quality standard](QUALITY.md) throughout.
4. Choose a result and an observation. Add a private note if useful. Confirm the target and prerequisites for a pass, then select **Record result** before changing cases or sides. For visual checks select **Observed as expected** only after observing the expected response.
5. Use **History** to review attempts for this case and monitor. Repeating a check appends another entry. The progress bar counts cases whose latest result is **PASS** on every target. A failure or a blocked first attempt remains in the report after a successful retest.
6. Choose **Outstanding…** to see the remaining checks by monitor. Filter with **Only previously attempted** to revisit failed, blocked, inconclusive or deferred cases. Select a row and choose **Open check** to return to that case and side. Record any pending observation before navigating away.

The mode label describes the original session. Demo and Lab always show **Hardware NOT RUN**. A LAN entry is an operator observation with a channel sample from the controller. It does not certify a device, prove an audible change or measure optical output.

## Record the original and final readings

- **H01** requires a verified identity for each side. Match the serials against the cabinets privately. Do not infer identity from a model or address alone. Under **Automatic search**, record what happened for that cabinet. A direct connection can verify identity even if search missed the monitor. Conversely, finding an address cannot verify a cabinet. **Outstanding…** shows the latest search outcome above the identity checklist. A pass on H01 covers identity only.
- For **H03**, record limits, routing and physical knob positions separately and save independent backups. While the wizard is open or hidden, open **Tools → Studio → Snapshot & recovery…**, wait for a complete reading and close it. Return to the wizard within 60 seconds. The log copies all eight panel values plus trim, input, voicing, mute and power for each recorded side. Select the other side and record its baseline too. The original baseline cannot be silently replaced with different values.
- Before recording **H26**, reconnect read-only and take a new reading in **Snapshot & recovery**. A pass requires an exact match to that side’s H03 values. Check firmware, limits, physical controls, routing and upstream state separately. A missing trim cannot establish a complete baseline. Compare manually if the capture is incomplete.
- A LAN pass uses a successful controller reading received within 15 seconds, bound to the original monitor order. A failed read, changed target or expired observation prevents a pass. A change notification or another action can invalidate the panel capture. Refresh the snapshot again if prompted. For checks involving a disconnect, observe the interruption first and verify the original targets after read-only reconnection.

## Time and verify visible changes

For **H09**, **H10** and **H12**, collect separate electronic and visual evidence. Rehearse in Demo before using physical monitors. Keep the source disconnected upstream and obtain permission for the intended changes. Verify both identities and save H03 for both sides first.

1. Arrange the observer where the relevant LEDs are clearly visible. Leave the wizard visible, choose 5–120 seconds and select **Ready to observe**. A five-second countdown precedes the interval. The timer sends no commands and cannot restore anything. Hiding the wizard, changing cases or losing the connection stops the timer.
2. Use the separate controller controls only for the authorized change. For H09 watch Left dim and recover while Right stays unchanged. For H10 test the rear LEDs and alternate colours separately, restoring each option before continuing. Repeat the countdown as needed. For H12 obtain separate gain approval, verify both monitors are awake in Ext and check the limit before lowering one half-step and returning to the original. Observe the flashes on the expected side or sides.
3. Compare the intermediate electronic response with the intended outcome for each side, including unchanged peers. Restore only the authorized settings from the original records. If anything differs unexpectedly, stop, keep the source disconnected and compare fresh readings before taking action.
4. After the interval, lock controls and refresh **Snapshot & recovery**. The wizard compares each monitor to its own H03 values and names fields that differ. The timer discards any earlier snapshot. Take a new snapshot for a new case.
5. For each side choose **Intermediate readback** and a separate visual observation. A pass requires **Matched**, **Observed as expected**, a fresh restored snapshot matching H03 for that side and explicit confirmation. Only mark H10 passed after both sequences. If the readback matched but you missed the light, select **Matched**, **Missing evidence** and **INCONCLUSIVE**. Record this attempt before repeating it. Brightness settings and visual observations do not measure optical output.

## What to check

Studio **Review → Field / bench crosswalk…** maps the 22 A7V field rows (A01–A22) to related H01–H26 bench topics. It is a navigation aid, not a result conversion: an A check and an H case retain separate evidence and status. A Demo review cannot mark either hardware set passed. Exported Studio bundles therefore show every field result as **NOT RUN**.

Keep the source muted or disconnected upstream for any live change. Obtain permission for each operation, especially gain changes, connection interruptions and power cycling. Stop on unexpected gain, wrong-target activity, playback or uncertain restoration. Never interrupt a pending write. Leave the source muted until each affected monitor has been checked independently.

| Phase | Checks |
| --- | --- |
| Read-only · H01–H04 | Record discovery separately, verify cabinet identities, reverse address order, preserve baselines, inspect firmware and AES70. |
| Read-only · H05–H08 | Observe network health and desktop focus, compare repeated exports and verify read-only automation status. |
| Reversible · H09–H13 | Verify Left brightness and LED options, separate histories, step flashes and mute. |
| Reversible · H14–H18 | Check rear voicing and EQ events, Left EQ and delay, multi-setting recovery and read-only preset comparison. |
| Recovery · H19–H23 | Observe idle link loss and reconnection, restart the app, check single-monitor operation, then confirm both sides. |
| Recovery · H24–H26 | Reject stale previews, check an authorized idle restart and compare each final state to its own baseline. |

## Save, resume and share

**Save private…** creates a new local JSON file containing hashed monitor identifiers, readings and your notes. It is unencrypted. Keep it private. Save before restarting or quitting, and use a fresh filename for each checkpoint. A session accepts 512 entries, notes of 320 printable characters and a maximum file size of 2 MiB.

Choose **Resume…** with the same app version, source, models and monitor order. A checksum detects accidental changes. A damaged or mismatched file leaves the open session intact. A resumed log contains historical evidence and grants no control permissions.

**Export report…** creates HTML for reading or printing, CSV for a spreadsheet, or JSON for analysis. All three include the version, source, models, cases, attempts, UTC times, structured observations and available readings. They omit private notes, identity hashes, serials, addresses and file paths. Inspect reports before sharing. Reports cannot resume a session or restore settings. Acoustic tests remain **NOT RUN**.

## Offline regression

Run `python -m unittest -v tests.test_qualification tests.test_qualificationui` with Qt set to offscreen. These tests cover all 26 cases, separate targets, simulated connection loss, stale samples, original and final readings, history, file limits, private resume and redacted exports. They do not exercise physical monitors.
