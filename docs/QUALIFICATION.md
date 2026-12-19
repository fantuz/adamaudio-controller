# Hardware qualification

Open **Tools → Diagnostics → Hardware qualification…** for a 26-check bench log. Start with a Demo pair and rehearse the steps. The wizard listens to existing controller readings and records your decisions. It never enables editing, sends a command, starts a microphone or plays audio.

Use [Verification plan](VERIFICATION-PLAN.md) for offline inventory review. Its review marks cannot become hardware results. The qualification wizard has its own session format and keeps Demo, loopback Lab and LAN records separate.

## First session

1. Connect read-only or enter Demo, then open the wizard. If you opened it while disconnected, choose **New** after connecting. You can browse instructions without a connection.
2. Select a phase, case and monitor. **Back** and **Next** move through the checks. On a pair, record each side independently, including the side expected to remain unchanged. A single monitor can record **BLOCKED** for cases requiring a pair.
3. Perform the check in the controller and inspect its result. **Hide** keeps the log available from Tools for this app session. The wizard does not authorize an operation. Observe the [hardware procedure](VALIDATION-v1.0.0.md) and [quality standard](QUALITY.md) throughout.
4. Choose a result and an observation. Add a private note if useful. Confirm the target and prerequisites for a pass, then select **Record result** before changing cases or sides. For visual checks select **Observed as expected** only after observing the expected response.
5. Use **History** to review attempts for this case and monitor. Repeating a check appends another entry. The progress bar counts cases whose latest result is **PASS** on every target. A failure or a blocked first attempt remains in the report after a successful retest.

The mode label describes the original session. Demo and Lab always show **Hardware NOT RUN**. A LAN entry is an operator observation with a channel sample from the controller. It does not certify a device, prove an audible change or measure optical output.

## Record the original and final readings

- **H01** requires a verified identity for each side. Match the serials against the cabinets privately. Do not infer identity from a model or address alone.
- For **H03**, record limits, routing and physical knob positions separately and save independent backups. While the wizard is open or hidden, open **Tools → Studio → Snapshot & recovery…**, wait for a complete reading and close it. Return to the wizard within 60 seconds. The log copies all eight panel values plus trim, input, voicing, mute and power for each recorded side. Select the other side and record its baseline too. The original baseline cannot be silently replaced with different values.
- Before recording **H26**, reconnect read-only and take a new reading in **Snapshot & recovery**. A pass requires an exact match to that side’s H03 values. Check firmware, limits, physical controls, routing and upstream state separately. A missing trim cannot establish a complete baseline. Compare manually if the capture is incomplete.
- A LAN pass uses a successful controller reading received within 15 seconds, bound to the original monitor order. A failed read, changed target or expired observation prevents a pass. A change notification or another action can invalidate the panel capture. Refresh the snapshot again if prompted. For checks involving a disconnect, observe the interruption first and verify the original targets after read-only reconnection.

## What to check

Keep the source muted or disconnected upstream for any live change. Obtain permission for each operation, especially gain changes, connection interruptions and power cycling. Stop on unexpected gain, wrong-target activity, playback or uncertain restoration. Never interrupt a pending write. Leave the source muted until each affected monitor has been checked independently.

| Phase | Checks |
| --- | --- |
| Read-only · H01–H04 | Discover and verify identities, reverse address order, preserve baselines, inspect firmware and AES70. |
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
