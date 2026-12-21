# Read a room survey

Open **Tools → Room survey… → Review**. Start with a frequency such as **100 Hz**, then choose the measurement set and **Before**, **After** or **Change**. Click a tile or select its table row to see the comparison and the quality of the evidence. Use **Takes** to inspect individual recordings and **Map** to return.

All levels are relative to the digital test signal. The microphone, its gain, the playback chain and the room all affect the numbers. Keep the same microphone, settings, height, orientation, playback level, routing and voicing for a comparison. Only change the placement or treatment you want to investigate. The software cannot confirm those physical conditions.

## Try it without sound

With Demo enabled, open **Capture** and choose **Guided**, **Left**, **Seat**, **Before**. Choose **Simulate take**. Repeat at **20 cm left** and then collect both positions again with **After** selected. Open **Review** and switch between the two stages and **Change**. Select **20 cm left** in a stage to read the difference from the seat. A single take per position produces **Indicative** results. Repeating the same deterministic simulation adds no independent evidence.

For a full set of simulated positions, the [standalone CLI](../README.md#downloads) can write a survey and an offline report. Choose new filenames.

```sh
adamctl survey --example --mode Guided --output guided.json
adamctl survey --session guided.json --output guided.html
adamctl survey --example --mode Roaming --output roaming.json
```

Use **Open…** to review either JSON file. Simulated and recorded takes must stay in separate surveys.

## Compare the listening area

Open the simulated `guided.json` above and choose **Listening area** (**Area** in a narrow window). Select Left and then Right. Each setup has a separate 24-band table. Select any row to inspect Before and After at the seat and each of the four 20 cm offsets. Use **Retakes** for missing or questionable evidence. A single simulated pass per target is **Indicative**.

**Paired** counts positions with both stages. At each frequency the range is the highest relative level minus the lowest across the same five positions. Change is After range minus Before range. For example, a drop from 6 dB to 4 dB gives −2 dB. The readings became more even in that band. This alone tells you nothing about how close either response is to a target curve.

- The summary identifies the largest narrowing and widening visible at 0.1 dB precision. A dash means there is no qualifying result in that direction.
- A possible peak or dip requires a difference of at least 3 dB from **both** adjacent bands in the same direction at three or more of the five positions. End bands and comparisons with a withheld neighbour have no shape flag. These are prompts to investigate, with no acoustic diagnosis or automatic EQ.
- **Repeatable** requires clean preceding checks, voice processing off and two independent, consistent takes per position and stage. Missing checks, unknown voice processing or a single independent take limit confidence to **Indicative**.
- **Withheld** keeps the raw readings available for troubleshooting. A missing position, incompatible stages, reused data across targets, a failed check or a blocking warning prevents an area comparison. A repeat span over 1 dB suppresses the affected band. **Readiness** reporting changed monitor settings suppresses all comparisons on this page.

**Export area…** writes all Guided setups to a new local printable HTML or CSV file. CSV contains one row per position and band, with the same range repeated across the five positions. Empty comparison cells mean withheld. **Export…** in the main survey header continues to produce the original survey report.

The monitor comparison is session-only. Opening a saved survey or clearing Readiness discards those readings. Always verify the physical setup independently. Area exports carry the reason for withheld comparisons and exclude snapshots, network details and audio. No measurement changes are written to the monitors.

## Explore the frequency heatmap

![Simulated 100 Hz response at five positions with optional 10 cm estimates](../assets/listening-area-340.png)

In an empty Demo survey, choose **Listening area → Heatmap example…**. This opens a temporary simulation without adding takes. At **100 Hz** on **Left**, the five-position range falls from **6.80 to 1.87 dB**. Select the **Left** column in that row to see how the position 20 cm left of the seat compares with the seat itself. In **Before**, the difference is +3.88 dB. In **After**, it is +1.05 dB. This example uses its own illustrative levels, separate from the generated WAV and CLI examples.

For an existing Guided survey, select a setup and a frequency in **Listening area**, then choose **Heatmap…**. The badge identifies **SIMULATED** Demo readings or **MEASURED** File or Phone inputs. Use the arrow keys or click a cell to inspect the position diagram. Clicking a tile selects that position in the table. On narrow screens, scroll down to the diagram.

| View | Cell value | Summary for the selected frequency |
| --- | --- | --- |
| **Left** or **Right** | The level at the column position minus the level at the selected reference. Try **vs Seat** and **vs 20 cm forward**. | Highest minus lowest level across the five positions, independent of the reference. |
| **Left − Right** | Left level minus Right level at the same position. A positive value means Left was louder in that band. | Largest absolute difference between the two sides across the five positions. |

**Change** subtracts the Before cell from the After cell. Blue means negative and gold means positive. Colour saturates at ±6 dB. The summary always shows Before → After. The counts of lower and higher bands use the change in the summary metric rounded to 0.1 dB. For stereo, a lower summary means the largest imbalance shrank. A negative cell alone does not imply better balance.

The comparison needs all five positions at both stages. Stereo also requires matching source, sample rate and processing on both sides and uses the lower confidence. A **—** marks missing inputs. **Hold** means the area comparison is withheld. Check **Retakes** or **Readiness** before interpreting the data. If the survey or Readiness changes, reopen the heatmap to review the new results.

**Show interpolated 10 cm estimates** adds a line marked **≈** to each of the four outer tiles. Each estimate averages the displayed quantity at the seat and its 20 cm endpoint in dB before rounding. It illustrates a straight line between observations. Actual room levels can vary sharply in between. These estimates never fill gaps, contribute evidence, enter the summary or change your survey and exports.

## What the tiles mean

| Measurement | How to read it |
| --- | --- |
| **Check** | A stationary recording at the seat. Open **Takes** to see how closely the microphone followed a −6 dB level step and whether the signal was clean. |
| **Guided** | Five stationary positions at ear height. The center is **Seat**. The other four points are 20 cm left, right, forward and back. The top of the map faces the monitors. |
| **Roaming** | The four quadrants represent the named areas you walked. **Listening area** and **Room** are separate full walks. Each needs its own recording. Neither is calculated from the quadrants. |

The **Review** map uses only positions and routes you label. It does not track movement, interpolate empty spaces or estimate absolute SPL, arrival time or room dimensions. No survey changes speaker settings.

- **Before** and **After** show relative levels at the selected band. Blue means below the reference and gold means above. The reference is **Seat** for Guided and the **Listening area** walk for Roaming. The offset is the selected level minus that reference in the same stage. Without a usable reference the levels stay neutral and offsets are unavailable.
- **Change** is After minus Before at the same location. Blue means a decrease and gold means an increase. Either direction can be useful. The table keeps both original levels visible.
- **Before spread** and **After spread** show how much the level varied along a roaming route. Each pass uses the 90th percentile minus the 10th percentile across 18 one-second windows. Gold indicates greater variation. With multiple passes the map shows the widest spread. Walk comparable paths at a consistent pace because the result weights time spent in each area.
- **Span** is the largest minus the smallest band level across distinct takes of a position in one stage. It measures repeat agreement. A pass can be repeatable even when levels vary widely along the route.
- A **dash** marks missing data or a comparison that cannot be made. **Hold** marks unreliable evidence. Inspect **Takes** for warnings. The table can still show diagnostic levels.

### Worked example at 100 Hz

These numbers illustrate a single left-channel comparison.

| Guided position | Before | After | Change |
| --- | ---: | ---: | ---: |
| Seat | −4.0 dB | −3.5 dB | +0.5 dB |
| 20 cm left | −1.0 dB | −2.5 dB | −1.5 dB |

At **20 cm left**, the offset from **Seat** shrank from +3.0 dB to +1.0 dB. The two positions became more alike in this band. Check adjacent bands, the other positions and the right monitor before drawing a room-wide conclusion. A local dip alone cannot justify an EQ boost. Use the [calibration workbench](CALIBRATION.md) for further stationary analysis.

## When to trust a comparison

Each measurement set keeps mode, channel, source (Demo, Phone or File), sample rate and reported voice processing together. A change also needs the same position. The analysis uses 24 nominal third-octave bands from 50 Hz to 10 kHz. For each band it averages distinct takes in linear power before converting to dB.

| Evidence | Meaning |
| --- | --- |
| **Indicative** | A single clean take, a missing prior Check or unknown voice processing limits confidence. A matched change can still be shown. Imported WAV recordings have unknown processing. |
| **Repeatable** | At least two distinct clean takes in every stage shown agree within 1 dB in this band. For Guided or Roaming, each take also needs a preceding successful **Check** for that side, stage, source, sample rate and processing setting. Processing must be off. |
| **Withheld** | A blocking warning, failed Check, copied comparison take or repeat span over 1 dB prevents the comparison. The map keeps the affected reading on hold. A disagreement in one band does not disable other bands. |

The reference offset inherits the lower confidence of the two locations. Shared takes across the selected point and the reference cannot establish an offset. Repeated sets of identical levels, spreads and signal diagnostics count once. A distinct set of numbers cannot prove physical independence. Run each recording again.

**Signal limits.** The review blocks a take for signal-to-noise ratio below 20 dB, peak at or above 99.9% of digital full scale, absolute clock drift above 500 ppm, absolute step error above 0.5 dB, active voice processing or another signal warning. Missing markers and severely damaged recordings can fail analysis before a take exists. In **Takes**, peak is in dBFS and drift is in parts per million. Drift describes the recording clock. Wi-Fi transit time cannot establish acoustic delay.

If a take fails, check input processing, noise, routing and gain. Use **Capture → Undo last** to remove the newest take or save the evidence and start **New**. A later successful Check qualifies subsequent observations only. A failed take left in the set still affects its position. **Next missing** tracks coverage and cannot certify repeatability.

## Keep the results

**Save as…** writes a checksummed JSON survey with ordered take data, up to 120 takes and 1 MiB. **Open…** verifies it before replacing the current survey. The checksum helps detect accidental changes. **Export…** creates an offline HTML report or CSV table with per-band comparisons and confidence. CSV offsets are relative to `reference_zone`. Empty comparison values are unavailable or withheld. Use a new filename for each save.

Survey files exclude audio, source paths and network identifiers. They still describe your measurements. Review them before sharing.
