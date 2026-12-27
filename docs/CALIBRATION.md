# Calibration workbench

## Calibrate an A7V with Demo off

Open **Tools → Calibration**. You can leave **Enable Demo mode** unchecked. For measurement and file analysis you can stay **OFFLINE** or connect your A7Vs and leave editing off.

| Goal | Choose | What unlocks the next step |
| --- | --- | --- |
| Compare measurements | **Calibration workbench → Stereo & room → Open pair…** | Select separate left and right REW files. **Session…** opens a saved room session. |
| Use a measurement microphone | **[Analysis & calibration](MEASUREMENTS.md) → Find devices** | Select a microphone to enable **Start mic**. A speaker LAN connection supplies no microphone signal. |
| Use a phone or WAV | **[Room survey](SURVEY.md) → Capture** | Start a new survey for recordings. On **Phone**, choose **Start pairing** and follow the [recorder guide](MOBILE.md). |
| Review an EQ plan | **Analysis & calibration → EQ & compare** | Import a [response file](EQ.md) or select a completed take. The result is a prediction. |
| Review speaker positions or delay | **Speaker layout & calibration** | Connect the monitor first. A matching ADAM Control profile with delay data enables preview. Applying a change separately requires the correct monitor, Ext and confirmation. |

With Demo off the workbench has three tabs, **Microphone**, **Stereo & room** and **Subwoofer**. It reads files without starting audio or sending speaker commands. Relative levels cannot establish sound pressure at the seat. Importing a response does not install filters on your monitors.

## Practice with examples

