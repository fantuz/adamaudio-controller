# Firmware inventory and replay

## Compare firmware reports

From v2.8.0, **Tools → Diagnostics → Compare firmware reports…** works without a connection or Demo. Choose **Open before…** and **Open after…**. Use inventory JSON files exported by v2.7.0 or later. The order is yours to choose. A firmware build date describes the software and cannot tell you which reading came first.

To use observations already in Device information or Explorer, open **Inventory… → Compare…**. Load the earlier file with **Open before…**. **Open after…** switches to a second saved file. **Use current** returns to the inventory behind the window. Opening the comparison sends no query and never refreshes a monitor. Close the comparison and inventory before refreshing in the original panel.

Check the monitor order. The app compares Slot 1 to Slot 1 and Slot 2 to Slot 2, even for identical models. Anonymous reports cannot prove identity. Select a tab to see both readings. Use Ctrl+Tab to switch between two slots, Space to activate a focused button and Escape to close.

| Result | Interpretation for each component |
| --- | --- |
| Match | Both readings contain the same validated application ID or bootloader version. |
| Changed | The values differ. This alone cannot confirm an upgrade or identify a newer release. |
| Unknown | An observation, model or value is unavailable. Two missing values never count as a match. |
| Incompatible | The models or sources differ, or one source is fault replay. LAN UDP, LAN TCP and Demo are separate sources. |

A saved report is historical. Its age is fixed at export. Current readings keep aging in the comparison and are checked again after the save chooser closes. A simulated replay follows its own timeline. At 60 seconds, the inventory hides expired versions. The bootloader and application are compared independently. A package verdict recorded in an older file describes the original package check only.

**Export comparison…** creates a separate JSON file. It includes both anonymous readings and the result for each slot. Review the models and builds before sharing. Comparison files use `adam-controller/firmware-comparison-1` and cannot be opened as inventory baselines. The reader accepts only UTF-8 `adam-controller/firmware-inventory-1` files up to 65,536 bytes with the expected fields. Unknown fields, repeated keys and conflicting evidence are rejected. If a file fails to open, the previous selection stays in place. Choose a fresh name if the destination exists.

```sh
adamctl inventory-diff before.json after.json
adamctl inventory-diff before.json after.json --json --save comparison.json
```

The CLI uses the same rules. It returns 0 on a completed comparison and 2 on bad input or a failed save. Inspect the per-slot results to decide what changed. The CLI's separate `diff` command accepts Explorer snapshots.

## Collect an inventory

