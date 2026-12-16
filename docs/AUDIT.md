# Profiles and firmware audit

Open **Tools → Profiles and firmware audit…**. Both tabs start with examples, even if monitors are connected. The dialog works offline and never queries a device, reconnects a pair, applies settings or starts an updater. It reads only files you choose.

## Try it in Demo

1. On **ADAM Control profiles**, turn on **Differences only**. In the Flat example, Left has a saved delay of 1.2 ms and a controller delay of 0.8 ms. The difference is −0.4 ms.
2. Select **Manual**. Left now matches. Right differs by −0.3 ms.
3. On **Firmware before / after**, choose **Settings**. The example changes voicing from UNR to Ext and front brightness from 128 to 64. Choose **Capabilities** to see an object reported only in the second snapshot.
4. Clear **Differences only** to include matching rows. **Load example** resets the current tab. Opening the first file clears both example inputs.

The examples illustrate how to read the results. The changes are synthetic and make no claim about the effects of any real firmware release.

## Compare an ADAM Control system with saved settings

![Example comparison of a Flat profile with saved controller settings](../assets/profiles-130.png)

1. Choose **Open ADAM Control…** and select a schema 2 system JSON, such as a copy of `system-state-internal.json` or `system-state-save.json`. The selected system in that file determines the devices and profiles. A saved system can be older than the active one.
2. Choose **Open Controller…** and select a [stereo preset](PRESETS.md) or a single rear-panel backup. For a single backup, explicitly select Left or Right. The dialog checks the controller file’s schema, checksum, model and settings.
3. Choose **Flat** or **Manual**. If the saved mode is supported, the dialog initially selects it. Compare by position and model. Controller files omit serials, so verify the position yourself.

| Row | How to interpret it |
| --- | --- |
| Model | A missing position or different model prevents comparisons on that side. The other side can still be reviewed. |
| Delay | Controller delay minus ADAM Control delay, in 0.1 ms steps. A positive difference means the controller file stores more delay. Missing or unrepresentable values stay unavailable. Delay requires Ext. |
| Gain / Ext trim | Displayed separately for reference. Profile gain and stored Ext trim have different meanings. Neither measures acoustic volume. |
| Cached build | The build date saved by ADAM Control. A cached date cannot verify the currently installed firmware. |
| Controller | Settings from the controller file shown for context. Manual filter banks and SoundID data have no direct rear-panel equivalent here. |

The profile tab covers A4V, A44H, A7V, A77H and A8H Left and Right positions. No other positions, endpoint addresses, filter coefficients or SoundID data are imported.

## Audit one monitor across a firmware update

![Simulated before and after report with changed firmware, settings and capabilities](../assets/audit-130.png)

1. Before updating, save the monitor’s **AES70 Explorer → Export JSON…** report. Redacted exports are sufficient. For a stereo pair, keep separate left and right files.
2. Use the official [ADAM Control utility](https://downloads.adam-audio.com/home) for update availability and installation. Mute the source upstream and close this controller before using ADAM Control. Keep power and Ethernet connected throughout. Ext can bypass the rear level knob.
3. After updating, export a fresh Explorer report for the same monitor using the same connection type. Check voicing, input, mute and trim before playback.
4. In **Firmware before / after**, open **Before** and **After**. Use **Swap files** if capture dates are reversed. Repeat for each monitor.

The audit requires matching models and rejects comparisons between simulated and LAN snapshots. If both files include serials, they must match exactly. With a redacted or missing serial, identity remains unverified. Check the source yourself. Private Explorer reports may contain identifying data and raw replies, so keep them local.

| Category | Evidence |
| --- | --- |
| Firmware | A7V application dates are cross-checked against their packed build IDs. Bootloader component #0 and any other components appear separately. Without two validated application builds, the comparison stays unconfirmed. A later date does not establish that a build is current. |
| Settings | Decoded settings available in both reports. For standard actuators, values and limits are compared independently. A change in range alone does not count as a changed setting. |
| Capabilities | Object numbers, AES70 classes, versions, parents, raw ranges and reported protocol version. Where available, Sub PRO filter readings are split into individual properties. |
| Reads | Final observed outcome per object and method, including timeouts and unsupported reads. Opening the audit never retries a request. |

**Before only** and **After only** describe the files. A partial scan, different transport or changed Explorer version can explain a missing reading. Differences alone do not establish firmware causation or write support.

## Privacy and file handling

**Export report…** saves all comparison rows, even if the table is filtered. Choose a new file name. Existing files are protected. The output is a schema 1 audit JSON with a SHA-256 checksum of the sorted, compact JSON payload before the checksum field is added. It is a report for review and cannot be recalled as a preset.

Reports include compared values, model, interpretation and whether the example or Explorer evidence was simulated. They exclude serials, endpoint addresses, file paths, system and preset names, roles, notes and raw replies. A report can still reveal your settings.

Import limits are 4 MiB for ADAM Control systems, 16 KiB for controller files and 8 MiB per Explorer snapshot. Invalid input leaves the prior view intact. When two valid files cannot be compared, the table clears and export is disabled.
