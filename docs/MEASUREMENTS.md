# Measuring an A7V pair

Open **Tools → Analysis & calibration**. The controller starts with a simulation independent of the main window’s speaker connection. No audio device opens until you choose a real input and start it. These tools send no monitor commands. A7V LAN readings describe settings. The microphone measures sound at its own location.

## Try it in silence

1. In **Live meter**, click **Start demo**. A generated pink-noise signal drives the graphs without reaching an audio output. Choose Z and leave the step target at −0.5 dB.
2. Wait a second, click **Save A**, tick **−0.5 dB**, wait another second and click **Save B**. The difference should be −0.50 dB. Click **Stop**.
3. In **Room measurements**, leave **Seat** selected. Click **Simulate** separately for **Left**, **Right** and **Both**. Compare the traces and select **Impulse** or **Waterfall**. Move to another position in the menu and simulate again for the same side. Look for a dashed position average in **Response**.
4. Try the CSV and JSON exports. Simulated reports are marked as such. Voicing tags do not change the simulated room.

## Start with the microphone alone

**Live audio validation is pending.** Use a USB or built-in mic for a first relative comparison. Keep it still at ear height, use the same mic orientation and input gain, and switch off automatic gain control, noise suppression, echo cancellation and other voice processing where possible. Some computers apply these effects permanently. Repeat measurements before trusting a small change.

1. Click **Find devices**, choose the microphone and select **In 1** or **In 2**. The second channel requires stereo capture. Live input runs at 48 kHz. If the system asks for access, allow microphone use and click **Start mic** again. A playback device is optional for metering.
2. Watch the peak and headroom indicators before collecting readings. A persistent zero, clipped peaks or a noise floor that moves with signal level can indicate bad routing, excessive gain or processing.
3. Click **Save Noise** in quiet conditions. With the same steady signal playing from an independent source, save **A**, make a known level change, let it settle for at least one second, then save **B**. Each button captures the most recent second. Compare B − A to the target. A changing music passage is unsuitable for checking a 0.5 dB step.
4. **Stop** ends input and clears live readings. The microphone is never monitored through the output. Switching between Live meter and Room measurements keeps the mic active. Opening Listening position or Stereo WAV, closing the dialog or losing an audio route stops it.

### What the numbers mean

- **dBFS** refers to the digital input. The 100 ms RMS and accumulated energy average (Leq) use the chosen A, C or Z weighting. Peak and headroom use raw digital samples. **Reset** restarts accumulation and clears the clip indicator. The spectrum uses a 400 ms Hann window.
- **Mic file** accepts UTF-8 text with at least two rows of ascending Hz and dB. Pick the measured response option to subtract a microphone response, or the correction option to add compensation values. Use a file for your exact mic and orientation. A third phase column and sensitivity headers do not establish phase or SPL calibration.
- For an **SPL estimate**, choose Z, hold a steady unclipped reference for a second and enter the actual known level from a calibrator or a matching Z-weighted meter at the mic. Click **Set SPL**. Changing devices or input channels clears calibration. After changing analog gain or processing, clear and repeat the reference. The app cannot detect all such changes. This is not a certified sound level meter.
- The room graphs use relative response and raw capture levels. Mic correction affects response magnitude. A known SPL offset is used only on the live meter. An uncharacterized mic can colour the bass and treble substantially.

## Run a live sweep when ready

**A sweep is audible.** Use a physical stereo output wired to the monitors via XLR or RCA. Check the left and right routing and remove headphones. Turn down the interface, disable direct microphone monitoring and software loopback, and check for processing on virtual audio outputs. Ext bypasses the A7V rear level control. Never rely on a digital level alone to predict loudness.

1. Choose the stereo output, start the mic and verify at least a second of clean input. Keep the left speaker available for **every** measurement. If the source or routing is uncertain, cancel.
2. Select a position and voicing tag. Tags record what you selected. Check the actual voicing separately. Start with **Left**, click **Measure Left…** and verify the named output before choosing **Play sweep**. **Cancel** is the default. Every sweep needs a fresh confirmation.
3. Stay still. A 4.4 s stereo signal has a fixed −36 dBFS peak per output. Two timing chirps on Left bracket a faded logarithmic sweep on the selected channel or channels. **Stop** or **Esc** interrupts the test and stops the mic. Near clipping, a stalled mic, device changes or an output failure also stop the session. A successful take leaves the mic active.
4. Without moving the microphone or changing gain, repeat for **Right**, then **Both**. Both measures the combined acoustic result. The controller cannot infer it from the sum of two level readings. Repeat at the four positions 20 cm from the seat as needed. Repeating a position, tag and side replaces that take.
5. Check warnings before interpreting a difference. A quiet room, stable gain and clear reference chirps matter more than a smooth plot. An unreliable take may need to be repeated. Never turn up an unknown output to chase a missing reference.

### Read the graphs

**Response** covers 20 Hz to 20 kHz relative to the digital stimulus. The mic, interface, routing, room and speakers all contribute. Compare sides at one position, overlay another voicing or use the power average of two or more unflagged positions per side and tag. A deep dip that moves with the microphone is a reason to investigate placement before applying EQ.

**Dropout in sweep** means the controller detected a flat, near-silent stretch of at least 10 ms inside the sweep. It checks the original samples before correcting clock drift, including gaps that cross buffer boundaries. Check microphone processing and buffer settings, then repeat the take. Shorter gaps and interruptions that contain changing samples may escape this check.

**Arrival** is relative to the left acoustic cue. Comparing separate Left and Right takes cancels shared device latency. The second cue estimates clock drift. The strongest arrival can include reflections. The result does not give absolute speaker distance. **Phase** removes the strongest arrival delay. **Impulse** shows its sign and nearby reflections. Polarity is a clue to investigate, especially when channels disagree. Combined measurements have no single channel timing or polarity.

**Decay** shows remaining broadband energy. **Waterfall** shows how the spectrum decays over time. Short windows, room noise and the microphone limit resolution. These plots do not provide a certified reverberation time. Trim and delay suggestions are advisory. No automatic EQ, voicing, gain or delay is applied.

## Keep the results

**Export before changing devices, calibration or routing, refreshing the device list or closing the window.** Session data stays in memory and can be cleared by those actions. CSV contains frequency-domain data and spatial averages. JSON adds derived impulse, decay, waterfall, timing, reflection and quality information. Reports omit raw microphone recordings, device identifiers and paths. The app does not upload measurements.

For additional background see [REW measurement setup](https://www.roomeqwizard.com/betahelp/help/html/gettingstarted.html) and [ADAM’s A Series manual](https://www.adam-audio.com/content/uploads/2022/05/adam-audio-a-series-user-manual-english.pdf#page=8).