[Milestone 15](https://github.com/fantuz/adamaudio-controller/milestone/15) · [Work item #102](https://github.com/fantuz/adamaudio-controller/issues/102)

The v2.7.0 inventory reads observations collected by Device information or Explorer. Opening the inventory, watching the age change, replaying faults and exporting a report send no requests. Current model permissions stay in force.

## Review recent observations

- For one monitor or a pair, open **Tools → Device & firmware info…**. Select each position once, then choose **Inventory…**. Slot numbers follow the order of the monitor selector. Positions you have yet to read show **Not read**. Close the inventory to refresh an individual monitor. Closing Device information clears its inventory.
- For one inspected device, open **Explorer → Read device → Firmware → Inventory…**. This includes the Sub8 PRO and Sub10 PRO read-only profiles. Changing the target clears the reading.

**Profile scope** describes the existing controller profile. This window is always read-only. A4V, A44H, A77H and A8H controls remain experimental. A7V application evidence requires a supported query and a build date matching its packed ID. The build time has no reported timezone. The AES70 bootloader uses component zero, independently of the application. Missing evidence stays **Unknown**. Local notes, a package version and the bootloader cannot confirm the installed application.

**Last observation** measures elapsed time since the controller received the snapshot. An unsuccessful refresh immediately clears the slot’s version fields while preserving the age of the last observation. At 60 seconds the inventory treats a reading as stale and hides its versions. This is a controller display policy. To check firmware availability, follow the [official utility procedure](../README.md#check-for-a-firmware-update).

If a Device information or Explorer read takes 60 seconds without a response, the controller requests cancellation, clears the affected slot’s current versions and shows a timeout. You can review the inventory or close the panel. The controller accepts another operation only after the previous worker has finished. A timed-out Device information request also clears the Session dashboard firmware cache and records one failed operation. The separate UDP counters do not change just because the display deadline passed. Retry manually with **Refresh** or **Read device**. A late reply cannot fill a newer request, even for the same monitor.

## Check a package comparison

**Package check** compares a fresh A7V application reading against the local ADAM Control package or the dated reference shown in the parent panel. It reuses the completed check without opening files or connecting to a service. **Older than**, **Matches** and **Newer than** describe that one package. A match cannot rule out a newer release. The comparison stays **Unknown** for Demo, replay, unsupported queries and incomplete or conflicting evidence. Stale readings lose their comparison.

Choose **Update guide** to see the steps for checking **Global Settings** in ADAM Control. This button opens local instructions only. Mute the source upstream before connecting ADAM Control because Ext can bypass the rear level knob.

## Replay faults in Demo

With a Demo reading open, choose **Replay faults**. A separate pair of synthetic A7Vs uses a simulated clock. Each **Next event** click advances the example. **Back to readings** returns to the original inventory, which continues to age independently.

| Simulated time | Event | Expected evidence |
| --- | --- | --- |
| 0 s | Initial responses | Slot 1 shows the synthetic application build. Slot 2 shows only bootloader 1.2.3. |
| 5 s | Duplicate | The first slot keeps its original build and age. |
| 10 s | Missing reply | Slot 1 loses its version values. Slot 2 keeps its bootloader. |
| 15 s | Older reply arrives | Slot 1 remains unavailable. |
| 20 s | Fresh reply | Slot 1 recovers independently. |
| 60 s | Expiry | Slot 2 becomes stale. Slot 1 is 40 seconds old and still available. |

## Export a report

Choose **Export JSON…** and a new filename. Existing files are protected. The inventory checks freshness again after you select a destination. The `adam-controller/firmware-inventory-1` report contains the replay flag, expiry policy and anonymous slots. Each slot records its number, canonical model, profile, support, source, elapsed seconds, status and valid version fields. The optional comparison uses `older`, `match` or `newer` and a `local` or `dated` reference. Missing values are JSON nulls. These observations can disclose device types and builds. They exclude device names, serials, addresses, absolute observation times, paths, raw replies, utility messages, links and notes. The report cannot apply settings or update firmware.

## Reading the fixture

Each case has an anonymous slot, model, event, parameter count, hexadecimal application payload and expected timestamp or null. Read rows in order. Keep the slot separate from the model so two A7Vs can report different results. The build has no timezone. A missing reply, a bootloader, a malformed record or an unsupported profile gives no current application version. A timeout after a good reply must invalidate the current reading. A previous observation may be stored separately with its age.

The [eight original examples](../tests/fixtures/inventory-preview.json) contain an invented timestamp and no speaker identities. The [verification procedure](TESTING.md#firmware-inventory-and-replay) checks their decoding, replay, profile recognition, display and export. Physical firmware checks and upgrades remain **NOT RUN**.

Run `python -m unittest tests.test_inventory_safety -v` offscreen for the dropped-callback, same-monitor retry, package advice and export checks. The stalled-worker test shortens the timer after checking its 60-second default, blocks the worker and suppresses its normal reply. It requires both panels to time out while commands remain locked until the worker drains.

## Development verification

The [results sheet](VALIDATION-inventory.csv) preserves the [initial fixture errors](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7867241793) and [first retest](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7867256466). Two [additional regressions](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7867318662) exposed a lost observation age after an empty reply and an obsolete response after changing targets. Explorer now keeps the request log on failure and accepts results only for its active request.

The [Explorer retest](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7867336448) passed 56 tests and 21 additional interface checks. An automated Demo session on Windows exercised both A7V slots, expiry, replay, export and overwrite protection at four display scales.

The [follow-up checks](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7868542790) reproduced a duplicate reply completing a later Device information read for the same serial on `ce60686`. With separate request tokens, the timeout checks, package guidance and export safeguards in place, all 102 focused tests passed. All 36 additional display-scale checks and four automated Windows Demo runs also passed. See the [release sheet](VALIDATION-v2.7.0.csv) for installed checks. Human and physical verification remain **NOT RUN**.
