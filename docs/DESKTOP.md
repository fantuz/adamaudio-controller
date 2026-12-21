# Desktop navigation and timing

Use Tab and Shift+Tab to move between controls. In the dialogs below, hold Ctrl
and press a number to jump to a field or page. On macOS, use Command. Hover
over a Workbench tab to see the shortcut for your platform. These shortcuts
apply only in the open dialog. Moving focus leaves the current values intact.

| Window | 1 | 2 | 3 | 4 |
| --- | --- | --- | --- | --- |
| Monitor connection | Left or single address | Right address in pair mode | | |
| Preferences | Maximum level | Dim attenuation | Global shortcut keys | |
| Appearance & keys | Lower level key | Raise level key | Mute key | Dim key |
| Calibration workbench | Microphone | Stereo & room | Subwoofer | Recall rehearsal with Demo enabled |

Press F4 on a list with choices, use the arrow keys and press Enter to select
or Escape to cancel. The list can open wider than the field to show long
choices. It shows up to eight rows, or five for monitor addresses. A closed
list ignores wheel changes until it has focus. On short screens the connection
and appearance forms scroll to follow keyboard focus.

The two Preferences level fields have separate accessible names. Each minus
and plus button identifies its target, direction and 0.5 dB step. The
connection address names follow the single or paired setting.

## When a Workbench action takes longer

Stereo imports, subwoofer imports and Demo recall rehearsals show a separate
timing line. It updates once a second while the action is pending. **Still
waiting** appears after eight seconds. Wait for the result before deciding
whether to repeat the action. The timing line does not cancel the task.

| Reading | What it measures |
| --- | --- |
| Queue | Time from requesting the action until a worker starts |
| Work | Time spent doing the local operation on that worker |
| Delivery | Time from the end of worker processing to the window receiving the result |

The three readings are in milliseconds. Check the result message for success
or failure. The readings describe local software and cannot measure speaker
or acoustic latency.

## Repeatable software checks

Run from the repository root with the project's test dependencies. Use
an isolated desktop for the native popup checks described in [Testing](TESTING.md).

```sh
python -m unittest tests.test_desktop_access tests.test_discoverylabui tests.test_workbench
python -m tests.stress_workbench
python -m tests.stress_demo
python -m tests.stress_interface --seconds 3600
```

- The focused tests check keyboard focus, accessible names, popup geometry,
  text clipping, overlap and task timing. Discovery lab reruns the simulation
  and keeps the table intact when the timeline is identical. The test requires
  exact frame equality and zero cell updates on repeat, then changes packet
  loss to check that results still update.
- For [#74](https://github.com/fantuz/adamaudio-controller/issues/74), the
  ordinary A8H rehearsal keeps its eight-second deadline from the click through
  completion on the GUI thread. Set `ADAM_TEST_DIAGNOSTICS=1` to include
  timings on a passing run. The trace separates history open, transaction,
  commit and close from backup and verification. It omits SQL, values and
  paths. The extra stress exercise deliberately holds the first history
  connection for at least 8.15 seconds. It requires that exact deadline
  failure, then checks worker completion and restoration. A separate test adds 1.01 seconds per commit and checks that
  the original eight-second limit still holds. In [the Windows trace](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7901329073),
  database work accounted for most of the delay. Creating a new history
  table and index now shares the first write transaction. Demo stereo
  recall saves both baseline entries together, so a failed save on either
  side leaves neither entry committed. The backup and verification still
  complete before the first edit. Full synchronization stays enabled.
- The Demo exercise runs 250,000 linked half-steps across 50 simulated
  sessions, checks bounded logs and samples idle focus and frames for a
  minute. Retained traced Python heap growth must stay below 1 MiB.
- The hour exercise checks a fixed idle frame and focus, cycles through Tools
  with the keyboard every 30 seconds and records a 100 ms timer heartbeat.
  It reports gaps over 500 ms, the longest interval and traced Python heap
  change and peak. These diagnostics exclude native Qt allocations. A short
  run can check the harness, but only 3,600 seconds covers all 120 cycles.

On short screens, Discovery lab and Services keep the vertical scrollbar visible when content extends below the window. Its appearance stays steady as the window resizes beneath the pointer.

Automated rendering checks cover sampled frames. Record visible interaction,
screen reader experience and physical device checks separately.
