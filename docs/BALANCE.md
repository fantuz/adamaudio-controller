# Multi-position stereo calibration

The question is whether **one level change** improves the balance across your listening area. The analysis compares the two speakers at each position in bass, midrange and treble. A relative measurement does not determine absolute sound pressure or verify the physical level knob.

## Try the three-seat example

1. In **Demo**, open **Tools → Studio • rooms and groups → Studio projects…**. Open an existing Studio project or start with the current Studio copy. Choose **Calibration → Calibrate pair…**. The pair button at the top identifies the exact room, pair and model.
2. On **Review**, use **All positions** to inspect one position in detail. Hover over a marker, or focus the plot and press an arrow. All positions still contribute to the recommendation.
3. Open **Measurements → Example follow-up** and return to Review. This adds a second set of generated readings. A prediction and a subsequent reading are shown separately.
4. Choose **Rehearse cut**. The app trials the change and checks restoration on an independent project copy. Try **Test interruption** to simulate a stop before the cut. Run a complete rehearsal again to enable the scene and apply actions.

![Three positions, three bands and a distinct follow-up shown in the calibration window](../assets/balance-210.png)

Positive values mean Left is louder. Each position has a constant gap across all three bands in this example.

| Listening position | Before | Predicted after a 1 dB Left cut | Simulated follow-up |
| --- | ---: | ---: | ---: |
| Seat | +1.50 dB | +0.50 dB | +0.40 dB |
| 20 cm left | +1.00 dB | 0.00 dB | +0.10 dB |
| 20 cm right | +0.50 dB | −0.50 dB | −0.35 dB |
| Largest absolute gap | 1.50 dB | 0.50 dB | 0.40 dB |

Correcting just the centre seat by 1.5 dB would move the right-hand seat to −1.0 dB. The smaller cut keeps the largest residual to 0.5 dB. Opposing problems at different seats or frequencies can mean a single trim is unsuitable. Review the [decision criteria](BALANCE-ENGINE.md) before acting.

## Use your own files

- Choose **Measurements → Baseline** and **Open session…** for a saved room session, or choose a position and **Add L/R files…**. Select Left first. Use two independent single-curve files with the same gain, microphone orientation, source level and voicing. The first import replaces the example. A session replaces a set and uses the selected voicing.
- Use the same position again for independent repeats. Compare at most twelve positions and sixty stereo captures per set. Keep the microphone still for each sequence. For a built-in or inexpensive USB microphone, watch for automatic gain and noise suppression. Repeatability matters even if a correction file is available.
- A **Measured response** file is subtracted. An **Additive correction** file is added. Load the same correction across both sides and sets. The originals remain intact. Missing noise or clock evidence lowers confidence. The tool cannot establish absolute SPL from a correction file.
- Choose **Follow-up** and import matching positions after the baseline is complete. For individual file pairs the recommendation pauses until all positions are covered. Changing the baseline clears the follow-up. The proposed trim always comes from the baseline.
- Select **HTML**, **CSV** or **JSON** to export all positions to a new file. The [report guide](BALANCE-REPORT.md) explains the markers, interactive HTML and data fields.

## Keep the result

On **Rehearse**, **Record result** adds a measurement summary to the project history, including a blocked decision or follow-up. **Add scenes** also adds Original and Matched scenes without moving a fader. **Apply in project…** asks before adjusting one Demo pair and adding the two scenes. Use one of these options for each review. Changing the pair, inputs or project settings invalidates the previous rehearsal.

Close the calibration window to see **Calibration history**. Choose **Save as…** to keep the project. A v2.0.0 file opens without conversion. Saving a calibration record creates a schema 2 project, so keep the original for older installations. The [project guide](PROJECTS.md#calibrate-a-pair-in-an-existing-project) covers per-pair undo, settings and stopped timelines. History stores summaries. Keep source measurements separately for later reanalysis.

## Command line

```sh
adamctl balance --json
adamctl balance --example-after --output review.html
adamctl balance --model A7V --project-out example.json
adamctl balance --session before.json --after-session after.json --same-reference --json
adamctl balance --pair "Seat 1" L1.txt R1.txt --pair "Seat 2" L2.txt R2.txt --same-reference --output seats.csv
```

Repeat `--pair` or `--after-pair` with the same position for another take. Use `--mic` for a measured microphone response or `--correction` for additive values. Use `--same-reference` only after checking the measurement setup. Exit 0 means analysis succeeded, 1 means a report withheld the trim, and 2 indicates invalid input or an unavailable output. A blocked analysis cannot create scenes. The command opens no physical devices. It rehearses eligible changes in a fresh Demo Studio and creates files exclusively. Use the desktop to add records to an existing project.
