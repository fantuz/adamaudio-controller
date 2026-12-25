# Compare saved diagnostics

## Chart a history of sessions

Choose **History…** in Compare diagnostics. Click **Add session…** once per
observation period, oldest first. Choose one Network health file, one LAN
details file or both together. Each session adds a column. Select a row
to chart its values. **Undo last** removes one column. **Clear** starts over.
The window retains up to 24 sessions in memory. Export the table as CSV
before closing it. A failed import preserves your timeline.

In Demo, choose **Example**. Slot 2's median rises from 4 to 6 ms in
session 3 and falls back to 4 ms. Discovery finds zero endpoints in that
session even though a direct read succeeds. These events can involve
different devices. Importing a valid file replaces the example.

Each column has equal spacing regardless of elapsed time. Gaps indicate
missing values. Counts accumulate within a session. Check observation time,
slot assignment and sample count before drawing conclusions. The chart
rejects mixed Network health modes but cannot establish physical identity
or chronology. Saved exports include fixed labels and readings only.

An identity mismatch withholds both slots for that column. Check assignments
before comparing later sessions. A cancelled, failed or limited search
leaves gaps for endpoint and unresolved counts. A completed search that
found nothing can show zero. The per-slot session duration can restart
after a reconnect even when the total observation window keeps growing.

## Compare two periods

Open **Tools → Diagnostics → Compare diagnostics**. This window reads reports from disk. It never searches for speakers, starts a service or changes your connection.

## Try the example

Enable Demo and disconnect any live session. Choose **Example**, then **Hide identical rows**. The second search finds no candidates, but the direct read still succeeds. Slot 2 has an extra timeout and a slower 95th percentile. Studio's proposed port is in use even though all four temporary HTTPS tests passed.

Those results can coexist. A direct read uses an address, discovery uses multicast, and the HTTPS checks use temporary ports on this computer. A successful HTTPS check cannot tell you whether a monitor is reachable. A busy port may belong to a service you already started.

Use **Swap** to reverse the comparison. **Clear** removes both selections from the window. Neither action touches the source files.

## Next steps

Choose **Next steps** to interpret the After group. With only Before loaded, the advice applies to that group. **Swap** reverses the direction. Exported CSV files include the same guidance even when identical rows are hidden.

In the example, direct verification succeeded despite the empty search. Check adapter selection and multicast access separately from the connection to a known address. Slot 2 also recorded a timeout and a retry. Its 95th percentile (p95) rose from 5 to 7 ms. With only five samples, that change deserves a repeat over a longer interval. The files cannot show whether a lost advertisement and a delayed reply had the same cause.

- An identity mismatch in either group takes priority. Confirm the assignments independently before comparing slots or reconnecting.
- A search may find one endpoint while a second advertisement is withdrawn or lacks IPv4. Check the missing monitor even if the other one responded.
- A successful direct read after retries is different from an uninterrupted connection. Review the retry and reconnect counts and compare observation windows of similar length. With fewer than 20 replies, there is little information about the slowest 5%.
- Missing timing or different Network health modes suppress latency trends. No report can verify that the slots refer to the same physical monitors.

## Compare your own files

1. Choose **Before…** and select up to three JSON files together, one per row below. Choose **After…** for the other period. Start with a matching report type on each side. The first successful file import clears both example groups.
2. Check the two report lists and the network mode. Match the physical slot assignment, observation time and environment independently. The reports omit device identities and may cover different targets or times.
3. Read **Change** as After minus Before. A positive latency change means the later replies took longer. Session counters depend on duration and can restart after reconnecting. An unchanged display can hide changes outside the retained window.
4. Choose **Export CSV…** and a new filename. The export includes unchanged rows, observations and the example label when applicable. It uses fixed labels, counts and timings. It excludes paths, device names, addresses, credentials, port numbers and certificate details.

| File | What the comparison uses |
| --- | --- |
| [Network health](NETWORK-HEALTH.md) | Per-slot session and sample counts, median, 95th percentile, maximum response time, errors, retries, timeouts and detection methods. The response window contains up to 256 samples per slot. Field counts cover retained changes. |
| [LAN details](LAN-DIAGNOSTICS.md) | Last search, candidate counts and the separate direct connection result, including timeouts and identity mismatches. A search and direct connection may concern different monitors. |
| [Services & Security](SERVICE-CHECKS.md) | Availability of proposed ports, temporary HTTPS outcomes and the optional Home Assistant file check. |

**Unknown** means evidence was absent or incomplete. A missing measurement never becomes a zero. **Incompatible** means the two Network health modes differ. Their readings remain visible without calculating a change. Only compare counts from similar observation windows.

Each report must be at most 1 MiB. If a file is malformed, unsupported or repeats a report type in the same selection, the previous comparison stays intact. Keep original files if you need to investigate a specific event. A CSV comparison is a summary and cannot be loaded as a source report.