Enable [Demo](../README.md#optional-demo) for the examples below and the fourth tab, **Recall rehearsal**. The separate [Studio → Stereo match…](MATCH.md) tool rehearses a reversible trim plan with simulated monitors. It keeps the predicted gap separate from a follow-up reading.

**Quick check** — Open **Microphone**, select **Example mic**, then **Reset trial → Review pair**. In **Stereo & room**, choose **500–2000 Hz**. Left should be 1.50 dB louder. The proposed 1.5 dB cut to Left predicts a zero gap. Choose **Room example** to see a different pair with simulated impulse responses.

## 1. Keep microphone profiles

![Example microphone with simulated response error and correction](../assets/mic-170.png)

In **Microphone**, choose **Import…** for each [calibration text file](MEASUREMENTS.md#check-a-microphone-file). Use an anonymous alias and the orientation for that file. **Mic response** subtracts the supplied values. **Additive correction** adds them. Check the point count, frequency range and correction range before proceeding.

Switch profiles in the first selector. **Edit…** changes the alias, angle or sign convention. **Remove** only affects the open library. Use **Save library…** before closing and **Open library…** to reload. The checksummed JSON stores up to 16 imported profiles and 120,000 points in total, including aliases and the active selection. Source paths and sensitivity headers are omitted. Check the mic serial and orientation independently.

## 2. Test bias, tilt and noise

**Example mic** matches the default +1.5 dB bias at 1 kHz and +0.7 dB per octave tilt. Compare raw and corrected error for **Left** and **Right**. With noise off, corrected RMS error should fall from 2.27 dB to 0.00 dB. Change the bias or tilt to test a mismatched file.

**Left SNR** sets a repeatable signal-to-noise ratio before mic coloration. Both channels receive equal noise power. Right is 1.5 dB quieter and arrives 0.75 ms later. At 20 dB on Left, Right has 18.5 dB. **Review pair** is disabled if either side falls below 20 dB. Reset the trial to retry. These controls affect only the synthetic pair.

## 3. Compare speaker levels

In **Stereo & room**, choose a source.

- **Reference** loads the clean synthetic pair.
- **Open pair…** takes two separate [response files](EQ.md), Left first, one trace per file.
- **Session…** uses the latest Left and Right takes for the saved selection’s position and voicing. Combined Both takes cannot substitute for separate channels.

For external data, confirm matching source level, input gain, microphone, orientation and seat. Avoid individually normalized exports. For uncorrected files or sessions, choose **Apply mic** before setting a baseline. This applies the imported profile selected on **Microphone** to copies of both traces. It changes magnitude only and keeps the shared frequency coverage. Skip it if correction was already applied. Third-party text can lose correction and simulation flags.

Choose a band covered on both sides with gaps no wider than 1/6 octave. The median Left minus Right difference sets the proposed cut to the louder side, rounded to 0.5 dB. Spread is the 90th minus 10th percentile of the differences. If spread or absolute mismatch exceeds 6 dB, check routing and placement before repeating.

## 4. Inspect room peaks and arrivals

**Room example** and full sessions provide impulses. Arrivals are 1–50 ms after each channel’s strongest peak and at least 5% of its amplitude. The times cannot establish interspeaker delay. Ordinary frequency files lack these impulses.

Bass screening needs 20–400 Hz coverage. It lists up to five peaks per side at least 3 dB above nearby shoulders. Treat these as candidates to check at other positions. A peak alone cannot identify a room dimension or justify an EQ cut.

## 5. Compare runs and export evidence

Choose **Set Before**, load the second pair at the same position and compare in the same band. If you used **Apply mic**, the workbench keeps that correction for the next raw import. Match simulation and correction status. A positive reduction means the absolute channel gap narrowed. Check for a voicing change. **Clear Before** releases the baseline. **JSON…** saves numerical findings and **HTML…** saves a printable report.

The [standalone CLI](../README.md#downloads) uses the same stereo analysis. From source replace `adamctl` with `python -m adamcontroller.cli`. Use `--same-reference` only after checking the setup. Substitute your own local files.

```sh
adamctl stereo-review --demo --json
adamctl stereo-review --session room.json --same-reference --html > room.html
adamctl stereo-review --pair left.txt right.txt --before old-left.txt old-right.txt --band 500-2000 --same-reference --json > comparison.json
```

## 6. Predict a subwoofer alignment

![Predicted crossover and timing ranked by ripple and cancellation](../assets/subfit-170.png)

Under **Subwoofer**, choose **Main REW…** and **Sub REW…** for separate unfiltered measurements. Both need shared timing, gain and mic position. Include Hz, dB and phase in degrees across 30–160 Hz, with gaps at most 8 Hz and phase steps under 170°. Room sessions remove the common time reference. Confirm the checkbox and choose which output can accept delay.

Select a row to compare with the 80 Hz, normal polarity, zero-delay baseline. The search uses ideal fourth-order Linkwitz–Riley filters from 50 to 120 Hz in 10 Hz steps, both sub polarities and 0–12 ms delay in 0.25 ms steps. Lower scores indicate less combined ripple and cancellation. Inspect both values and any limit warning. **Export JSON…** needs a new filename. Predictions assume fixed gain and cannot establish hardware support.

## 7. Rehearse stereo recall

In **Recall rehearsal**, choose the A Series model first. Use **Example** or load separate **Start preset…** and **Target preset…** [stereo presets](PRESETS.md). Both sides must match the model and have known trims at or below **Ceiling** in both presets. Review changes and warnings before **Run rehearsal**.

| Scenario | Expected result in Verification log |
| --- | --- |
| Complete recall | Both targets match, then both starting states match after restart and restore. |
| Stop after Left | Only Left reaches target. A fresh session reopens the backup and restores both sides. |
| Right changed since preview | The stale preview blocks recall. |
| Right drift before restore | Changed Right settings block restoration. |

Each run uses disposable virtual speakers and a temporary recovery journal. **Export JSON…** records expected and observed settings. Live stereo recall stays disabled.

## Evidence to retain

Record the build, inputs, band, expected values, observed errors and any blocked steps. Check noiseless mic residuals within 0.1 dB and the 1.50 dB reference gap within 0.01 dB. At 500–2000 Hz, **Room example** and CLI `--demo` should both show +2.04 dB to two decimal places and suggest reducing Left by 2 dB. The subwoofer **Example** should rank 80 Hz, inverted sub and 3.50 ms delay on Sub first. Retain both failures and retests.

Follow the [qualification criteria](QUALITY.md) and [test procedures](TESTING.md). Keep source tests, packaged checks and visible interaction separate. Physical readback, microphone capture, playback and acoustic validation remain **NOT RUN** for this offline exercise.
