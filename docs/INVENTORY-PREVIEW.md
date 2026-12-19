# Firmware inventory and replay

[Milestone 15](https://github.com/fantuz/adamaudio-controller/milestone/15) · [Work item #102](https://github.com/fantuz/adamaudio-controller/issues/102)

This v2.7.0 preview reads observations collected by Device information or Explorer. Opening the inventory, watching the age change, replaying faults and exporting a report send no requests. Current model permissions stay in force.

## Review recent observations

- For one monitor or a pair, open **Tools → Device & firmware info…**. Select each position once, then choose **Inventory…**. Slot numbers follow the order of the monitor selector. Positions you have yet to read show **Not read**. Close the inventory to refresh an individual monitor. Closing Device information clears its inventory.
- For one inspected device, open **Explorer → Read device → Firmware → Inventory…**. This includes the Sub8 PRO and Sub10 PRO read-only profiles. Changing the target clears the reading.

**Profile scope** describes the existing controller profile. This window is always read-only. A4V, A44H, A77H and A8H controls remain experimental. A7V application evidence requires a supported query and a build date matching its packed ID. The build time has no reported timezone. The AES70 bootloader uses component zero, independently of the application. Missing evidence stays **Unknown**. Local notes, a package version and the bootloader cannot confirm the installed application.

**Last observation** measures elapsed time since the controller received the snapshot. An unsuccessful refresh immediately clears the slot’s version fields while preserving the age of the last observation. At 60 seconds the inventory treats a reading as stale and hides its versions. This is a controller display policy. To check firmware availability, follow the [official utility procedure](../README.md#check-for-a-firmware-update).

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

Choose **Export JSON…** and a new filename. Existing files are protected. The `adam-controller/firmware-inventory-1` report contains the replay flag, expiry policy and anonymous slots. Each slot records its number, canonical model, profile, support, source, elapsed seconds, status and valid version fields. Missing values are JSON nulls. These observations can disclose device types and builds. They exclude device names, serials, addresses, absolute observation times, paths, raw replies and notes. The report cannot apply settings or update firmware.

## Reading the fixture

Each case has an anonymous slot, model, event, parameter count, hexadecimal application payload and expected timestamp or null. Read rows in order. Keep the slot separate from the model so two A7Vs can report different results. The build has no timezone. A missing reply, a bootloader, a malformed record or an unsupported profile gives no current application version. A timeout after a good reply must invalidate the current reading. A previous observation may be stored separately with its age.

The [eight original examples](../tests/fixtures/inventory-preview.json) contain an invented timestamp and no speaker identities. The [verification procedure](TESTING.md#firmware-inventory-and-replay) checks their decoding, replay, profile recognition, display and export. Physical firmware checks and upgrades remain **NOT RUN**.

## Preview verification

The [results sheet](VALIDATION-inventory.csv) preserves the [initial fixture errors](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7867241793) and [first retest](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7867256466). Two [additional regressions](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7867318662) exposed a lost observation age after an empty reply and an obsolete response after changing targets. Explorer now keeps the request log on failure and accepts results only for its active request.

The [final focused run](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7867336448) passed 56 tests and 21 additional interface checks. An automated Demo session on Windows exercised both A7V slots, expiry, replay, export and overwrite protection at four display scales. Installed, human and physical verification remain **NOT RUN**.
