# Studio for multiple rooms

Choose **Stereo match…** for the [v2.0.0 stereo workflow](MATCH.md). It stops Lab and Automation, lets you pick one pair within the target and previews a cut from separate channel measurements. Rehearse on a copy before applying a reviewed change to that Demo pair.

Choose **Studio projects…** for [portable projects, scenes, one-shot schedules and A/B comparison](PROJECTS.md). This stops the Lab and Automation services. Project changes stay separate until you explicitly copy a scene to matching Demo pairs. If you plan to return to an older release, back up the closed Studio’s `studio.json` first. Earlier releases cannot read the new Scene undo entries.

From **DEMO**, open **Tools → Studio • rooms and groups…**. Studio is a separate simulation with a shared target menu. Entering it stops the main controller's automation and disconnects its MIDI input. Studio never connects to a physical monitor, starts audio or opens a MIDI input. Its Lab and Automation services start off and bind only to this computer.

## Review a Studio workflow

Open **Review** to prepare one selected room, group or pair without leaving Studio. The target summary is anonymous: it contains only the target kind, model list and pair/channel counts. The seven review stages deep-link to the existing Control, Rooms, backups, calibration history, Studio projects, Automation routes and verification plan. Opening a child tool stops Lab and Automation first. On return, Studio compares the target digest; a changed target or topology invalidates the saved marks instead of transferring them.

Review progress is saved beside the Studio as `studio.json.workflow.json`, never inside the workspace or a portable project. It contains a checksum, an opaque Studio/target digest, stage marks, stopped-recovery result and an optional redacted Explorer ledger. Corrupt or stale progress changes nothing and starts no listener, MIDI input, audio device or network client. **Verify stopped recovery** round-trips an independent in-memory copy; it does not qualify a physical restore.

Explorer attachments remain session-only source evidence. **Capture redacted evidence** copies only anonymous slot number, model, source type, UTC capture time, completeness, read counts and a digest of typed firmware/capability/settings facts. Serial numbers, addresses, names, paths, notes and tokens are excluded. The original report is not changed.

Mark every stage **Reviewed** and verify stopped recovery to enable JSON and printable HTML export. Existing files are never overwritten. The bundle includes the A01–A22 field / H01–H26 bench crosswalk, but each result remains independent and **NOT RUN**. A software-review bundle cannot qualify a monitor, room, microphone, playback path or phone.

## Organize rooms

On a short display the workspace scrolls, keeping the bottom status and
**Done** controls available. Use arrow keys in review tables and Tab to
reach the next control.

![Five example rooms and the Main and desk group](../assets/rooms-160.png)

| First launch | Pair A | Pair B | Read-only subwoofers |
| --- | --- | --- | --- |
| Main studio | A7V | — | Sub10 PRO |
| Editing desk | A4V | — | — |
| Mastering room | A8H | — | Two Sub8 PRO |
| Secondary studio | A7V | — | — |
| Production room | A44H | A77H | — |

1. Choose **Rooms → New room…**. Pick one or two stereo pairs and up to two subs. A second pair provides A/B monitoring positions. Selecting the room controls both pairs. Choose a single pair in **Target** to address only A or B. Selecting A never mutes B automatically.
2. Select a room and choose **Duplicate…** to copy settings with fresh IDs and empty histories. **Rename…** keeps the original IDs. The room list highlights the subject of the edit. **Use room** or a double-click selects it for control.
3. Choose **New group…**, name it and check complete pairs in any rooms. Choose **Use group**. Removing a group keeps its rooms. Remove groups referencing a room before removing that room. Changes to room or group definitions stop both the lab and local services.

A workspace holds up to 16 rooms and 16 groups. Names are unique within the workspace. Studio saves its checked JSON file automatically as `studio.json` beside the configuration history. It contains names, local IDs, settings, members and the latest 24 changes per pair. Existing stereo presets, project schedules and the main Demo recovery journal stay separate.

## Rehearse multi-room routes

Open **Studio → Automation → Routes…**. Each replay starts from a checked
copy of the workspace as it was when the window opened. This includes
your room groups and pair ceilings. No servers or MIDI inputs are needed.
The rehearsal has no action to install a route or change Studio.

1. Try **Example**. A Home Assistant mute wins over a simultaneous MIDI
   step in the first room. An OSC step goes to the last room. A 500 ms
   old unmute expires. Check each pair's starting and ending dB values,
   mute, Dim and number of changes.
