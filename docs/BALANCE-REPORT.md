# Compare stereo balance across positions

Open **Studio → Studio projects… → Calibration → Calibrate pair**. Start with the generated three-seat example. Each marker shows **Left minus Right in dB**. A positive reading means Left is louder. The centre line is zero. The same scale applies to every seat, even when you filter the view.

- Hover over a band or **Tab** to the chart and use the arrow keys. The highlighted cell gives its frequency range and signed levels. Select one seat to expand its three bands.
- A gold circle marks the starting gap. A green diamond shows the prediction for the shared trim. A purple square represents a separate follow-up. A dash means that value is unavailable.
- In the example the centre seat begins at +1.50 dB. A suggested 1 dB cut to Left predicts +0.50 dB. Adding the generated follow-up shows +0.40 dB alongside that prediction. Both sets of traces are simulated.
- Review the largest absolute gap across **all seats and bands** before deciding on a trim. Filtering changes only the display. If the [analysis](BALANCE-ENGINE.md) withholds a recommendation, review its reason. No prediction is plotted.

## Export a comparison

Choose a **new local file**. Reports include all positions regardless of the filter. They omit paths, device names, project identifiers and raw traces. They cannot apply changes. Levels are relative and do not establish calibrated SPL.

| Format | How to use it |
| --- | --- |
| HTML | Open locally in a browser. Select one position or all seats, and toggle prediction and follow-up markers independently when available. The numerical columns stay visible. Printing includes all seats. Control and layout use HTML and CSS with no scripts or network requests. |
| CSV | Import as UTF-8. Each seat has an Overall row giving the median of its three band gaps, followed by Bass, Midrange and Treble. Empty fields indicate unavailable results. Left and Right trims use signed dB. |
| JSON | Read the structured analysis, including confidence, quality, warnings, worst gaps, per-band frequencies and separate follow-up values. Missing numbers are `null`. The analysis format is `adamaudio-controller/balance`, schema 1. |

An HTML report labels generated input as simulated. For imported traces, record the capture conditions separately. Microphone correction status alone cannot verify microphone accuracy.

To save the same example with its simulated follow-up using the command line, choose a filename that does not exist.

```sh
adamctl balance --example-after --output listening-positions.html
```
