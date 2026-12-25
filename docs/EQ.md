# EQ planning and REW exchange

Open **Tools → Analysis & calibration → EQ & compare**. This tab works offline and stops any meter input when you enter it. The room measurements tab can still hold completed takes.

## Try the example

1. Select **Example**. Two synthetic curves appear in the project. **Plan EQ** starts with a flat target and a 40–500 Hz range. Gold shows the baseline, violet shows the target and green shows a model prediction.
2. Hover over the graph for frequency and dB values. Try **Gentle tilt**, lower the cut limit and compare the proposed frequencies, gains and Q. The blue-green shading marks the fitting range. Filter skirts can extend beyond it.
3. Choose **Before / after**. Green now shows an independent second example response. The table summarizes changes by frequency range. Neither example is a measurement of an A7V.
4. Use **Project → Save project…** to keep the curves and settings. Try **Export → Printable report…** to create a self-contained HTML report with the chart.

At 800 × 600 the tab uses tighter spacing automatically. In **Plan EQ**, look beside **Before** for the target and beside the frequency range for **Cuts** and **Limit**. Resizing the window preserves your selections.

![Plan EQ in an 800 × 600 window with the example response and three suggested cuts](../assets/eq-compact-131.png)

![Example comparing two synthetic responses](../assets/compare.png)

## Bring your own measurements