2. Choose **Clear**. Select a room, group or pair and add a MIDI note
   tap, OSC or Home Assistant command. Set **After** to zero to compete
   with the last event. **Age** applies to OSC and Home Assistant.
3. Use **Undo last** or **Replay** to inspect the sequence. A timeline
   holds 64 commands. Choose **Export CSV…** to share the simulation
   without room names or local IDs. Pair 2.1 means the first pair of
   the second room. Match these numbers to the target menu locally.

Simultaneous commands can run in different rooms. Overlapping routes
follow Mute, Dim, step down, step up, Restore Dim, then Unmute, with the
first request winning a tie. A losing group skips all of its members.
Even a blocked winner reserves its pairs for that instant. A single
pair at its limit blocks a linked step. A MIDI toggle turns on unless
all selected pairs are already on. If Studio changes during review,
reopen Routes to refresh the starting state. These policies apply only
to the offline rehearsal with its example MIDI notes.

## Studio backups

Before replacing a changed workspace, Studio saves and checks the previous version in `studio.json.backups`. After a successful save it keeps the latest 24 verified versions. An interrupted save can leave an extra checkpoint until the next successful save. Studio skips damaged backups and invalid dates without deleting those files. Repeating a command that changes nothing uses no slot. These files contain room names and settings. Keep them private and keep a separate copy off the computer for disk failure.

1. In Demo, open **Studio** and mute one simulated pair. Choose **Studio backups…**. This stops Studio automation, Browser remote and Lab. Select a UTC timestamp, or **Browse…** to read a saved Studio file. The list compares rooms and groups by their original IDs. Select a row to inspect its settings and membership. For a dimmed pair, **restore** shows the level increase when you turn off Dim.
2. Choose **Recover copy…** and a new JSON filename in a writable local folder. The app rechecks the selected file, verifies the copy and refuses an existing destination. **Open copy…** opens a separate Studio marked **DEMO COPY**. Its changes save to that file. No schedule, MIDI connection or listener starts.
3. Close the copy to return to the original. Use **Browse…** on another day to inspect the recovered file and create a fresh working copy. To make the copy your default manually, close Studio first and preserve the original file.

Studio accepts earlier schema 1 workspaces with a valid checksum and supported fields. Unknown versions, duplicate names, broken membership references and damaged data cannot be recovered from that file. If the primary file is damaged, or missing with backups available, Studio offers recovery instead of loading the example rooms. Choose another version or browse to an intact file. If a backup or save fails, Studio reports unsaved edits. Check the storage folder before **Retry save**. If another editor changed the workspace on disk, reopen it before trying again.

