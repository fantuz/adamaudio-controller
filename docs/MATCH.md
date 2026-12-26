# Stereo match · v2.0.0

Use a measured Left–Right difference to plan a trim for **one simulated pair**. Try the change and its recovery on a private copy before deciding whether to save anything. The workflow works offline. It never opens the mic, plays a sweep, starts a network service or changes a physical speaker.

## A first run with an A7V pair

1. Start in **DEMO**. Open **Tools → Studio • rooms and groups…**. Select **Main studio** or the **Main and desk** group and highlight the A7V row in Control.
2. Choose **Stereo match…**. Studio stops Lab and Automation to prevent competing changes. The **Pair** selector lists only the A Series pairs within the current target. A group is never adjusted as a unit here. Switching the pair reloads the generated reference.
3. Look at **Measurement**. In the 500–2000 Hz band the reference has Left 1.50 dB louder. With the starting examples, Left moves from −9.0 to −10.5 dB. Right stays at −8.5 dB. The predicted gap is 0.00 dB. Different trims can produce the same acoustic level because the speakers and room contribute to the measurement.
4. Choose **Test interruption**. The simulation stops after toggling mute, before changing trim. Confirm **Interruption recovered**. Only report export is available on this path.
5. Choose **Back to review → Rehearse**. Check the six events. Both the complete and interrupted paths must return to the starting settings and preserve every other pair. The original Studio remains unchanged during the exercise.

![The simulated measurement, trim changes and predicted gap](../assets/match-200.png)

## Use your files

- **Open pair…** takes Left first and Right second. Use one magnitude trace per file, such as two REW text exports. Preserve the relative level between files. Do not normalize them separately.
- **Session…** reads a saved room session or full room JSON. It selects the latest individual Left and Right takes for the saved position and voicing. A combined trace cannot replace separate channels.
- Confirm consistent source level, input gain, mic, placement and orientation. Use comparable calibration and correction. The app can check recorded metadata and quality flags. It cannot verify settings omitted from an external file.
- Choose **500–2000**, **200–2000** or **1000–4000 Hz**. The planner samples the difference on a common logarithmic grid and takes the median. Positive means Left is louder. Negative means Right is louder. The cut uses the nearest 0.5 dB, with a quarter-step tie rounded away from zero. Only the louder side can be reduced. Below 0.25 dB no adjustment is needed.
- **After pair…** or **After session…** adds a separate follow-up reading. **Before** is the input difference. **Predicted** assumes only the proposed trim changes. **After** is the supplied follow-up, even if it disagrees. A dash means there was no follow-up. These are relative levels, not calibrated SPL.
- Changing the band or measurements invalidates the earlier rehearsal. A new source needs a fresh review. **Clear after** removes the comparison without replacing the baseline.

The planner rejects sparse coverage, flagged takes, incompatible metadata, a mismatch above 6 dB or a 10th-to-90th percentile spread above 6 dB. Review routing and repeat the measurements. Restore Dim first. A cut below the −20 dB floor is blocked. Mute and the pair ceiling are preserved.

## Read the recovery record

![Rehearsal verifies automation, readback and restoration on the Demo copy](../assets/recovery-200.png)

The exercise checks the copied baseline, expires a queued request after 500 simulated milliseconds and submits a fresh mute toggle through the in-memory automation queue. For a full rehearsal the original mute state is restored before the matched scene is checked. The interruption path goes straight to recovery. In both cases the app checks current settings before restoring, verifies the result and compares the untouched pairs and their histories. A failed check blocks transfer. The check covers the local software path only.

| Action | Result |
| --- | --- |
| **Export JSON…** | Save a new report containing version, model, starting and planned levels, correction and simulation flags, band, differences and rehearsal events. It omits paths, room names, pair IDs, tokens and raw traces. It cannot restore a Studio. |
| **Save project…** | After a full rehearsal, create a local Studio project at the original settings with **Original** and **Matched** scenes and no cues. It includes the whole Studio, names, IDs and undo history. Keep it private. These are new scenes in a new project. Other project files and their schedules are unchanged. |
| **Apply to Studio…** | After a full rehearsal with a nonzero cut, review the pair and confirm. The app rechecks the ID, model, baseline and limits, updates that pair and returns to Control. Use **Undo for pair** on the selected row to reverse the change. |
| **Close** | Leave the saved Studio untouched if you have not applied a change. Restart Lab or Automation manually when needed. |

A changed target or stale preview requires a new review. If Studio reports an unsaved change, check folder permissions and use **Retry save**. Project and report exports require unused filenames.

## Repeat from a terminal

Use the bundled or standalone **adamctl**. From a checkout, substitute `python -m adamcontroller.cli` for `adamctl`.

```text
adamctl match
adamctl match --model A7V --interrupt --json
adamctl match --model A4V --project-out comparison.json
adamctl match --pair left.txt right.txt --after-pair left2.txt right2.txt --same-reference --json
adamctl match --session before.json --after-session after.json --band 200-2000 --same-reference
```

Each command creates an independent example Studio. Select A4V, A44H, A7V (default), A77H or A8H. The CLI uses the first example pair of the requested model and runs by its generated ID. Omitting input uses the synthetic reference. Only pass `--same-reference` after checking the setup. An after measurement requires an imported baseline.

`--json` writes a deterministic report to stdout. A successful complete run reports `verified`. An intentional interruption reports `recovered` only after restoration. Both exit 0. Invalid inputs or failed checks exit 2. Use `--project-out` on a complete run and open the file via **Studio → Studio projects… → Open…**. No command applies a change to an existing Studio.

[Coverage and limitations](https://github.com/fantuz/adamaudio-controller/blob/main/docs/COVERAGE.md) · [Working with projects](https://github.com/fantuz/adamaudio-controller/blob/v2.0.0/docs/PROJECTS.md)
