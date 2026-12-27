# Studio projects and calibration history

The [v2.0.0 Match workflow](MATCH.md) creates a compatible, stopped project containing Original and Matched scenes for one pair. Open it here to compare the scenes or build a timeline.

In **DEMO**, open **Tools → Studio • rooms and groups…**. Choose a target and click **Studio projects…**. This stops Studio’s Lab and Automation services and opens a separate working copy. Restart those services manually when needed.

Projects simulate trim, mute and Dim on A Series pairs. Subwoofers stay read-only. No audio plays and no commands go to physical monitors.

## Try the ten-second example

1. In [Studio](STUDIO.md), select **Group · Main and desk** before opening **Studio projects…**. Click **Example**. It builds two scenes from the Studio target and leaves its settings unchanged.
2. On **Scenes**, preview **Evening**. With the default group, both the A7V and A4V pairs move from −9.0 / −8.5 to −12.0 / −11.5 dB in the preview. The A7Vs in Secondary studio are outside this group. If a channel starts too near the −20 dB floor, the example varies mute instead.
3. On **Timeline**, click **Start from zero**. Expect **Reference** immediately, **Evening** at five seconds and **Reference** at ten seconds. Check **Complete** and **3 of 3 cues**.
4. On **A/B comparison**, choose **Reference** for A and **Evening** for B. With the default levels, **B − A** shows −3.0 / −3.0 dB on each row. Try **Switch to B**, **Switch to A**, then **Restore start**.

## Recover a draft

After an edit, the Studio project editor schedules a local draft save. Use **Keep draft & close** to save the draft before leaving. Next time choose **Recover** to reopen with cues stopped. **Start fresh** lets the next edit replace the earlier draft. Save a permanent copy before replacing a project. If a file changed on disk, choose another name. Add the saved JSON to the [Project library](LIBRARY.md) to keep independent checkpoints.

## Keep a portable copy

Choose **Save as…** and give the project its own local JSON file. Save again after edits. **From Studio** and **Example** start fresh copies from Studio. Save any work you want to keep before replacing the current project.

**Open…** checks the file and keeps your current project if loading fails. Reopen the saved example and check that **Timeline** shows **Stopped**, even if it includes a cue at zero seconds.

Files contain room and group names, local IDs, pair settings, up to 24 undo entries per pair, scenes and cue definitions. Keep names private when sharing. The file limit is 2 MiB. Use a separate file from Studio’s automatic `studio.json` and from [EQ projects](EQ.md).

## Calibrate a pair in an existing project

1. Open a Studio project or start with **Example**. Stop the timeline if it is running. Go to **Calibration → Calibrate pair…** and select one A Series pair. Check the room and pair, especially when two rooms have identical models.
2. Review the [three bands for each position](BALANCE-ENGINE.md). In the generated example, the largest gap falls from 1.50 dB to a predicted 0.50 dB with a 1.0 dB cut on Left. Try **Measurements → Example follow-up** for a separate simulated observation of 0.40 dB. Export a [standalone report](BALANCE-REPORT.md) from **Review**.
3. Use **Rehearse → Record result** for a history entry only. For a proposed correction, choose **Rehearse cut** and then **Add scenes** or **Apply in project…**. Both choices add **Original** and **Matched** together. If either name already exists, both new names receive a common free suffix. Existing scenes, cues and undo entries stay in place. Applying the correction adds a normal undo entry to the selected project pair only. Use **Scenes → Undo pair** to reverse it.
4. Return to **Calibration** and choose a history row. Newer records appear first, with the recording time in UTC. The top table shows the pair, event, confidence and recommended Left and Right cuts. The lower table breaks down the signed Left minus Right gap for each seat and band in dB. The summary reports the largest absolute gap. A dash indicates that a value is unavailable.
5. Choose **Save as…** to retain the history. Keep an older copy if you need to reopen the file in v2.0.0. Projects without recorded calibrations keep schema 1. Recording a calibration adds a schema 2 history that requires v2.1.0 or later.

The project can hold 64 calibration records. The app checks both the scene and history limits before committing changes. Each record keeps the pair ID, model, relative band measurements, repeat counts, simulation and microphone correction flags, confidence, warnings and the recommendation or reason for withholding it. Raw measurements and filenames stay outside the history. Keep the original files to repeat an analysis. Loading a project never applies recorded actions or starts the timeline.

## Capture and review a scene

On **Scenes**, choose a room, group or pair. Enter a unique name and click **Capture scene**. Adjust the project using the half-dB controls, **Mute**, **Dim** or **Pair settings…**, then capture a second scene. A project holds up to 64 scenes.

**Preview** lists every scene with its target. Choosing a scene also selects its target. Changing **Target** selects a matching scene if one exists. Check the target again before adjusting levels.

Review both channel changes, mute, Dim and each pair’s current limit. **Apply to project** updates the working copy. A scene cannot raise a ceiling. A blocked pair prevents the entire scene from applying. **Undo pair** affects just the selected row.

**Copy to Studio…** is the only transfer back. It transfers the selected scene’s settings to the local Demo Studio. Review the destination values and pair IDs, expand the details for larger groups, then choose **Apply** or **Cancel**. Matching names or models alone are insufficient. The target ID, pair IDs, membership and models must match. After transfer use **Undo for pair** in Studio for each changed pair if needed.

## Schedule scenes

![Three saved scene cues in the stopped Demo timeline](../assets/timeline-180.png)

On **Timeline**, select a scene, set **From start** in whole seconds and click **Add cue**. Use up to 128 distinct times from 0 to 86,400 seconds. To change a cue, remove it and add its replacement. Remove any cues referencing a scene before deleting that scene.

**Start from zero** checks all scheduled targets. **Next cue** jumps forward during a run. **Stop** keeps the last settings. Starting again runs from zero. Delayed cues run once each in order. Unexpected target changes stop the sequence. Closing the window stops the run.

## Compare two scenes

![The temporary comparison shows Evening three decibels below Reference](../assets/compare-180.png)

Choose different scenes covering the same pair IDs. The table matches pairs even if their order differs. **Active L / R** tracks the temporary comparison. **Restore start** returns to the settings present when you began comparing. Leaving this page discards the comparison without changing project history. Use **Scenes** to keep a preferred setting.

See the [verification guide](TESTING.md) for synthetic checks and the limits of Demo evidence.