Choose **Automation → Rehearsal…** to [simulate MIDI, OSC and Home Assistant together](AUTOMATION.md#automation-rehearsal). This also stops Studio services and uses its own simulated A7V pair, independent of your selected Studio target.

## Control a group

Choose **Group · Main and desk**. Both pairs start at −9.0 and −8.5 dB. **− 0.5 dB** lowers both pairs. **Mute** and **Unmute** operate on all listed pairs. **Dim** lowers the selection by up to 12 dB, limited by the lowest undimmed channel. **Restore** reverses Dim. A subsequent level change cancels the affected restore points. The −20 dB floor and each pair's ceiling are checked before committing a linked step. If any channel would exceed a limit, all pairs keep their settings.

Select a row and open **Pair settings…** to edit left and right trim in half-dB increments, set a ceiling up to +6 dB and review previous changes. **Undo for pair** rolls back just that row. A group change can therefore be undone for one pair without touching its neighbours.

**Calibration** previews the effect of distance on arrival time for the selected pair. The nearer monitor would need a delay of the distance difference divided by 343 m/s. Distances are session-only. Digital trim, acoustic level and physical knob position are distinct. Use [measurements](MEASUREMENTS.md) for acoustic analysis.

## Inspect every speaker

![Studio dashboard showing 15 devices](../assets/studio-160.png)

**Speakers** shows each slot, its target membership, simulated level and state, lab connection, synchronization and firmware source. **Capabilities…** distinguishes simulated control, transport and evidence from a saved Explorer report. All five A Series profiles support the Studio exercise. Sub8 PRO and Sub10 PRO slots are inspection-only. Layouts describe placement, with no assumed crossover routing or bass redirection.

- **Match** means the separate lab device and Studio agree on trim and mute. **Drift** means one differs. **Check** indicates a simulated fault. Starting a new lab copies the current Studio values. No automatic synchronization occurs.
- Select a row and **Attach Explorer report…** to review a saved, matching-model snapshot. **File** means a device report, **Sim** a synthetic report and **Lab** a simulated A7V build. Saved evidence takes priority and stays in memory until detached or closed. Verify the physical identity yourself. Matching models alone cannot distinguish two A7Vs.
- Unknown builds stay unknown. A bootloader version is separate from application firmware. Check available upgrades in [official ADAM Control](A7V-HARDWARE.md#version-and-update-checks). Reports never unlock a command.

## Test the network clients

![Studio Lab with 15 loopback devices and four selected monitors](../assets/studiolab-160.png)

1. Choose **Group · Main and desk → Lab → Start lab**. The network lab supports up to 32 devices at once. It creates independent local copies of all rooms with their current trim, mute state and ceilings. Every subwoofer counts as one device.
2. Choose **−0.5 dB**. The marked monitors should record four writes, with zero outside the selection. Try the inverse step, Mute and Unmute. These buttons change the temporary lab peers. Studio controls and automation change the separate saved simulation.
3. Select a row for **Apply fault** or **Inspect row**. Changing the row does not change the group. Try Disconnect, Lose next write reply, Disconnect on write, Replace identity, Hide trim or Delay replies. Use **Reconnect** to clear reversible faults. Restart the lab after identity replacement.
4. Select either Sub PRO model and **Inspect row** for the synthetic TCP filter readings. See [subwoofer interpretation](SUBWOOFERS.md). An unsupported property cannot be assumed to be zero.
5. **Stop** discards the lab copies. A target change during a pending request also stops the lab. Network errors after preflight can leave some selected monitors changed. Inspect the individual readbacks and counters before retrying.

To run independent endpoints from the command line, use `adamctl lab --studio A7V A7V A4V A4V "Sub8 PRO" --seconds 60`. This command opens local endpoints only. The [single-pair lab](LAB.md) remains available separately.

## Automate one target

Choose the room, pair or group first. On **Automation**, optionally enable OSC and **Allow Demo commands**, then choose **Start**. Default ports are TCP 8766 and UDP 9001 on `127.0.0.1`. Use the displayed address and **Copy token**. Studio uses a distinct 32-character target ID in each route. Switching targets stops both services and drops queued commands. Start again explicitly. Tokens are normally random on every start. If you set `ADAM_CONTROLLER_TOKEN`, the local token is derived from that secret and the target membership. Copy the displayed token, keep it private and avoid forwarding the ports.

| Interface | Studio path or workflow |
| --- | --- |
| [HTTPS](HTTPS.md) | GET `/v1/studio/<id>/status`, POST `/v1/studio/<id>/command` with [the standard bearer header and action body](AUTOMATION.md#http-interface). Replace `<id>` with the displayed ID. |
| OSC | Send to `/adam/<id>/status`, `/step`, `/mute` or `/dim` under the same target prefix. Replies use that prefix with `/state` or `/result`. Follow the [OSC argument rules](OSC.md#wire-format), padding the longer address to a multiple of four bytes. |
| Home Assistant | Export a package for the current ID. In [Home Assistant on the same computer](HOME_ASSISTANT.md), use the secret key shown in the file, `adam_studio_<id>_authorization`, with the value `Bearer <copied token>`. Update it after rotation. Only the running target answers. |
| MIDI | Choose an example message and **Apply in Demo**. **Edit mappings…** opens the offline editor. Use **Keep draft** to update this target's session mappings. Save reusable profiles with [Export](MIDI.md). Sleep and physical MIDI input are excluded. |

HTTPS adds `target_id` and `pair_count`. A side reports a level only when every selected pair agrees on that side. Otherwise it returns `null`. Mixed models report `mixed`. Muted and dimmed mean all selected pairs have that state. A queued command still needs readback. A ceiling, a target change or an open editor can prevent it from completing.

To finish, stop automation and choose **Done**. The main Demo pair keeps its previous values. Existing single-pair [HTTPS](AUTOMATION.md) and [OSC](OSC.md) clients retain their original routes.
