# Prepare a verification plan

A verification plan helps you decide which observations still need a person at the monitors. You can prepare it without speakers, a microphone or a network connection. It never starts a measurement, writes a setting or authorizes an update.

## Try the rehearsal

1. Enable Demo in Settings and choose **Tools → Diagnostics → Verification plan… → Demo pair** to see two simulated A7Vs.
2. Review Slot 1 and Slot 2 independently. The first application build matches. The second differs. Both bootloaders match. The example cannot tell you which physical speaker occupies either position.
3. Mark one item reviewed and flag another for attention. Check that the other slot keeps its own state. You can return a step to pending. **Hardware NOT RUN** stays visible even if you review everything.
4. Save a text copy for printing or a JSON copy for other tools. Choose a new file. Review markings describe the plan only. They do not attest to a successful test.

## Use existing reports

Open an earlier **Inventory** export as the baseline, then optionally add a follow-up inventory. This works with Demo off. Use the [anonymous inventory files](INVENTORY-PREVIEW.md#compare-firmware-reports) supported by the comparison tool. Comparison results and plans have different formats and cannot substitute for an inventory.

Each report is limited to 65,536 bytes. Saved ages describe the observations at export. Two matching slot numbers or models cannot prove device identity. Check the actual monitor order before relying on a comparison. Missing, expired, read-only and incompatible observations limit the checklist. A bootloader cannot stand in for an application build.

Replacing either input or removing the follow-up clears previous review marks. Cancelling or failing to load a file preserves the current plan. Export before changing files if you need a record. The plan keeps no private monitor names, addresses or serials. A JSON export can include model and build details from both validated snapshots. Inspect it before sharing.

## Command line

```sh
adamctl verification-plan --example
adamctl verification-plan before.json
adamctl verification-plan before.json --after after.json --json --save plan.json
```

The example is generated on demand and needs no stored Demo settings. The CLI prints a text plan by default. Use `--json` for structured output and `--save` to create a new JSON file. Exit 0 means the plan was created. Exit 2 indicates invalid input or a save error. The CLI cannot mark a physical result as passed.

## What remains untested

The plan is a preparation aid. A real qualification requires independent identity checks and baseline records for each speaker, authorization for each operation and readback against the correct baseline. Keep hardware, visual observations and acoustic measurements separate. No plan changes the supported model list or the read-only scope of Sub PRO.
