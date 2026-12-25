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

### Navigate Tools by section

Open **Tools**. Press **F6** to move from Search to Categories, then to
the first available result and back to Search. **Shift+F6** goes in reverse.
Narrow windows skip the hidden categories. When a search has no available
matches, the sequence skips the results. Switching sections preserves the
search text and never runs an action. Press **Ctrl+F** (**Command+F** on macOS)
to select the current search text. The **F1** guide in the main window
includes the section shortcut.

To use the keyboard from search, type **Virtual phone** and press **Enter**.
Focus moves to the first available match. Check the highlight, then press
**Enter** again to open it. This also works with keypad Enter. Some actions,
including **Recall reference**, can change a level immediately on activation.
Holding Enter in search does not activate a result. A blank query or a search
with no available matches leaves focus in the field.

Within the results, use **Up**, **Down**, **Page Up**, **Page Down**, **Home**
or **End**. **Enter** opens the focused tool. **Escape** returns to the
Tools button. The result count includes unavailable matches. The accessible
description gives the available count. Each enabled result exposes its
category and position among available choices, and disabled matches are
marked unavailable. Screen reader speech needs separate verification.

### Dropdowns

Click a field or focus it and press **F4**. Use the arrow keys to move,
**Enter** to select or **Escape** to keep your current choice. In a long
list, **Page Up** and **Page Down** move through the choices. **Home**
and **End** jump to the first and last rows. A closed list ignores wheel
changes until it has focus.

The controller's dropdowns now use the same sizing and keyboard behavior
across Calibration, Studio, diagnostics, automation and preferences. The
list can open wider than its field and overlap it on a short screen to keep
whole rows visible. Most lists show up to eight rows. The connection form
shows five addresses, Discovery lab and Virtual phone show six scenarios,
Studio backups shows six versions, the qualification guide shows ten
checks and the recall table allows twelve rows. Longer lists scroll.
System file pickers and action menus use their own controls.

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
python -m unittest tests.test_choice_inventory tests.test_interface_monitor tests.test_desktop_stability
python -m unittest tests.test_toolswindow tests.test_accessibility
python -m unittest tests.test_desktop_choices tests.test_multieq_popups tests.test_survey_popups tests.test_qualification_popups
python -m unittest tests.test_desktop_access tests.test_discoverylabui tests.test_workbench
python -m tests.stress_workbench
python -m tests.stress_demo
python -m tests.stress_popups
python -m tests.stress_interface --seconds 7200
```

- The source inventory checks for direct Qt dropdown imports outside the
  shared control. Run the popup tests in fresh processes at 100%, 125%,
  150%, 175% and 200% with the application theme. Check native Windows
  and offscreen Qt separately. The common test exercises eight selector
  factories in narrow fields, compares two images per open list, checks
  scrolling at and beyond the eight-row limit and rejects even a one-pixel
  cut on the last row. An empty or disabled list must stay closed.
- The pointer exercise opens the two Multi-position EQ lists and alternates
  between the first and last choices. It checks 100 single-click selections
  at each of five scales in fresh processes. The 500 selections check the
  selected value, popup closure, focus and simulated preview. Use offscreen
  Qt by default, or set `QT_QPA_PLATFORM=windows` on an isolated, active
  Windows desktop at 100% system scaling. The test verifies each effective
  scale. `--per-scale 4` runs a short rehearsal.
- After [the Intel macOS observation](https://github.com/fantuz/adamaudio-controller/issues/191#issuecomment-8057967383),
  the pointer test waits for exposure, moves to the intended row and
  rechecks its bounds before clicking. It records the platform, scale,
  click point, row bounds, popup visibility, focus, highlighted row and
  selected value on a missed click. One failed click fails the test.
  A deliberate missed-click fixture checks the diagnostics. The original
  cause remains unconfirmed.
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
- The two-hour Demo exercise checks a fixed idle frame and focus, cycles
  through Tools with the section, paging and boundary keys every 30 seconds
  and records a 100 ms timer heartbeat. All 240 cycles must complete.
  Retained traced Python heap growth must stay below 1 MiB. The report
  includes the peak and excludes native Qt allocations.
- Each interval over 500 ms includes elapsed milliseconds in the idle loop,
  opening Tools, navigating, closing, printing progress or checking the
  dashboard. The phase times account for operations that ended before
  the next timer fired. They include any time the operating system held
  the process and cannot establish the cause of a gap. The longest gap
  includes the final partial interval. The median, 95th and 99th percentiles
  use completed ticks only, rounded to milliseconds with a final bin above
  500 ms. A synthetic 640 ms delay checks the attribution separately.
- A parent process requires both a completion marker and a clean exit from
  the Demo exercise. Unhandled callback or thread exceptions, an early
  exit, a crash during shutdown, or exceeding the requested duration by
  60 seconds fails the check. The monitor tests simulate error exits and
  timeouts without deliberately crashing Python.

On short screens, Discovery lab and Services keep the vertical scrollbar visible when content extends below the window. Its appearance stays steady as the window resizes beneath the pointer.

Automated rendering checks cover sampled frames. Record visible interaction,
screen reader experience and physical device checks separately.
