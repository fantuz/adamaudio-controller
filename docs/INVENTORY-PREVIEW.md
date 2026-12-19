# Firmware inventory and replay preparation

[Milestone 15](https://github.com/fantuz/adamaudio-controller/milestone/15) · [Work item #102](https://github.com/fantuz/adamaudio-controller/issues/102)

The [eight examples](../tests/fixtures/inventory-preview.json) are synthetic test inputs for v2.7.0. They contain an invented timestamp and no speaker identities. They exercise the existing profile matcher and A7V application decoder offline. No inventory screen, updater or new network operation ships with this preview.

## Reading the fixture

Each case has an anonymous slot, model, event, parameter count, hexadecimal application payload and expected timestamp or null. Read rows in order. Keep the slot separate from the model so two A7Vs can report different results. The build has no timezone. A missing reply, a bootloader, a malformed record or an unsupported profile gives no current application version. A timeout after a good reply must invalidate the current reading. A previous observation may be stored separately with its age.

Run `python -m unittest tests.test_inventory_preview -v` offline. The test checks case contents, decoding, rejection and model eligibility. It does not implement a stateful replay engine.

## Planned acceptance checks

1. Display model, profile, firmware source, last observation and current availability for each slot. Separate application and bootloader. Never infer a vendor update from the fixture date.
2. Replay dropped, late, duplicate and out-of-order replies against a synthetic clock. Compare the expected and observed slot after every event. Require zero writes, zero cross-slot updates and no stale version shown as current.
3. Exercise all five A Series and both Sub PRO profiles plus an unknown device. Keep existing capability restrictions. Export only anonymous evidence. Exclude addresses, names, serials, packet captures and local paths.
4. Compare with the official ADAM utility only in a separately authorized device check. Keep physical firmware checks and upgrades **NOT RUN** until then.
