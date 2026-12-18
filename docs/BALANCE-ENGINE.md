# How stereo balance works

Use the same source level, microphone, orientation and gain throughout. Keep each sweep at the stated seat. For a low-cost USB or built-in microphone, turn off automatic gain, noise reduction and processing if possible. Take at least two independent measurements of each speaker at each seat before drawing conclusions. Reusing the same recording twice provides no new evidence.

This is an offline comparison of relative levels in dB. It cannot establish playback SPL or verify a physical correction. A positive gap means Left is louder.

## Inputs and repeatability

Use separate Left and Right response files, such as REW text exports, with their relative levels intact. The [room session](MATCH.md#use-your-files) importer uses the saved selection's voicing at every available position. It pairs each side's takes in capture order within that seat. It ignores combined Both readings and other voicings. An incomplete position, warning on a selected take or opposite Left and Right impulse polarities requires a new check. No selected position is silently dropped.

The engine accepts up to 60 stereo pairs across up to 12 distinct seats in each measurement set. Match voicing, sample rate, sweep level, mic correction status and simulation status where recorded. Trace labels, paths and audio are excluded from balance results. A microphone correction changes copies of the responses over their shared coverage. It cannot fix clipping or gain changes. Identical additive corrections applied to both sides on the same frequency grid cancel in Left minus Right.

| Check | When the planner withholds a correction |
| --- | --- |
| Signal | Minimum signal-to-noise ratio below 20 dB, peak at or above 99.9% of full scale, or absolute clock drift above 500 ppm. |
| Repeats | At one position, the median level of either side or the stereo gap in any band varies by more than 0.2 dB, or the RMS of the frequency-by-frequency range on either side exceeds 1 dB in any band. |
| Room history | The [room repeat check](../adamcontroller/roominsights.py) also screens each side for polarity changes, arrival span above 0.2 ms, broadband level span above 0.2 dB or RMS response range above 1 dB. |
| Frequency coverage | Either trace fails to cover 40–12,000 Hz, or a sample gap in that range exceeds one sixth of an octave. |
| Mismatch | A take has an absolute median gap above 6 dB or a 90th-to-10th percentile range above 6 dB within a band. |

**High** confidence requires consistent repeats at every seat, microphone correction and recorded signal, peak and clock checks on imported measurements. **Moderate** covers simulated results, single takes, missing quality data or no recorded correction. **Low** means the planner withheld a trim. Malformed, incompatible or flagged input files can be rejected before scoring. These labels describe the available evidence. They are not probabilities or equipment certifications.

## How the cut is chosen

The planner interpolates each side at 193 logarithmically spaced frequencies in each band. Bass spans 40–250 Hz, Midrange 250–2,000 Hz and Treble 2,000–12,000 Hz. It takes the median Left minus Right in each band, then the median across repeats at the same position. This gives every seat the same influence regardless of its repeat count. The overall value at a seat is the median of its three band gaps. The worst gap is the largest absolute value across **all seat and band combinations**. Band gaps are rounded to four decimal places for the decision and report.

The planner tests no change and each 0.5 dB cut through 6 dB on either side. It excludes cuts that would worsen any seat-band gap by more than 0.25 dB. It chooses the smallest worst gap, preferring the smaller cut on ties. It withholds advice if different seats or bands point to opposite sides by more than 0.25 dB each, or if the worst gap exceeds 0.25 dB and no eligible cut improves it. Never apply three independent band corrections from this analysis. Each candidate is one broadband trim.

| Generated example | Before | Predicted with −1 dB Left | Independent example follow-up |
| --- | ---: | ---: | ---: |
| Seat | +1.50 | +0.50 | +0.40 |
| 20 cm left | +1.00 | 0.00 | +0.10 |
| 20 cm right | +0.50 | −0.50 | −0.35 |
| Worst absolute gap | 1.50 | 0.50 | 0.40 |

In this example each position has the same gap in all three bands. The follow-up uses separate synthetic traces. It never supplies the predicted values or determines the cut. A follow-up must cover the same positions under comparable settings. The quality numbers describe the baseline. The confidence label and warnings consider both sets when present.

See [the synthetic cases](../tests/test_balance.py) for reference levels, competing seats, room history, clipping, clock drift, response coloration and file handling.