- **Room measurements → Review EQ…** copies the latest selected Left or Right take and opens a plan. An empty project starts with a 40–500 Hz flat target and at most one 3 dB cut. An existing project keeps its current target, range and cut limits. The original room session stays intact.
- **Add room takes** copies all current takes and qualifying spatial averages into the project. It creates a snapshot. Later changes to your audio devices or room session do not change that copy. Rename important snapshots before adding more.
- **Import…** reads full `.adamroom` sessions and the controller’s room JSON or CSV reports from v0.9.0 onward. CSV carries a quality flag. JSON also carries the original warning text. Only full sessions preserve repeat history. Choose the numbered curve in **Before**. Use one speaker at a time. Both and flagged takes are available for comparison only.
- For Room EQ Wizard, export a **single frequency response as text**. Use ascending positive frequencies in Hz, magnitude in dB and optional phase in degrees. Supported extensions include TXT, FRD, DAT, CSV and TSV. Native REW MDAT projects and ZMA impedance data are outside this importer. Use UTF-8 or ASCII. A labeled header is optional. Use one consistent delimiter.
- **Export → Selected response for REW…** writes the Before selection as frequency and relative level, plus phase if supplied. **Target curve for REW…** writes the level-matched target. In REW choose **File → Import Frequency Response**. REW needs at least five data rows. See [REW import formats](https://www.roomeqwizard.com/help/help/html/dataimport.html).
- Imported text has no independent quality or SPL verification. Check the labels, routing and signal processing yourself. Plain text shared through third-party apps can lose simulation or warning comments.

Response text and room reports are limited to 32 MiB, 128 curves and 524,288 points in total. Full room sessions allow 120 takes within 48 MiB. A project can hold 128 curves and up to 650,000 points including a custom target, within 48 MiB. The planner needs several measured points around a peak even if a two-point file is valid as a target.

![One simulated filter with a negligible predicted reduction and advice to skip EQ](../assets/eq-130.png)

## Correct a copy after measuring

1. Select the original **Before** curve. If a third-party tool already applied a mic file, skip this step. The controller cannot detect correction missing from the file metadata.
2. Set **Mic file → Orientation** to the angle specified for your microphone file and setup. Choose **Mic response** to subtract the measured microphone response, or **Correction** to add compensation values. Check the [supported file format and sign](MEASUREMENTS.md#check-a-microphone-file).
3. Review the compensation range and number of points kept. Confirm only if the microphone, sign and orientation match. The new copy retains only measured points inside the file range. Correction uses interpolation along log frequency and changes magnitude only. Phase, recording warnings and simulation status carry over. This establishes no absolute SPL reference.
4. The corrected copy becomes **Before**. The original stays in the project. To try another file, select the original again. A recorded correction disables another application to that copy. Save the project to preserve the corrected levels and number of clear room repeats. The app stores no mic file path.

Check the **Before confidence** label and its tooltip before using a prediction. Read [how confidence is screened](MEASUREMENTS.md#check-repeatability-and-channel-matching). An unstable set of repeats remains available for comparison, with EQ disabled.

### How microphone corrections match

Corrected copies in a new `.adamproj` carry the selected sign, orientation and a SHA-256 fingerprint of the parsed Hz and compensation values. The first eight characters identify the file in the desktop. Matching uses the full fingerprint. Filenames, comments, serial headers and numeric formatting do not affect it. Changing one point, the sign or orientation separates the groups. Two microphones can share the same correction values. Check the physical microphone and placement independently.

Choose **Unknown** when the orientation is uncertain. If a corrected curve lacks a known file or orientation, shared validation returns **No correction** and follow-up scoring is withheld. This includes older projects, curves corrected during a room capture and corrected curves reimported from room or REW text reports. Their levels remain available to inspect. Use the uncorrected originals to create new copies. Never apply the same compensation twice. Older versions can read the project but may discard the new fields on save.

## Guided EQ from a saved room session

Changing to an uncorrected group or opening another raw session resets
the mic choices to **Subtract** and **Unknown**. Use **Undo** within the
same group to try another file while keeping your current choices.

Open **EQ & compare → Project → Guided EQ…**. The guide works with saved files even when Demo is off. It never opens the microphone or contacts a monitor.

1. Choose **Open session…** for a full `.adamroom` file, **Current project** for the curves already open or **Example** for five simulated positions with Demo enabled. The app checks the session's integrity and screens the latest take at each position against the full repeat history. Saved JSON and CSV reports have **Unknown** repeat counts.
2. Choose a side and voicing. The table identifies each included position, the clear take count and any reason to repeat. Review skipped positions before continuing. Unstable, flagged, duplicate and unlabelled positions and combined speakers are excluded. Position averages stay out of the table. The preview covers only included rows.
3. Optionally choose **Subtract** for a measured microphone response or **Add** for supplied compensation. Select the matching orientation and **Mic file…**. Each included position receives a corrected copy. **Undo** restores the original selection. Changing groups discards unsaved copies.
4. Choose **Preview EQ…** with two or more included positions. With 3–12, use **Validate EQ…** to check both profiles. The preview uses the open project's target, range and cut limits, or the defaults for an empty workspace. Close the preview and choose **Add to project** to keep the imported positions or corrected copies. Use **Project → Save project…** to preserve the evidence. Closing the guide alone leaves the project untouched.

## Choose a target

| Target | Shape before level matching |
| --- | --- |
| Flat | Constant level |
| Gentle tilt | Falls by 0.5 dB per octave |
| Bass lift | +3 dB through 80 Hz, tapering to zero by 250 Hz |
| Load target… | One unflagged curve covering the chosen range. Two or more Hz and dB pairs suffice. Combined Both takes are for comparison only. |

If **Load target…** rejects a file, the previous target and plan remain selected. For example, a file starting at 80 Hz cannot cover a 40–500 Hz plan. Choose a file that covers the full range or narrow the range first. Editing the range to invalidate an active fit clears the prediction and disables filter export.

The desktop, CLI and project reader reject flagged or **Both** curves as custom targets. If a v1.0.0 project contains such a target, keep the original file and rebuild the plan from the original responses with a valid target. You can still import combined measurements for **Before / after** comparisons.

The planner aligns the target using the median difference across shared 500–2000 Hz data when at least half an octave is available. Otherwise it uses the selected overlap. It fits on a logarithmic frequency grid so densely sampled treble does not dominate. Bass lift changes the goal. All proposed filters are still cuts.

**Cuts** sets the maximum count from 1 to 6. **Limit** bounds the combined attenuation from 1 to 6 dB. The defaults are four filters and 6 dB. The planner looks for broad, supported peaks and checks the predicted RMS deviation from target. It may return fewer cuts or none. A deep null is a reason to check the listening position and room before reaching for EQ. Repeat measurements with fixed input gain and processing, especially with a built-in microphone.

When the planner suggests several filters, **Preview one cut** recalculates with **Cuts** set to one. Raise it to explore more filters. The side panel shows the predicted reduction in RMS deviation over the analysis band. For a reduction under 0.1 dB, it shows three decimals to make the arithmetic clear and suggests skipping EQ. This extra digit describes the model calculation. It does not imply that the microphone can resolve such a small change.

**Generic EQ filters…** exports peaking filter lines with frequency, gain and Q in [Equalizer APO text syntax](https://sourceforge.net/p/equalizerapo/wiki/Configuration%20reference/). Prediction uses [digital peaking filters](https://www.w3.org/TR/audio-eq-cookbook/) at 48 kHz. Check your processor, sample rate and channel mapping. File export has no automatic routing, gain compensation or installation. A simulated filter export needs confirmation.

The [A7V’s four rear EQ controls](https://www.adam-audio.com/en/a-series/a7v/) use discrete steps. A generic parametric plan cannot be copied into those controls directly. The planner never installs filters, edits ADAM Control profiles or sends monitor commands.

## Multi-position EQ

Open **Tools → Calibration → Analysis & calibration → EQ & compare → Project → Multi-position EQ…**. The preview finds one set of cuts for a single speaker across several microphone positions. It leaves the open project and speakers unchanged.

**Source** lists compatible project groups and, with Demo enabled, four examples. **Profile** selects the strategy for the preview. Click either list or press **F4** while it has focus. Use the arrow keys and **Enter** to select a row, or **Escape** to keep your current choice. Longer lists scroll. **End** jumps to the last choice and **Home** returns to the first.

To try the preview in Demo, start with the three-position examples.

1. Choose **Example · Shared peaks**. With **Conservative**, three simulated positions support a cut around 80 Hz. The 340 Hz peak belongs to just one position and gets no dedicated cut.
2. Choose **Standard** to review a second shared cut near 200 Hz. Select a row to plot its response, target and prediction. **Benefit** is the decrease in RMS error, in dB. The largest individual improvements appear first.
3. Choose **Example · Conflicting positions**. The power mean improves in Standard, but the predicted error grows 20 cm to the right. Switch back to Conservative to see why it leaves this setup alone.

**Shared cuts (benefit)** ranks the filters by their individual contributions. For each cut the planner removes just that cut and computes the mean increase in RMS error across the individual positions. A larger positive value means that removing the cut costs more. Interacting filters can make these contributions differ from the combined benefit. The JSON report includes this ranking in `ranked_cuts`.

![The average improves but the right-hand position has 0.911 dB more predicted error](../assets/multieq-140.png)

For your own data use **Add room takes** or import a room report with at least two distinct positions. Select the desired group in **Source**. The dialog groups eligible curves by Left or Right, voicing tag, simulation status and [microphone correction](#how-microphone-corrections-match). It excludes combined, flagged, unlabelled and averaged responses. Keep one curve per position in each group. Duplicate positions need to be resolved in the project. Verify the same mic, correction file, orientation, input gain and routing yourself. Matching labels alone cannot establish this.

Project groups use the target, range, filter count and cut limit from **Plan EQ**. The profiles cap these settings further. All four examples start from the default flat target at 40–500 Hz.

| Profile | Maximum | Rule for accepting a cut |
| --- | --- | --- |
| Conservative | 1 cut, 3 dB total | Every position must support the peak and improve. The score gives equal weight to the average and smallest benefit. |
| Standard | 4 cuts, 6 dB total | A strict majority must support the peak and a strict majority must improve. The score uses average benefit. Check each negative value before considering any change. |

Only shared frequency coverage contributes. Each response is level matched separately to the target using the same midrange rule as **Plan EQ**. The **Power mean** row averages the aligned curves in linear power before measuring RMS error. An average can hide a loss at one position. The planner scores the individual positions equally and looks for broad peaks within a sixth of an octave of each other. Every prediction uses the same 48 kHz filter model. A shared microphone bias can still resemble a room peak. Repeat the measurements to assess any real change.

**Export JSON…** saves the profile, predicted cuts, simulation flag, position labels, voicing tag, RMS results and warnings. Review the labels before sharing. The report contains no audio or source paths and cannot be loaded as a monitor preset.

### Validate EQ at held-out positions

In **Multi-position EQ**, select a group of 3–12 compatible positions and choose **Validate EQ…**. The dialog tests Conservative and Standard side by side. With Demo enabled, try **Five positions · Shared peaks** and then **Five positions · Conflict**.

1. The planner leaves one position out, fits cuts to the others and scores those cuts against the omitted response. It repeats this for every position and both profiles. A five-position example produces ten predictions. Close the dialog to cancel between fits.
2. In **Positions**, read **Benefit** as the reduction in RMS error in dB. Select a row to inspect the cuts fitted for that test alone. In the conflict example, Standard improves four positions but increases error at **20 cm right**. Each row has its own test cuts. The main preview still fits all positions together.
3. In **Frequency consistency**, compare how many omitted positions improved or worsened in each band. The table groups the shared analysis grid into roughly third-octave bands from the low end of the common coverage. Averages include positions with zero change.
4. Use **Printable report…** to save both profiles and the band breakdown to a new local HTML file. Check position and voicing labels before sharing.

| Model result | Meaning across the omitted positions |
| --- | --- |
| Conflict | At least one position has higher predicted RMS error. |
| Repeated input | Two positions have identical non-flat responses in the shared band after level matching. Repeat the measurements independently. A conflict still takes priority. |
| Consistent | Every position improves by at least 0.1 dB. |
| Limited | Some benefit, no losses, and at least one improvement below 0.1 dB or no change there. |
| No benefit | No predicted change at any position. |

These labels describe model consistency. Every fit uses the same target and shared frequency range. The omitted position contributes no measured levels or peak candidates to its fit. Verify microphone placement, correction, gain and setup independently. A shared microphone bias can affect all positions. The test applies no EQ and cannot establish an acoustic improvement.

### Understand the EQ recommendation

![Simulated conflict with a 0.437 dB average benefit but a 1.598 dB loss at the worst held-out position](../assets/eq-decision-340.png)

In **Validate EQ…**, read the recommendation above the position table. Select **Why this choice?** to compare the profiles. **Held-out mean** and **Held-out min** summarize the individual test fits. **Preview min** shows the smallest benefit when one set of cuts is fitted to all positions together. The desktop, printable report and command line use the same rules.

1. Each profile needs a reduction in predicted RMS error of at least **0.10 dB at every position** in both tests. **Meets floor** checks these two minima. A positive average can still hide a loss.
2. When both qualify, prefer **Conservative** unless **Standard** adds at least 0.10 dB to the held-out mean and preserves or improves both minima. If only one qualifies, consider that profile. If neither qualifies, choose **No correction**.
3. Check **Evidence** before relying on the result. Matching non-flat responses under different labels block both profiles. For measurements, the least repeated position sets the [confidence level](MEASUREMENTS.md#check-repeatability-and-channel-matching). **Unknown** or **Single** means no correction until each position has at least two clear takes. With repeats but no mic correction (**Limited**), only Conservative is eligible. **Repeatable** with known correction and orientation allows both profiles. **Unknown mic** withholds advice for corrected curves with incomplete metadata. Import a full room session or use **Add room takes** and save the EQ project to retain repeat counts.

**Demo** uses simulated responses to demonstrate the decision without establishing measurement confidence. The five-position shared example favors Standard. The conflict example recommends no correction even though Standard improves the held-out average by about 0.44 dB, because error at **20 cm right** increases by about 1.60 dB in its test fit. The full preview predicts a 1.25 dB increase there.

The 0.10 dB threshold is a screening rule for predictions. It establishes neither audibility nor microphone accuracy. The recommendation leaves the selected profile, project and monitors unchanged.

### Check an independent follow-up

In **Multi-position EQ**, select the original group and the profile you want to check. Choose **Follow-up… → Open follow-up…** to load separate responses from a room session, JSON or CSV room report, or another EQ project. For a corrected baseline, prepare the follow-up in a separate project with the same mic file, sign and orientation. Preserve the original baseline project. The selected preview supplies the target, analysis band and shared cuts, including when the follow-up project's settings differ.

With Demo on, try **Five positions · Shared peaks → Follow-up… → Example follow-up**. The mean improves by about 0.505 dB while **20 cm right** worsens by about 0.287 dB. The example uses separate simulated response changes. It does not apply filters or play sound.

| Column | How to read it |
| --- | --- |
| Before | Original RMS error against the selected target. |
| Predicted | RMS error predicted for the same set of shared cuts at every position. |
| Follow-up | RMS error of the new response using the original position's level offset. Gain changes remain visible. |
| Benefit | Before minus Follow-up. A negative number means the new response moved farther from target. |
| Residual | RMS difference between the new and predicted response curves. Lower values indicate closer agreement. |

Only matching positions contribute to the summary. Position labels ignore case and surrounding spaces. The side, voicing, source type and recorded correction must match. Missing, flagged, duplicate or incompatible rows show a reason and blank scores. The follow-up must span the original band with at least two points in it and no gaps larger than a sixth of an octave. Identical data reused from the baseline or between follow-up positions cannot establish independence. Verify the microphone, gain, routing, independent captures and actual external filter settings yourself.

**Export JSON…** and **Export CSV…** write new files using the table's row numbers. Both omit names, voicing labels, paths, microphone identifiers and raw curves. JSON includes the preview filters and represents missing scores as `null`. CSV leaves them empty. The comparison describes the supplied data. Only independent physical measurements can verify an acoustic result.

## Compare before and after

Use a new measurement after applying a change independently. Keep the same channel, microphone, placement, processing, input gain and routing. Import both responses. Adding a second individual response selects comparison automatically. In larger projects select **Before / after** and choose both entries explicitly. Simulated and real curves cannot form one pair.

The change is **After minus Before**. Raw mode preserves level differences. **Match levels** adds one constant offset to After, using the same midrange or overlap rule as target alignment. It helps compare shape. Leave it off to check gain changes. The offset is shown and included in CSV. RMS difference describes the size of a change. It does not establish an improvement. Compare the new measurement with the same target to judge that.

Comparison uses the common part of the selected frequency range at about 96 samples per octave. The table shows the signed mean and peak absolute change in each populated band. Very narrow spikes may fall between analysis points. Use the original data to investigate fine detail.

**Mixed mic correction** warns that only one curve has a recorded correction. A difference could come from the microphone file alone. Even when both are corrected, verify the same file and orientation. Desktop comparisons, printable reports and the `compare-response` command show these notes. CLI JSON includes a `warnings` list. Desktop analysis CSV includes `before_mic_corrected` and, for comparisons, `after_mic_corrected`.

After a save or export, the current warning remains beside the confirmation at the bottom of the tab. Changing the analysis updates the warning. The printable report keeps the analysis advice and omits the file operation message.

## Save and share

A local `.adamproj` file contains response data, optional phase, labels, quality flags, simulation status, custom target and analysis choices. Reopening recomputes the plan. Raw mic audio, live control state and device IDs are excluded. File stems can become curve names. Review names before sharing projects, reports or REW exports. Keep original room reports for timing, decay, waterfall and impulse data.

Analysis CSV includes the selected frequencies and either the prediction, target and filter change or the two displayed responses, difference and level offset. For importing a measurement again, use the project, original room report or REW response export.

## Command line

From a standalone CLI folder use `.\adamctl.exe` on Windows or `./adamctl` on macOS and Linux. From the repository use `python -m adamcontroller.cli`. The first two examples use the bundled synthetic response. Substitute your own files in the remaining examples.

```text
adamctl curves examples/response.txt
adamctl plan examples/response.txt --target gentle-tilt --low 40 --high 500
adamctl curves room.json --json
adamctl plan room.json --index 1 --max-filters 4 --max-cut 5 --json
adamctl plan left.txt --custom-target target.txt --eq-text
adamctl compare-response before.txt after.txt --low 40 --high 500 --match --json
adamctl compare-response room.json room.json --before-index 1 --after-index 2
```

Indices start at 1. Use `--allow-simulation` with `--eq-text` only for a deliberate synthetic example. These commands read local response files and print results. They do not open an audio stream or contact a speaker.

For a [multi-position recommendation](#understand-the-eq-recommendation), try these commands. The first three print Standard, Conservative and No correction respectively. The one-cut example caps both profiles at one cut and 3 dB. For an EQ project with several groups, supply the group number in the desktop **Source** order, starting at 1. The JSON summary omits file paths, position names, voicing tags and raw curves.

```sh
adamctl recommend-eq --example shared
adamctl recommend-eq --example one-cut
adamctl recommend-eq --example conflict --json
adamctl recommend-eq --project session.adamproj --group 1 --json
```
