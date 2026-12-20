# Finding and reconnecting A Series monitors

Open **Connect monitors → LAN details…**. When already connected, use
**Connection → LAN details…**. The window shows the last search and the
last direct connection separately. Opening it lists local IPv4 adapters
without broadcasting, contacting monitors or changing firewall rules.

## Choose an adapter

1. Select **Automatic** for the normal search, or select the computer's
   Ethernet IPv4 address in the adapter chooser. Press **Select**, then
   **Apply**. The choice lasts for this app session.
2. Choose **Find monitors** or **Find via…**. The three-second search listens
   for OCA over UDP using mDNS. **Cancel search** discards pending candidates.
   Editing an address during a search preserves your edit.
3. Reopen **LAN details…** to inspect the result. Changing adapters affects
   the next search. It leaves direct connections and Explorer on their normal
   system routes. A missing selected adapter stops the search.
4. Check each candidate before choosing **Connect read-only**. If discovery
   misses a monitor, enter its known IPv4 address directly. Add a port only
   if different from UDP 49494. Match each model and serial with its cabinet
   privately. Saved positions can reorder a verified pair.

| Observation | What to check |
| --- | --- |
| No OCA advertisement observed | Check the selected network and try a direct connection. Discovery and address-based communication can have different results. |
| Service seen without a usable endpoint | A name appeared but the address or port could not be resolved. Repeat the search. |
| Services withdrawn | The services disappeared during the search. Confirm the devices are still present. |
| Candidates found | Multiple service names can resolve to the same endpoint. A candidate still needs a direct identity check. |
| Service limit reached | The search tracked 256 distinct names. The result may be incomplete. |
| Windows profiles and app rule | The hint covers active profiles and the current executable's inbound UDP rules. Multiple profiles can be active. Missing or unknown is inconclusive. |

The existing Windows first-search helper watches briefly for a new allow rule
after an empty scan and can retry once. Selecting **LAN details…** ends that
wait. The controller never changes Windows access policy. A retry uses the
same adapter. See [discovery follow-up #146](https://github.com/fantuz/adamaudio-controller/issues/146).

## Recover a verified connection

**Connect read-only** starts a new session. The first model query retains
its existing single low-level timeout retry. A failed new connection does
not initiate repeated sessions. Check **LAN details…** for the slot and
stage that failed. Identity checks precede status reads. If saved positions
reverse the pair, the second set of reads follows the reordered slots.

After a successful direct connection, **Reconnect** checks the same
addresses, models and serials in the same order. The verified link is kept
in memory for this session. Editing addresses disables this button until
they match again. Starting a different connection or Demo clears the link.
The first attempt is immediate. Only a timed-out identity or status read
can trigger another attempt, after 5 seconds and then 15 seconds. These are
application limits, not a measured recovery interval for a speaker.

To handle one interruption automatically, connect read-only, open **LAN
details…**, check **Reconnect once** for a read-only poll timeout and
press **Apply**. Return to the visible dashboard and leave editing locked.
This option starts off. An eligible poll timeout waits 5 seconds before
reconnecting and allows one further attempt after 15 seconds. The option
disarms on use, an error, a target change or enabling control. Hidden windows,
pending actions, modal tools and recovery mode prevent automatic reconnection.

**Cancel** interrupts a wait or stops after the active read. Replacement,
address mismatch or invalid data ends recovery. Controls stay locked. No
setting change is replayed. Recheck both sides independently against their
originals before further use. The [identity timeout investigation #147](https://github.com/fantuz/adamaudio-controller/issues/147)
requires physical evidence separate from synthetic retry tests.

## CLI and shareable evidence

Use the same adapter and time window for comparison. Replace the example
address with one from the private interface list.

```sh
adamctl discover --list-interfaces
adamctl discover --interface 192.0.2.45 --diagnostics --json
adamctl discover --interface 192.0.2.45
```

**Keep the first and third outputs private.** Ordinary discovery includes
UDP and read-only TCP candidates. The diagnostics option uses the desktop
UDP search and prints anonymous counts. It does not retry. The CLI executable
may have different Windows rules from the desktop. Exit codes are 0 for
matches, 1 for none and 2 for errors.

**Save report…** creates a new JSON file with the last scan and the last
connection attempt, including per-stage timings in milliseconds. A scan
and a connection may concern different targets. Reports omit addresses,
names, serials, adapter names and raw errors. Review before sharing.

## Offline checks

Use isolated settings and set `QT_QPA_PLATFORM` to `offscreen`. Run
`python -m unittest -v tests.test_lan tests.test_reconnect tests.test_discovery tests.test_searchretry`.
The tests simulate advertisements, adapter loss, cancellation, delayed
resolution, a changed second monitor, timeout exhaustion and recovery
without microphone, playback or physical monitor access.
