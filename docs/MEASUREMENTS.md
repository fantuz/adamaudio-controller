# Measuring an A7V pair

**Demo can stay off.** Open **Tools → Calibration → Analysis & calibration**. Use **Find devices** and select the input before starting the meter. The meter and file tools work offline and with a read-only speaker connection. See [A7V calibration with Demo off](CALIBRATION.md#calibrate-an-a7v-with-demo-off) for the other tools.

For a file-only workflow, open the [calibration workbench](CALIBRATION.md). Import a saved room session to review channel balance and early arrivals, or compare two REW exports. The workbench never opens an audio input or output.

Enable [Demo](../README.md#optional-demo) for simulated input. No audio device opens until you choose a real input and start it. These tools send no monitor commands. A7V LAN readings describe settings. The microphone measures sound at its own location.

For a phone or a walk around the room, use the separate [room survey](SURVEY.md). The [phone guide](MOBILE.md) covers recording, pairing and file transfer. A moving average cannot provide stereo arrival times.

## Try it in silence

1. In **Live meter**, click **Start demo**. A generated pink-noise signal drives the graphs without reaching an audio output. Choose Z and leave the step target at −0.5 dB.
2. Wait a second, click **Save A**, tick **−0.5 dB**, wait another second and click **Save B**. The difference should be −0.50 dB. Click **Stop**.
3. In **Room measurements**, leave **Seat** selected. Click **Simulate** separately for **Left**, **Right** and **Both**. Compare the traces and select **Impulse** or **Waterfall**. Move to another position in the menu and simulate again for the same side. Look for a dashed position average in **Response**.
4. Repeat Left and Right at the seat. Select **Previous take** in Overlay, then use the **Latest** menu to inspect earlier repeats. Open **Analysis…** for the repeatability and stereo tables. The simulation is deterministic, so repeatability here only demonstrates the calculation. Voicing tags do not change the simulated room.
5. Select **Session → Save full session…**. Reopen the file with **Open session or room JSON…** and inspect a previous take in **Waterfall**. **Return to session** restores your current workspace without starting audio.
6. Select **Left → Latest** and choose **Review EQ…**. A fresh project previews at most one cut between 40 and 500 Hz with a 3 dB limit. The **Demo** label stays with the result. Try **Mic file** in the EQ tab to practice correcting a copy without changing your room session.

![Two consistent simulated sweeps with the Demo confidence label and Review EQ button](../assets/room-130.png)

## Repeated step checks

Open **Live meter → Repeats (0)…** to try this offline. Choose a profile and click **Simulate**. **Reference** shows ten ideal steps. **USB mic · noise** adds a little variation. **Built-in · compressed** reduces a requested −0.50 dB step to −0.18 dB. **Gain drift** and **Unstable** show why a plausible median alone can be misleading. These synthetic examples make no claims about any particular microphone.

To capture cycles in silence with the meter itself, choose **Start demo**, Z weighting and a −0.5 dB target. Keep the demo level toggle off at first.

1. Wait at least one second, then choose **Record A**.
2. Tick **−0.5 dB**, let the new level settle for at least one second, then choose **Record B**.
3. Untick **−0.5 dB**, wait another full second and choose **Return A**.
4. Repeat the whole sequence at least three times. Select **Repeats…** to inspect the results. For a +0.5 dB target, start with the toggle on and reverse the sequence.

The capture button requires a fresh second of usable signal. Each complete A–B–A cycle is separate from the single **Save A** and **Save B** readings. **Stop** drops a partial cycle and retains the completed ones for review. Save them before restarting the meter, changing target or weighting, resetting, or closing the calibration window.

The estimated step is **B minus the mean of the two A readings**. The cycle's drift is the returning A minus the starting A. The summary shows the median step, its signed error from the target, the range of all steps and the range of all starting and returning A readings.

| Result | Interpretation |
| --- | --- |
| Consistent | At least three complete cycles, no reported clipping, both ranges at most 0.20 dB and median within 0.10 dB of the target. |
| Off target | Repeatability passed, but the median missed the target. Check step direction, level controls and processing. |
| Inconclusive | Too few cycles, clipping, excessive baseline drift or inconsistent steps. Check source stability, microphone position and gain before repeating. |

**Repeatability confidence** is Low for an inconclusive result. Otherwise it is High for at least five cycles with both ranges at most 0.10 dB, and Moderate for other qualifying results. A consistently compressed step can earn High confidence and still be Off target. This is a screening rule. It does not establish microphone accuracy or absolute SPL.

![Ten simulated USB microphone cycles with median, drift and repeatability confidence](../assets/step-140.png)

These are screening limits for a relative change. They cannot establish absolute SPL, identify microphone processing or verify the monitor's physical gain. The check sends no speaker commands and plays no audio.

**Save CSV…** saves the displayed series only. **Open CSV…** accepts up to 100 complete cycles in a UTF-8 file up to 32 KiB. Use the header below with comma separators and decimal points. Keep the same source (`simulation`, `meter` or `file`) and target (−0.5 or +0.5) throughout. Each level must be finite and between −240 and +180 dB. Use 1 for a clipped cycle and 0 otherwise. The CSV contains level readings without audio samples.

```csv
source,target_db,a_db,b_db,return_db,clipped
simulation,-0.5,-24,-24.5,-24,0
simulation,-0.5,-24,-24.5,-24,0
simulation,-0.5,-24,-24.5,-24,0
```

## Start with the microphone alone

**Live audio validation is pending.** Use a USB or built-in mic for a first relative comparison. Keep it still at ear height, use the same mic orientation and input gain, and switch off automatic gain control, noise suppression, echo cancellation and other voice processing where possible. Some computers apply these effects permanently. Repeat measurements before trusting a small change.

1. Click **Find devices**, choose the microphone and select **In 1** or **In 2**. The second channel requires stereo capture. Live input runs at 48 kHz. If the system asks for access, allow microphone use and click **Start mic** again. A playback device is optional for metering.
2. Watch the peak and headroom indicators before collecting readings. A persistent zero, clipped peaks or a noise floor that moves with signal level can indicate bad routing, excessive gain or processing.
3. Click **Save Noise** in quiet conditions. With the same steady signal playing from an independent source, save **A**, make a known level change, let it settle for at least one second, then save **B**. Each button captures the most recent second. Compare B − A to the target. A changing music passage is unsuitable for checking a 0.5 dB step.
4. **Stop** ends input and clears live readings. The microphone is never monitored through the output. Switching between Live meter and Room measurements keeps the mic active. Opening any analysis tab beyond those two, closing the dialog or losing an audio route stops it.

### What the numbers mean

- **dBFS** refers to the digital input. The 100 ms RMS and accumulated energy average (Leq) use the chosen A, C or Z weighting. Peak and headroom use raw digital samples. **Reset** restarts accumulation and clears the clip indicator. The spectrum uses a 400 ms Hann window.
- **Mic file** accepts UTF-8 text with at least two rows of ascending Hz and dB. With a real input selected, **Room measurements → Session → Microphone file** opens the same options. Pick the measured response option to subtract a microphone response, or the correction option to add compensation values. Use a file for your exact mic and orientation. A third phase column and sensitivity headers do not establish phase or SPL calibration. Save your session first, since changing calibration starts a fresh set of measurements.
- For an **SPL estimate**, choose Z, hold a steady unclipped reference for a second and enter the actual known level from a calibrator or a matching Z-weighted meter at the mic. Click **Set SPL**. Changing devices or input channels clears calibration. After changing analog gain or processing, clear and repeat the reference. The app cannot detect all such changes. This is not a certified sound level meter.
- The room graphs use relative response and raw capture levels. Mic correction affects response magnitude. A known SPL offset is used only on the live meter. An uncharacterized mic can colour the bass and treble substantially.

### Check a microphone file

Use a manufacturer file matching the microphone serial number and angle. The importer accepts up to 1 MiB of ASCII or UTF-8 text, with whitespace, CSV, tab or semicolon separators. Quoted CSV fields and decimal commas in tab- or semicolon-separated files are supported. Enter positive, strictly increasing frequencies and relative levels within ±60 dB. The file must overlap 20 Hz–20 kHz. The app ignores sensitivity headers and checks an optional third column for finite phase values.

For example, a microphone reading 2 dB high at 100 Hz needs −2 dB of compensation. Choose **Mic response** if the file lists +2 and **Correction** if it already lists −2. Verify the point count, range and signed compensation in the meter. Corrections exceeding 12 dB in either direction require confirmation. Live measurement holds the first and last values outside the file range, so prefer a file covering the entire band. For an existing sweep use [offline mic correction](EQ.md#correct-a-copy-after-measuring) to keep only the covered frequencies.

## Run a live sweep when ready

**A sweep is audible.** Use a physical stereo output wired to the monitors via XLR or RCA. Check the left and right routing and remove headphones. Turn down the interface, disable direct microphone monitoring and software loopback, and check for processing on virtual audio outputs. Ext bypasses the A7V rear level control. Never rely on a digital level alone to predict loudness.

1. Choose the stereo output, start the mic and verify at least a second of clean input. Keep the left speaker available for **every** measurement. If the source or routing is uncertain, cancel.
2. Select a position and voicing tag. Tags record what you selected. Check the actual voicing separately. Start with **Left**, click **Measure Left…** and verify the named output before choosing **Play sweep**. **Cancel** is the default. Every sweep needs a fresh confirmation.
3. Stay still. A 4.4 s stereo signal has a fixed −36 dBFS peak per output. Two timing chirps on Left bracket a faded logarithmic sweep on the selected channel or channels. **Stop** or **Esc** interrupts the test and stops the mic. Near clipping, a stalled mic, device changes or an output failure also stop the session. A successful take leaves the mic active.
4. Without moving the microphone or changing gain, repeat for **Right**, then **Both**. Both measures the combined acoustic result. The controller cannot infer it from the sum of two level readings. Repeat at the four positions 20 cm from the seat as needed. Repeating a position, tag and side keeps the earlier take in the session and makes the newest result active.
5. Check warnings before interpreting a difference. A quiet room, stable gain and clear reference chirps matter more than a smooth plot. An unreliable take may need to be repeated. Never turn up an unknown output to chase a missing reference.

### Read the graphs

**Response** covers 20 Hz to 20 kHz relative to the digital stimulus. The mic, interface, routing, room and speakers all contribute. Compare sides at one position, overlay another voicing or use the power average of two or more unflagged positions per side and tag. A deep dip that moves with the microphone is a reason to investigate placement before applying EQ.

**Dropout in sweep** means the controller detected a flat, near-silent stretch of at least 10 ms inside the sweep. It checks the original samples before correcting clock drift, including gaps that cross buffer boundaries. Check microphone processing and buffer settings, then repeat the take. Shorter gaps and interruptions that contain changing samples may escape this check.

**Arrival** is relative to the left acoustic cue. Comparing separate Left and Right takes cancels shared device latency. The second cue estimates clock drift. The strongest arrival can include reflections. The result does not give absolute speaker distance. **Phase** removes the strongest arrival delay. **Impulse** shows its sign and nearby reflections. Polarity is a clue to investigate, especially when channels disagree. Combined measurements have no single channel timing or polarity.

**Decay** shows remaining broadband energy. **Waterfall** shows how the spectrum decays over time. Short windows, room noise and the microphone limit resolution. These plots do not provide a certified reverberation time. Trim and delay suggestions are advisory. No automatic EQ, voicing, gain or delay is applied.

## Check repeatability and channel matching

**Confidence** describes the evidence behind the displayed take. Hover over it for the next check and the measured range across clean repeats. **Single** means only one clear take is available. **Limited** means consistent repeats with no recorded mic correction. **Repeatable** means the repeats agree and a mic correction was applied. This cannot verify that the file or microphone orientation was correct. **Demo** identifies simulations. **Unknown** in EQ means the response has no repeat evidence, as with a plain text import or a position average.

**Check** means the latest sweep failed quality screening or the clear repeats disagree. Save the session, check routing and input gain, then measure again. Start a new session after fixing a setup error so old mismatched repeats stay separate. The app keeps the original takes in the full session. EQ snapshots, room CSV and JSON mark unstable slots for review and exclude them from spatial averages. Only an eligible latest Left or Right take can open **Review EQ…**.

Open **Analysis…** for a report covering every take. Save the standalone HTML to see frequency plots for each position and print it from a browser. The report uses the following screening rules. These are working tolerances for checking setup stability, not manufacturer specifications or statistical confidence intervals.

- **Consistent** requires at least two clear repeats for the same side, position and voicing. Level and arrival ranges must stay within 0.20 dB and 0.20 ms, respectively. The RMS of the per-frequency range from 50 Hz to 10 kHz must be at most 1 dB. Polarity must agree. Both omits individual arrival and polarity. Flagged takes stay in the log but do not enter the calculations. If the newest take is flagged, repeat it.
- **Right minus Left** shows the mean, RMS and largest absolute difference by frequency band, using the latest clear pair at the same position. A positive mean means Right is louder in that band. No automatic level matching is applied.
- **Position variation** gives the RMS of the per-frequency range across the latest unflagged positions for each speaker. Large values suggest moving the microphone slightly and checking placement before applying EQ.
- **Estimates** in the report require consistent repeats. At the seat, the Ext tag permits suggestions for reducing the louder side and adding delay to the earlier side. Check existing delay and available headroom first. A polarity disagreement, level gap over 6 dB or arrival gap over 10 ms calls for a setup check.
- For **Pure** or **UNR**, two or more consistent positions with microphone correction can suggest A7V rear EQ reductions. The broad screening regions are 45–100, 100–250, 2,000–5,000 and 5,000–12,000 Hz for Bass, Desk, Presence and Treble. The band median must be at least 3 dB above the 500–2,000 Hz median at each position, with at most 3 dB variation in the excess.

The rear EQ table ranks combinations of one downward step per qualifying control. It subtracts 2 dB for Bass or Desk, 1 dB for Presence and 1.5 dB for Treble in their respective screening regions. Before and estimated excess are RMS values across the same qualifying bands and positions, each weighted equally. The table shows up to three leading options and includes the best single change. This approximation ignores actual filter shapes and overlap. Verify available steps on the speaker, try one control at a time and remeasure.

## Keep the results

**Save a full session before changing devices, calibration or routing, refreshing the device list or closing the window.** The active set clears when the measurement setup changes. Use **Session → Start a new session…** after moving equipment or changing a gain that the app cannot detect.

| Choice | What it keeps |
| --- | --- |
| **Save full session…** | A checked `.adamroom` file with up to 120 takes in order, selected take, UTC times, voicing tags, simulation and mic correction flags, all graphs, timing, reflections and warnings. |
| **Open session or room JSON…** | Offline review of a saved session or a full legacy room JSON. Opening stops audio and keeps the current measurement workspace separate. It never reopens hardware or reapplies a correction file. Invalid files leave the displayed results intact. |
| **CSV** or **JSON** | The latest take for each position, side and tag, plus spatial averages. CSV contains frequency-domain data. JSON adds impulse, decay, waterfall, timing, reflection and quality information. **EQ & compare** also uses the latest takes, even while viewing an older repeat. |
| **Save printable report…** | An offline HTML file with plots, summary tables and a chronological take log. |

**Keep local recovery copies** is on by default in the desktop app. After each successful take the app replaces a local recovery file for that source type in the app data folder under `room-recovery`. **Recover last simulation** and **Recover last mic session** are separate. Save a permanent file before the next take if you need an earlier session. Uncheck the option to prevent future automatic writes. **Delete recovery copies…** removes the two local copies after confirmation. It leaves your open session and manual exports intact.

Sessions and reports omit raw microphone audio, hardware identifiers, device names and file paths. The app does not upload measurements. A session records whether magnitude correction was applied. To measure again, select and verify the input, output and microphone file yourself.

For additional background see [REW measurement setup](https://www.roomeqwizard.com/betahelp/help/html/gettingstarted.html) and [ADAM’s A Series manual](https://www.adam-audio.com/content/uploads/2022/05/adam-audio-a-series-user-manual-english.pdf#page=8).
