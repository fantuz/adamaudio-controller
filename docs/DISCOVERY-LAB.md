# Discovery lab

In Demo, open **Tools → Diagnostics → Discovery lab**. If the entry is hidden, enable Demo in Options. Disconnect any live session before using this tool. The lab runs in memory. It never enumerates adapters, opens sockets, changes firewall rules or sends settings. No real targets are accepted.

Try **Two monitors**, then change **Adapter** from **Automatic** to **Guest Wi-Fi**. A search restricted to the wrong adapter returns no candidates. A direct read of a saved pair can still work over the original route. Select **Studio Ethernet** to bring back the advertisements.

## Read the timeline

The upper report describes the last search, including the candidate count. The lower result describes a separate direct read of both saved identities. Event times are simulated milliseconds. A successful read leaves the connection read-only.

| Scenario | Expected result with default timing |
| --- | --- |
| Two monitors | Two candidates, then two verified identities and readbacks. |
| Duplicate advertisements | Three service names resolve to two sockets. |
| Late reply after allow | An empty Windows search sees a missing app rule. A new allow rule after 250 ms triggers a single second search. |
| No advertisements or Multicast blocked | No search results. An existing direct address can still work. A block rule gets no automatic retry. |
| Discovery port busy | The search cannot start. The timeline and direct read remain separate. |
| Missing IPv4 address or Service withdrawn | Only one candidate is available. Check the unresolved or withdrawn count. |
| Link drops once | The Right identity times out. After five virtual seconds both identities are checked again. |
| Link stays down | Three failed attempts exhaust waits of five and fifteen seconds. |
| Right monitor replaced | The changed identity stops recovery immediately. Verify the assignment independently before proceeding. |

Adjust **Loss**, **Delay**, **Jitter** and **Seed**. Loss applies independently to each simulated response. Jitter varies the delay in either direction, with a lower bound of zero. A search accepts replies before three seconds. A direct read models a one-second timeout per stage. These are rehearsal parameters. The lab shares endpoint deduplication and the saved-pair retry policy with the controller.

Changes replay automatically. **Replay** repeats the same sequence. **Reset** restores the clear scenario and initial timing. Select a timeline row to inspect an event. For actual discovery and connection troubleshooting see [LAN diagnostics](LAN-DIAGNOSTICS.md). For loopback packet tests see [Virtual speaker lab](LAB.md).
