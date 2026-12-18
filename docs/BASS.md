# Bass management

Open **Tools → Bass management…** to compare a stereo pair with one or two virtual subwoofers. You can also explore a pair of A7Vs on their own. The planner runs silently. It never scans the LAN, reads a microphone, plays a signal or sends settings to a speaker. For read-only inspection of advertised subwoofer settings, see [Explorer](SUBWOOFERS.md).

## Try a seating change with two A7Vs

1. Enable [Demo](../README.md#optional-demo) to show **Example…**. Choose a stereo layout or start in **2.0**. If the planner offers a previous draft, choose **Recover** to inspect it before editing.
2. Under **Layout**, enter the room dimensions and speaker distances in metres. X runs right from the left wall. Y runs from the front wall behind the monitors towards the rear. Heights start at the floor. The white dot marks the seat.
3. Under **Room map**, enter **80 Hz**. Note the predicted level at the seat and the four nearby positions. Change **Seat Y** by 0.20 m under Layout. Check how the five readings change. Moving only the chair changes the sampling positions. The same room and speakers still produce the same map at that ear height.
4. Use **Undo** to restore the chair. Move **Front gap** by 0.20 m. This time the model moves both monitors and recalculates the map. Look at several frequencies before keeping a change.
5. In **Optimisation**, select **Balanced listening area**, enable **Try new positions** and press **Find layouts**. Select a candidate and switch between the five points to see who benefits. **Use in layout** changes only the draft. **Cancel** stops a running search without changing the layout.

## Add a subwoofer

| Layout | Signal routing in the model |
| --- | --- |
| **2.0 Stereo** | The main pair runs full range. Both crossover filters are bypassed. |
| **2.1 One sub** | The main high-pass feeds both monitors. The low-pass feeds Sub A. |
| **2.2 Two subs** | Both subs receive the same low-pass signal. Select **Sub A** or **Sub B** to change its position, level, delay and polarity. |

In 2.2, **Shared sub output** copies A’s gain, delay and polarity to B. Editing either sub then changes those controls for both. Positions and labels stay independent. **Undo** can restore the previous settings.

**Generic**, **Sub8 PRO** and **Sub10 PRO** are labels for ideal sources. They share the same model. Each sub has unity gain at 0 dB. The planner allows −15 to +6 dB and 0 to 25 ms of additional delay. These are simulation limits. Actual routing, crossover shapes, available controls and driver behaviour require separate verification.

## Compare crossovers

**Crossover** plots the main pair, each sub and the coherent sum at the reference seat. Set **Main high-pass** and **Sub low-pass** separately between 35 and 180 Hz. **Off** bypasses that branch’s filter while leaving the signal active.

| Filter | Nominal slope | What to try |
| --- | --- | --- |
| Linkwitz–Riley LR4 | 24 dB/octave | Start with 80 Hz on both branches. Equal, time-aligned sources sum flat with normal polarity. |
| Linkwitz–Riley LR2 | 12 dB/octave | For the same ideal sources, select **Invert** on the sub to align the branches. |
| Butterworth BW1, BW2, BW4 | 6, 12, 24 dB/octave | Compare the overlap and the sum around the crossover. The order affects phase as well as level. |

**Relative headroom** shows how far the highest predicted level rises above the 0 dB reference, with a minimum of 0 dB. The planner cannot determine amplifier headroom, clipping limits or absolute SPL.

## Read phase and timing

On **Phase & timing**, **Near** selects the closest plotted frequency. The readout shows the actual sample. **Path** and **Flight** describe the direct paths, in left/right order for the main pair. **Equivalent** converts added delay to distance at 343 m/s. A delay of 1 ms corresponds to 34.3 cm.

- **Phase** wraps at ±180°. The gap at a wrap avoids drawing a false vertical line. Inverting a sub reverses polarity at every frequency. A delay of 6.25 ms shifts it by half a cycle at 80 Hz and a full cycle at 160 Hz.
- **Group delay** uses the local slope of unwrapped phase. Filters, paths and reflections all contribute. Values at a null or next to an ambiguous phase step are omitted.
- **Cancellation** compares the magnitude of the sum with the sum of the branch magnitudes. A larger positive value means more loss. The main pair counts as a single branch. In 2.0, dips within the pair appear in **Summation** and the cancellation curve stays at zero.

### Preview separate REW measurements

For a 2.1 or 2.2 preview, supply one unfiltered main-pair response and a separate unfiltered response for each sub. Confirm a shared microphone position, gain and timing reference. Each trace needs frequency in Hz, level in dB and phase in degrees across 30–160 Hz. Use gaps of at most 8 Hz with phase steps below 170°. Use the same microphone correction for every trace.

The preview uses the median main magnitude as a common level reference. The measurements already contain the path delays. The planner adds the chosen filters and subwoofer settings without applying room geometry a second time. These traces apply only to the measured point on this tab. The map and optimisation keep using simulated sources. The [single-sub alignment tool](CALIBRATION.md#6-predict-a-subwoofer-alignment) can search a referenced pair for delay, polarity and crossover.

## Rank the layouts

![Ten simulated alternatives ranked by the Balanced listening area score. The graph compares the selected candidate against the starting layout at the centre seat.](../assets/bass-search-230.png)

In this simulated 2.2 example, the worst deviation across the five points falls from 6.46 to 2.25 dB RMS. The graph shows just the selected seat, where the change is from 5.35 to 1.61 dB RMS. These figures illustrate the model and cannot predict the improvement in your room.

The search evaluates the seat and four points 20 cm left, right, forward and back. All five must lie inside the room and at least 10 cm from each source. Leave room for the full footprint when changing the seat.

**Match** adds one common dB offset to all five predicted curves for the comparison. It centres the average over 121 logarithmically spaced samples from 30 to 160 Hz. The offset never changes the draft’s gain. **Mean** and **Worst** summarise the five root-mean-square (RMS) deviations from 0 dB. **Spread** is the RMS of the difference between the highest and lowest seat levels at each frequency.

| Priority | What matters most |
| --- | --- |
| Reference seat | Deviation and cancellation at the centre point |
| Balanced listening area | Mean and worst deviation, with a smaller penalty for spread |
| Maximum consistency | Spread, with a smaller penalty for the worst deviation |

Lower scores are better **within the same priority**. Check the worst seat and the highest nearby score. A result that changes sharply when the chair moves 10 cm or a sub delay changes by 0.25 ms may be hard to reproduce. Compare the best 2.1 and 2.2 drafts before deciding whether a second sub would help.

<details>
<summary>Search limits and score calculation</summary>

The search includes the current settings and shows up to ten candidates. In 2.0, **Try new positions** explores seat offsets and changes of up to 20 cm to the front and side gaps. With subs, the option explores alternative sub placements. Clear it to keep all positions fixed.

The search retains the selected filter types and tries the current crossover settings plus 60, 70, 80, 90, 100 and 120 Hz on active filters. It adjusts one independent sub output at a time, testing both polarities, gains from −12 to +6 dB in 3 dB steps and delays from 0 to 12 ms in 1 ms steps. A refinement pass searches within ±2 dB in 1 dB steps and ±1 ms in 0.25 ms steps. Results cover a finite set of options. Other combinations may score better.

For Reference seat the base error is the centre RMS. For Balanced listening area, combine the average of Mean and Worst with one quarter of Spread. For Maximum consistency, combine Spread with half of Worst. The final score combines the base error with half of the RMS cancellation loss over the selected points. Each combination uses the square root of the sum of squares.

</details>

## Read the room map

![Predicted levels at 145 Hz for a virtual pair and two subs. The Guided column is empty without a survey.](../assets/bass-map-230.png)

The map samples a 48 × 48 grid at ear height from 20 to 300 Hz, one frequency at a time. Blue indicates levels below the direct pair reference, gold above it. The colour scale stops at ±12 dB. Cells within 10 cm of a source are blank. The table calculates each listening point directly, so it can differ slightly from the nearest cell.

The optional [Guided survey](SURVEY-MAP.md) column shows offsets from the survey’s own seat at a nearby band. Compare the pattern across positions. Keep the survey’s relative levels separate from the simulated dB values. The planner never infers phase from phone readings or fills in unmeasured points.

The model sums coherent point sources, distance attenuation and one reflected path per wall, floor and ceiling. **Reflection** scales each reflected pressure from 0 to 0.9. Each point uses its own direct, time-aligned main pair as 0 dB. The first axial mode estimates are separate from this calculation. A 5 m room length gives 34.3 Hz. The map omits repeated reflections, furnishings, directivity and measured room decay.

## Compare and keep a draft

Use **Compare & export** to keep named alternatives. **Save as…** writes a workspace with the current layout and comparisons to a new JSON file. **Open…** also accepts an existing [Room planner](PLACEMENT.md) layout. Imported measurement files stay separate. Opening a workspace or choosing an example clears the active imports.

An asterisk marks unsaved changes. The planner keeps a local recovery draft after edits. On reopening, choose **Recover** to resume or **Start fresh** to replace the previous draft on your next edit. Opening or saving a workspace clears the previous recovery. Use **Save as…** before switching workspaces to keep a permanent copy.

Keep up to eight named alternatives alongside the current layout. Undo and redo cover up to 64 actions in the current session. The recovery file and saved workspace hold layouts, settings and names. Reopen the original measurements separately to review them.

## Run a comparison from the command line

```text
adamctl bass --example 2.2 --optimise --move --output room.json
adamctl bass --session room.json --output room.html
adamctl bass --session room.json --output responses.csv
adamctl bass --session room.json --priority "Reference seat" --json
```

The first command keeps **Starting layout** and puts the best candidate in **Current**. Omit `--move` to keep positions fixed during optimisation. Other examples are `2.0`, `2.1`, `shared` and `desk`. Select **Reference seat**, **Balanced listening area** (default) or **Maximum consistency** when comparing.

Choose fresh output names. A JSON file made with `--output` is a workspace you can reopen in the desktop app. The separate `--json` switch prints a calculated report. CSV contains 361 frequency samples per layout. HTML includes charts you can view offline. Reports use the model alone and exclude imported traces and survey readings.
