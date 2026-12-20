# Network health and rear-panel synchronization

Open **Tools → Diagnostics → Network health…** to inspect the current A Series
connection. Opening the window sends no commands. The table follows the
controller's current monitor order. A single monitor always occupies Slot 1.
The timeline identifies fields whose readings changed, without identifying
the operator or claiming to know which external control caused the change.

## Try it offline

![Network health in Demo showing one mute notification and two Desk changes found by polling](../assets/changes-310.png)

With Demo enabled and a Demo pair selected, choose **View example**. The
frozen example shows two sets of generated reply times, a mute change after
a notification, two simulated Desk changes and a timeout. **Clear example** returns to the empty Demo
view. Demo opens no network connection. A connected local simulator uses
real loopback requests and is labeled **Loopback**.

## Observe a live connection

1. Connect read-only. If control is already enabled, lock it before opening
   Network health. Confirm the monitor order in the main window.
2. For EQ, LED and delay changes, first select **Include rear panels**.
   Choose **Start monitoring**. The controller reads both channels using the
   existing worker every 2.2 seconds, skipping busy intervals. The normal
   main-window timer pauses while this dialog is open. Keeping it open
   without starting monitoring can leave the last readings marked **STALE**.
3. Use **Timeline** to inspect changes and reconnections. A successful read
   after a notification and a detected change are recorded separately.
   Open **Changes** for individual fields or **Counts** to compare detection methods.
4. Use **Stop monitoring** to stop scheduling reads. A read already in flight
   can still finish. Closing the window, a change of target or permissions,
   a failed read or 12 hours of observation also ends the watch. Closing the
   dialog returns to the main window's usual refresh behavior.
5. **Export JSON…** saves a new file with the latest statistics, up to 256
   timeline entries and the last 256 field changes. Existing files are protected. Times are elapsed
   seconds. Review the export before sharing. It excludes network addresses,
   serial numbers, names, setting values, packet contents and error text.

## Check one control at a time

**Include rear panels** adds a read of one panel per monitoring cycle. On a pair,
the controller alternates slots, so each panel normally updates every 4.4 seconds.
Wait until **Panel reads by slot** shows at least one read per monitor. Hold each position until the
new value appears. Changes between reads can be missed. Stop monitoring to change
the panel option. Use the approved [hardware procedure](QUALIFICATION.md) before
touching physical controls.

**Changes** shows the last 256 detected changes with elapsed time, slot, control,
previous and new readings. The settings stay local. Select a row to plot that
control's readback times on the Hint and Poll tracks. A warning during monitoring
means a reading differed from an earlier sample, which may predate the watch.
Verify the affected fields before editing.
**Counts** totals each detection method per slot and control in the retained history.

| Source | Meaning |
| --- | --- |
| Field hint | The same slot reported a recent notification for the changed field. |
| Filter hint | A filter group notification preceded an EQ change on that slot. The notification does not identify the specific EQ control. |
| Poll | The value changed without a recent matching hint. An unrelated notification can still appear in Timeline. |

**Lag ms** measures the interval from the worker processing the matching hint
to the desktop receiving the readback. Hints expire after seven seconds or when
the relevant reading arrives. The worker retains the latest time for each
field when several notifications arrive between polls. Loss or return of a
trim reading appears in **Timeline** as an availability event. It does not
count as a gain adjustment. The time of a button press and the person or
application responsible remain unknown. A new target, different slot order or
switch between LAN and loopback clears this history. Reconnecting to the same
targets starts with fresh readings and preserves earlier observations.

### Reading the table

| Item | Interpretation |
| --- | --- |
| Session age | Seconds since creation of the current socket. A socket can remain open during an outage. |
| Readback age | Time since the controller received verified channel state. Seven seconds without a fresh reading or a failed operation marks the data stale. |
| Median, p95 and maximum | Milliseconds across the last 256 successful OCA exchanges on that socket. The median averages the middle two samples for an even count. P95 uses the nearest rank. No reply means no timing sample. |
| Failures | Timed out, rejected, malformed or otherwise failed OCA exchanges. A rejection may indicate an unsupported feature. Timeouts are a subset. A single failed operation can involve multiple exchanges. |
| Identity retries | The existing retry on an initial model read timeout. Monitoring never replays a write. |
| Subscriptions | Accepted registrations. The A7V attempts up to seven. Other active profiles rely on polling. Registration alone cannot confirm event delivery. |
| Reads after hint | Successful main or rear-panel polls which observed a new batch of notifications from that slot. Other completed polls are counted separately. A single refresh can cover several hints. |
| Hint to readback | Time from draining the latest batch on the worker to receiving fresh channel state on the desktop. This includes scheduling and polling delay. The actual time of a physical button press is unknown. |
| Reconnects | Reconnections of the same verified models and serials in the same order. Reconnecting resets socket counters and preserves recent timeline entries for those targets. Switching targets starts a new record. |

The table uses the existing connection's exchanges. It does not scan for
other controllers or install software on the monitors. Counts and timing
describe control traffic only. They provide no acoustic measurement.

## Follow a rear-panel change

Open **Rear panel** while connected. The panel normally refreshes the
selected monitor every 1.25 seconds. An event can prompt an earlier read.
Channel polling alone does not read all eight rear-panel settings. To
observe an EQ or LED change, keep that monitor selected in the panel.

- **Updated** shows the successful read time and whether it followed a
  notification. A detected change is named in the panel. Affected panel
  readings are highlighted. The event payload never replaces a reading.
- If a value changes during editing, the preview stays visible and **Apply**
  is blocked. Review the named fields, choose **Revert** and rebuild the
  preview from fresh readings. Even an external change that matches the
  preview requires this review.
- If the last live reading has expired, **Apply** requests a refresh before
  another confirmation. The worker checks identity, channel state and the
  full panel again before writing, including when a confirmation dialog has
  been open. A failed read requires checking the connection.

For an authorized physical test follow the [muted hardware procedure](VALIDATION-v1.0.0.md).
Record visible indications separately from replies and readbacks. Verify the
original state on each side before ending the test.

## Regression checks

Run `python -m unittest -v tests.test_networkhealth tests.test_events tests.test_panelui tests.test_refresh`
in an isolated test environment. The fixtures exercise socket timeouts,
event-driven and periodic refresh, bounded retention, anonymous exports,
locked monitoring, target changes, conflict recovery and keyboard focus
using synthetic data and local UDP peers.
