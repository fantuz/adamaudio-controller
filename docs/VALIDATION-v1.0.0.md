# ADAM Controller v1.0.0 validation plan

**Phase 1 run record · 16 December 2026 · Windows 11 x64**

The fixes from this run are included in [v1.0.1](releases/v1.0.1.md). The results below preserve the two original build identifiers. Evidence filenames in the sheets refer to the local run. The source tests and reproduction steps are in the repository.

Baseline [v1.0.0, commit 7aea257](https://github.com/fantuz/adamaudio-controller/tree/v1.0.0). Equipment for later sessions includes two A7Vs, a basic USB or built-in microphone and a stereo audio interface.

**Decision to make** — Can we trust the controller to address the intended speaker, preserve its settings, report failures honestly and distinguish a measured change from an EQ prediction?

The [release run](https://github.com/fantuz/adamaudio-controller/actions/runs/49747393471) and [earlier hardware checks](A7V-HARDWARE.md) are prior evidence. This run covers offline software only. Speaker, microphone, audible and external interoperability tests are deferred.

## Phase 1 results

Compare the [unmodified release results](VALIDATION-v1.0.0-baseline.csv) with the [local retest](VALIDATION-v1.0.0.csv). Both report version 1.0.0. The local candidate is distinguished by its source and test manifest fingerprint `d5900c8385f2`. No release was replaced.

**11 of 11 Phase 1 cases passed on the local build.** The released code passed seven and failed four. The 13 later rows, including the separate Left and Right restoration checks, remain **NOT RUN**. Logs, package checks and the input manifest are in the local workspace under `build/phase1-20261216/`.

| Run | Observed result |
| --- | --- |
| Original source and original suite | 324 tests passed. Lint and offline startup passed. |
| Original source with the expanded suite | 340 tests ran. Nine test methods produced 13 failure records including parameterized subtests. These map to four cases, B3, E2, E4 and E5. |
| Patched working tree and separate build snapshot | 340 of 340 tests passed in each run, with no skips. Lint and offline startup passed. |
| Windows portable packages | Verified the release ZIPs against the manifest and checksums. Recorded separate hashes for the local rebuild. Both desktop builds passed offline startup. Source, bundled and standalone CLIs agreed within each build. The release installer was hashed only. |

| Case | What failed and what the retest checks |
| --- | --- |
| B3 | Swapping a simulated identity after the initial pair read could send a write, recovery command or LED pulse to a replacement. Recheck the destination before dispatch. Only attempted writes are candidates for recovery. A serial check and UDP write cannot be atomic. |
| E2 | An out-of-range custom target replaced the valid selection. Check coverage first and keep the previous selection when rejecting an import. Editing an active range to make it invalid still clears the preview and disables filter export. |
| E4 | Desktop and CLI disagreed on Both targets. Apply the same eligibility check to baselines, custom targets and project input. Keep Both available for comparison. |
| E5 | A dropout spanning two analysis blocks or resampled during clock correction escaped detection. Check for continuous near-silent constant samples for at least 10 ms in the original sweep data before resampling. |

**E5 stress test.** Both builds accepted all 36 clean synthetic sweeps. The release detected 0 of 108 injected gaps under simulated clock drift. The patch detected all 108. The matrix covered 44.1 and 48 kHz, six clock offsets from −350 to +300 ppm, three positions and gaps of 10, 20 and 31.25 ms. See `baseline-numerical.json` and `candidate-numerical.json` in the local evidence folder.

The GUI checks used offscreen Qt with simulated endpoints, temporary data and automated file and confirmation dialogs. D1 and D2 exercised the real widgets with modal event loops replaced for the test. Full widget interaction ran from source. Packaged GUI checks used the built-in offline smoke test. Offline HTML was checked for embedded image data and escaped text. No physical speaker, microphone, REW application or external DSP was used.

## Run order

| Stage | Estimated time | What to run | Stop point |
| --- | --- | --- | --- |
| 1. Desktop and code | 20–30 min | B1–B3, D1–D3, E1–E5 | **Start here.** No speaker, microphone or sound. Repeat on the shipping Windows binaries where applicable. |
| 2. Muted A7V session | 15–20 min | H1–H4, R1 | Later, with both speakers reachable for pair cases. Finish with independent readback. |
| 3. Acoustic session | 20–30 min | M1–M4, R1 | Later, with separate agreement for mic input, audible playback and any gain change. One fixed mic position covers most checks. |
| 4. Extended coverage | As available | X1–X3 | External software, extra hardware and remaining OS checks. Record any untested combinations. |

Use a fresh copy of the [run sheet](VALIDATION-v1.0.0.csv) per build and platform. Log the commit, app and CLI versions, OS and architecture, test ID, actual values, evidence and result. For hardware add speaker aliases, firmware, voicing and routing. For acoustic tests record mic, channel, position, input gain, processing, sweep side, warnings and source level. Keep identifying files private. Use separate evidence folders per run and never overwrite the baseline.

**Results** — PASS requires the stated observation. FAIL means a reproducible mismatch. BLOCKED means the setup or a prerequisite is missing. INCONCLUSIVE means the measurement is unreliable. NOT RUN means no evidence. Never count skipped or inconclusive cases as passing.

## 1. Silent checks

### B1–B3 · Code, packaging and failure paths

In a configured Python 3.12 environment, run these individually from the repository root in PowerShell. Stop on an unexpected exit. Use the [build workflow](../.github/workflows/build.yml) for the other platforms.

```powershell
$python = '.\.venv\Scripts\python.exe'
$env:QT_QPA_PLATFORM = 'offscreen'
git rev-parse HEAD
git status --short
& $python -m ruff check adamcontroller tests packaging build.py
& $python -m unittest discover -s tests -v
& $python run.py --smoke-test
& $python run_cli.py --version
& $python run_cli.py curves examples/response.txt
& $python run_cli.py plan examples/response.txt --json
& $python run_cli.py compare-response examples/response.txt examples/response.txt --json
& $python run_cli.py plan examples/response.txt --eq-text
$LASTEXITCODE
```

The last command deliberately requests simulated EQ without acknowledgement. Expect exit **2** and no filter output. Close that shell before launching interactive GUI checks so the offscreen platform setting stays isolated.

| ID | What to check | Pass criteria |
| --- | --- | --- |
| B1 | Record source state and dependency versions. Run lint, the full suite and smoke test. | Clean lint, no failures or errors, smoke exit 0. Account for any skips or change from the release count. Synthetic tests use fixtures and local loopback. |
| B2 | Verify the chosen [release](https://github.com/fantuz/adamaudio-controller/releases/tag/v1.0.0) archive against SHA256SUMS. Compare source, bundled and standalone CLI output on the same fixture. Start the portable GUI in Demo. | Hash matches. Versions are 1.0.0. The example is simulated. Self-comparison RMS and peak are zero. The negative case above fails as expected. No mic, output or speaker connection starts. |
| B3 | Review individual results in [stereo](../tests/test_stereo.py), [events](../tests/test_events.py), [refresh](../tests/test_refresh.py), [feedback](../tests/test_feedback.py), [history](../tests/test_historyui.py) and [audio I/O](../tests/test_audioio.py). Use fakes for loss during a write, stale identities, bad input, clipping and output errors. | Wrong identities cannot write. A failed read locks control. No repeated gain on lost LED acknowledgement. No gain increase to undo partial attenuation. Stale history is rejected. Stop, close, route loss and errors discard pending playback and incomplete takes. |

### D1–D3 · Interactive Demo

| ID | Procedure | Pass criteria |
| --- | --- | --- |
| D1 | In Demo set a small channel offset. Step the master down and back, drag the fader, try Dim and Mute. Try Pure, UNR and Ext. | Master steps are 0.5 dB and preserve balance. Fader commits on release. The limit holds. Ext enables trim and delay. Pure and UNR enable rear EQ. No repeated action from a single click. |
| D2 | Follow [three-setting restore](TESTING.md#restore-three-led-settings-together) in Demo. Cancel the preview once. Try a damaged copy of a backup, then restore the original via History. | Cancel and damaged files leave the readings alone. History records before and verified states. All eight original values return. No other channel changes. |
| D3 | In **Live meter**, start the demo in Z. Save A, tick −0.5 dB, wait two seconds and save B. Stop. In **Room measurements**, simulate Left, Right and Both at Seat. Repeat Left at Seat and add Left at 20 cm left. Export JSON and CSV. | B − A displays −0.50 dB within 0.01 dB. Four takes remain after replacement, with one Left spatial average. Both has no individual arrival. Reports mark simulation and omit raw microphone audio. |

### E1–E5 · Measurement exchange and EQ

| ID | Procedure | Pass criteria |
| --- | --- | --- |
| E1 | In **EQ & compare**, use **Example**. Compare the default plan with B2. Try Gentle tilt, Bass lift and a two-column target covering 40–500 Hz. | The frozen example gives three cuts and RMS deviation about 3.61 → 1.70 dB, within 0.01 dB at displayed precision. GUI and CLI agree on frequency, gain and Q. No new gain or monitor setting is applied. |
| E2 | Lower the cut limit and filter count. Reverse the frequency range. Try descending or duplicate Hz, non-finite values, a short target, a flagged take, a Both baseline and mixed simulated/real comparison metadata. | Valid fits respect count and combined attenuation limits. No boosts. Invalid settings clear the active prediction and disable filter export. Rejected imports leave prior inputs intact. No simulated/real comparison. Flagged and combined takes stay available for inspection. |
| E3 | Import D3 JSON and CSV separately. Save a project, close and reopen. Export response text, analysis CSV and HTML. Compare a known −0.50 dB copy with matching off, then on. | Selections, labels, flags, target and recomputed plan survive. CSV retains flagged status. Raw difference is −0.50 dB. Matching adds +0.50 dB and leaves near-zero residual. Report opens offline, distinguishes prediction from measurement and escapes labels. |
| E4 | Reproduce the custom-target mismatch below using the same two files for both interfaces. | Both interfaces reject a combined take as an EQ target. A valid single-speaker target remains usable. The previous valid selection survives a rejected import. |
| E5 | Review [acoustics](../tests/test_acoustics.py), [correction](../tests/test_correction.py), [project](../tests/test_project.py), [response import](../tests/test_response.py) and [CLI](../tests/test_analysiscli.py) assertions against known inputs, independently of the GUI. | Half-amplitude loopback gives −6.02 dB within 0.04 dB over 20 Hz–20 kHz. Inverted delayed path gives 5 ms and negative polarity. Missing cues and dropouts fail. Independent filter response agrees with prediction. Bad projects cannot replace valid work. |

**E3 · Known level change.** Use the following synthetic pair so the result is independent of the EQ model. Import the original example first and the new file second in a fresh project. Use only these two files for the −0.50 dB check. The two curves created by the Example button have different shapes.

```powershell
$python = '.\.venv\Scripts\python.exe'
$after = Join-Path $env:TEMP ("after-" + [guid]::NewGuid() + ".txt")
& $python -c "from dataclasses import replace; from pathlib import Path; import sys; from adamcontroller.response import load_curves,rew_text; c=load_curves('examples/response.txt')[0]; Path(sys.argv[1]).write_text(rew_text(replace(c,name='Half step down',db=c.db-0.5)),encoding='utf8')" $after
& $python run_cli.py compare-response examples/response.txt $after
& $python run_cli.py compare-response examples/response.txt $after --match
$after
```

#### E4 regression check

From the repository root, create a temporary target with this PowerShell snippet. It uses only the supplied simulation. Keep the same file for both checks.

```powershell
$python = '.\.venv\Scripts\python.exe'
$target = Join-Path $env:TEMP ("both-" + [guid]::NewGuid() + ".txt")
& $python -c "from dataclasses import replace; from pathlib import Path; import sys; from adamcontroller.response import load_curves,rew_text; c=load_curves('examples/response.txt')[0]; Path(sys.argv[1]).write_text(rew_text(replace(c,name='Synthetic Both',side='Both')),encoding='utf8')" $target
& $python run_cli.py plan examples/response.txt --custom-target $target
$target
```

In a visible desktop session, import `examples/response.txt` and use **Load target…** on that temporary file. With v1.0.0 the offscreen desktop accepted it and produced a plan. The CLI exited 2. With v1.0.1 expect the desktop to reject the target and preserve the active plan, and the CLI to exit 2. Both paths reject a combined measurement as the **baseline**.

## 2. Muted hardware session · deferred

**Before any live control**, mute or disconnect the source upstream and close ADAM Control. Keep a physical mute available. Check the analog routing and the two serials against the cabinets. [ADAM’s A Series manual](https://www.adam-audio.com/content/uploads/2022/05/adam-audio-a-series-user-manual-english.pdf#page=8) explains why Ext bypasses the rear level knob. Never infer its physical position from LAN gain.

| ID | Procedure | Pass criteria |
| --- | --- | --- |
| H1 | Connect read-only. Match Left and Right by serial, even when addresses were entered in reverse if a complete mapping exists. Record firmware and initial values. Save a separate original panel JSON per side. | Identity and layout are unambiguous. Controls start locked. No implicit mode, gain, input or mute changes. If only one unit is reachable, mark pair checks BLOCKED. |
| H2 | Observe the main window for 60 seconds and keep a control focused. On one verified unit, enable control and use ID. Observe the front LED and compare fresh readings. | No repeated redraw flashes or lost focus at idle. Only the intended monitor identifies. No gain change. Log LAN confirmation and the visual observation separately. |
| H3 | If both are awake in Ext with room to decrease and return under the existing limit, trim Right down 0.5 dB once via **•••**, read both, then return exactly to baseline. Try one master down step and reverse it. | First step changes only Right. Master changes both by the same amount. Offset is preserved. Check both readbacks after every action. If step feedback is enabled, only affected speakers flash. No boost beyond baseline. |
| H4 | With source muted, exercise one reversible LED edit on Right. Check **Before edit** and **Verified edit**, restore and verify. With everything restored and no write pending, disconnect only the control link and reconnect read-only. | Only the selected setting changes. History and readback agree. After loss is detected, controls lock. Reconnection neither replays edits nor silently restores gain. Never force a real mid-write failure. |

Record initial trim per side, mute, input, sleep, voicing, rear knob positions, master limit and source settings **before H2**. The eight-value backup excludes trim, mute, input, power and physical knobs. Voicing is reference-only. The backup does not bind itself to a serial number. Use explicit Left/Right filenames and verify the destination. Run R1 before ending this session.

## 3. Microphone and acoustic session · deferred

Use the [measurement guide](MEASUREMENTS.md). The meter, an Ethernet trim readback and an actual acoustic step answer three separate questions. Keep a basic USB or built-in microphone fixed at ear height. Use 48 kHz, fixed gain and Z weighting. Disable automatic gain, voice processing, direct monitoring and loopback where possible. No absolute SPL claim without a known independent reference.

**Playback gate** — M1 requires microphone access only. Before M2–M4 confirm the physical stereo output, remove headphones, start with the interface turned down and keep a hand on upstream mute. Check that the left channel is available for both timing chirps, including during Right. Each live sweep requires its own confirmation. Stop or Esc ends input and playback. If routing is uncertain, a level jumps unexpectedly, feedback starts or clipping appears, mute upstream immediately, stop and investigate. Never turn up an unknown output to chase a missing cue.

| ID | Procedure | Pass criteria |
| --- | --- | --- |
| M1 | With playback off, select the input and press **Start mic**. Capture quiet room noise and make a soft nearby sound. Try Stop and restart. | Meter responds in dBFS without speaker output. No SPL claim by default. Stop clears the live readings. Verify the app releases the input. If processing or gain cannot be controlled, record that limitation. |
| M2 | With clean input, request Left and choose **Cancel**. Then interrupt a separately confirmed test with Esc. Restart and repeat with Stop. | Cancel is silent. Either interruption stops audio and capture, adds no incomplete take and permits a clean restart. No automatic replay. Test simulated clipping and disconnection in B3 only. |
| M3 | Capture Left, Right and Both at Seat. Export the first set **before** repeating the same slots. Repeat Left and Right without moving the mic. Add one nearby position if time permits. | Sweep follows the selected side with both cues on Left. Valid reports mark simulation false. Both has no single arrival. Compare each side with its own repeat. A second clean position adds an average for that side. |
| M4 | Check the physical −0.5 dB step using the sequence below. | Record the exact electronic step, measured change and return separately. A flash alone cannot pass an acoustic check. |

**M4 · One-computer procedure.** The analysis dialog blocks the main fader and hotkeys. Use separate captures instead of trying to move the controller while recording. A second controller is unnecessary.

1. Reuse M3’s Right baseline if the setup is unchanged. Record the right speaker's Ext trim. Export the room JSON as A. Close analysis. A repeated take with the same position, tag and side replaces the previous one.
2. Mute upstream, verify the pair and the H3 prerequisites, lower only Right by 0.5 dB and confirm the two LAN readings. Return to the identical low source setting. Reopen analysis, reselect the same mic and output, confirm the Right sweep and export B.
3. Mute upstream, restore only the verified step to baseline, check both trims, then repeat the identical Right measurement as A2. Export before closing. Mute upstream again and run R1.
4. In each report use the same Right Seat entry under `measurements`. Read `level_dbfs`, `snr_db`, `delay_ms`, `peak_dbfs` and `warnings`. Calculate B − A and A2 − A from the unrounded `level_dbfs` values. Do not use level matching. To investigate drift, repeat the sequence twice with distinct filenames.

**Proposed screening tolerances, not manufacturer specifications.** Require clean unflagged takes, no clipping and at least 20 dB signal above noise. In M3 use ≤0.2 dB level drift and ≤0.2 ms relative arrival drift for unchanged repeat takes. In M4 aim for B − A between −0.7 and −0.3 dB and an absolute return error ≤0.2 dB. If conditions are unstable, label the acoustic result INCONCLUSIVE. With stable conditions, repeat an outlier and file a reproducible miss. An incorrect electronic readback is a separate failure regardless of microphone quality.

## 4. Extended checks and exit decision

| ID | Optional follow-up | Pass criteria |
| --- | --- | --- |
| X1 | Exchange a known five-or-more-point response with [Room EQ Wizard](https://www.roomeqwizard.com/help/help/html/dataimport.html) as text, including phase where available. Check a known curve in a separate EQ processor offline. | Same units, channel and frequency points at the exported precision. No invented phase or SPL calibration. Compare the predicted curve at 48 kHz with the independently computed filter response. Native MDAT is outside scope. |
| X2 | Repeat B2, D3, E1 and E3 on Windows Arm64, Apple silicon, Intel Mac and both Linux packages. Exercise permissions and optional MIDI/hotkeys in Demo on supported systems. | Correct binaries, signs and units. Denying mic access causes no playback and leaves Demo usable. No duplicate control actions. Record unsupported options separately from failures. |
| X3 | In a later session with stable input, compare Right against an unchanged baseline after a reversible delay change in Ext, or a single supported rear EQ cut in Pure/UNR. Mute upstream for edits. | A known delay increment shifts the relative Right arrival in the same direction, within the measured repeatability. A cut produces a repeatable response difference. Compare the restored take against baseline. Do not equate a generic filter with a rear control. Run R1. |

**R1 · Mandatory after every real session, including an interrupted one**

1. Mute upstream, stop input and playback, save pending measurements. If communication was lost, reconnect read-only and reread before deciding what remains to restore. Never retry blindly.
2. Restore only known differences to the correct serial. Preview file restores first. History’s **Restore selected** writes immediately. Restore delay in Ext and rear EQ in Pure/UNR only when needed. Restore trim in Ext before returning to the original voicing. Restore input, mute, power, physical controls and source settings separately. If an original cannot be verified, keep the source muted.
3. Lock and reconnect read-only. Compare each fresh panel export with its own original, including all four EQ values, delay, brightness, rear LEDs, alternate colours and the voicing field. Compare the separate checklist as well. Record R1 for each side. Leave upstream muted until the operator verifies routing and resumes listening.

**Decision** — Stop live testing on unexpected playback, wrong-speaker control, unexplained gain, an ignored stop or unverifiable restoration. Keep any affected feature open until the failure is reproduced, fixed and retested. Report offline software, physical control and acoustic results independently. All required cases in a scope must pass before calling that scope validated. For each failure keep the shortest reproduction, expected and actual values, redacted evidence, owner and retest build.
