# Project discipline and release qualification

The [v2.0.0 coverage matrix](COVERAGE.md) separates simulation, installed software, physical controls, acoustics and external integrations for each model, platform and feature.

This is ADAM Controller’s internal quality standard. A qualification names the **build, environment, feature and evidence** that passed. It carries no ADAM Audio endorsement or third-party certification. Report each scope separately.

[How to run the tests](TESTING.md) · [Detailed case procedures](VALIDATION-v1.0.0.md) · [v1.6.0 example](VALIDATION-v1.6.0.csv) · [Roadmap](ROADMAP.md)

## Working on a change

1. Search for an existing issue. For a release, use one milestone, one issue per independently verifiable change and one release tracker. Link cross-release maintenance to the relevant work without reopening a shipped milestone.
2. Before implementation, record the expected behaviour, affected models and platforms, failure cases, required checks and explicit deferrals. Name the observation that will decide each case. Record numerical tolerances before comparing measurements.
3. Comment when work starts, when it is ready for verification and when a blocker, change in scope or retest affects the outcome. Record the implementation commit, tests, actual observations and remaining limits. Update the guide and results alongside the change.
4. For defects, preserve the original failure and smallest reproduction. Record the cause, fix, regression test and retest build. Keep both results. Retry infrastructure failures with the original failure linked. Investigate intermittent mismatches even after a green rerun.
5. Close a feature only when its stated criteria pass. Keep failures open. Link separately deferred work and state what remains disabled or unverified. Close the release tracker and milestone after checking the published artifacts and accounting for every issue.

Use the [change](../.github/ISSUE_TEMPLATE/change.md) and [release](../.github/ISSUE_TEMPLATE/release.md) templates. For documentation-only work, verify accuracy, links, templates and affected examples. No new product qualification follows from an editorial change.

## Recording a decision

Copy the [blank results sheet](VALIDATION-template.csv) to a versioned file. Start each case at **NOT RUN** and mark its Scope column **Required** or **Deferred** before testing. Give the reason for each deferral. Add feature-specific cases and split rows by build and environment as needed. Preserve historical sheets. Use a commit or a candidate fingerprint when the same version identifies different code. Record source, installed modules and visible application checks separately.

| Result | Meaning |
| --- | --- |
| PASS | The stated observation was obtained and evidence is available. |
| FAIL | The observed result contradicts the criterion. Record expected and actual behaviour. |
| BLOCKED | A prerequisite prevented the check. Name it and identify the next step. |
| INCONCLUSIVE | Evidence is insufficient or unreliable. Record uncertainty and the repeat needed. |
| NOT RUN | No check was performed. Record the reason for any deferral. |

**A scope qualifies only when all its required cases pass.** Report passed, failed, blocked, inconclusive and unrun cases separately. Skips cannot count as passes. An unplanned skip stays unresolved until explained and covered. Exclude an irrelevant case with a written rationale. Never downgrade a failure to a deferral to make a release pass. Reassess affected cases when the candidate changes.

Treat wrong-target writes, uncontrolled gain, loss of recoverable settings, exposed credentials and mismatched release files as release blockers. Hold the affected candidate, record the finding without disclosing private data and verify the fix before qualifying it. When deferring hardware checks, retain existing control safeguards, identify experimental model support and limit release claims to the evidence available.

Record the date, operator or runner, version and commit, OS and architecture, model or simulated profile, configuration, criterion, actual result, evidence and issue or retest. Use public links or non-identifying evidence labels. Keep private captures, local paths, addresses, serials, tokens, device names, user identifiers and recordings out of public reports. Inspect logs, screenshots, commit identity and staged files before publishing.

## Software acceptance criteria

For the [v3.9.0 software milestone](TESTING.md#v390-verification), extend
the one-hour baseline to two hours and 240 keyboard cycles. Trace intervals
over 500 ms by operation. Retain the first failure when retesting a menu,
and exercise 500 pointer selections across the five display scales.
For EQ, verify per-position errors against an independent numerical
reference within 0.01 dB. Withhold scores for missing or incompatible
follow-ups. Decay estimates are checked against generated energy curves.
These tolerances describe the software, with no claim of acoustic accuracy.

Apply the relevant rows to each change. For a software release, exercise the supported workflows together. Run the full regression suite and explain any difference in coverage. Use the current test inventory. Treat past test counts as build-specific evidence.

| Area | Required observation | Evidence |
| --- | --- | --- |
| Offline build | Ruff, full unit suite, CLI version and Demo startup succeed with isolated preferences. No discovery of physical devices, microphone input or playback during synthetic checks. | [Commands](TESTING.md#v150-local-automation), exit codes, totals and skips. Use Windows Sandbox x64 with external networking, microphone, camera and clipboard sharing disabled. Loopback stays available. |
| Target isolation | Preflight every selected member and its limits. No writes, retries, recovery actions or Identify flashes reach an unselected, replaced, unsupported or read-only device. Reject an invalid group before its first write. | [Lab](LAB.md) and [Studio](STUDIO.md) counters, identity changes, two rooms with identical A7V pairs and an independent check of initial and final state. |
| Faults and recovery | Lost acknowledgements never cause blind repeat writes. Detect partial completion and stale data. Preserve external changes and the original recovery target through interruption. Reject damaged imports without replacing valid data. | Save and reopen all eight [fault scenarios](LAB.md) for A4V, A44H, A7V, A77H and A8H. Check [restart and recovery](PRESETS.md) and per-pair undo. |
| Endurance | Complete 50,000 linked half-steps over 50 Demo sessions with bounded history. Run 1,000 group commands across 32 peers. In the fault-free exercise expect 4,000 writes to the four targets, zero elsewhere, no drops and original values restored. | [Demo stress](../tests/stress_demo.py) and [Studio stress](../tests/stress_studiolab.py) logs. Record duration and counts. |
| Interface | Relevant controls respond, stay reachable and retain focus. Static areas remain stable through idle and polling checks. Exercise 100%, 125%, 150% and 200% scaling, long labels, keyboard access and target changes as applicable. | Record viewport, scale, duration, frame count and unexpected changes. Sample idle frames for at least 60 seconds and check traced Python heap growth stays under 1 MiB in the Demo stress test. Report visible interaction and offscreen comparisons separately. |
| Automation | Start with services off and live HTTP and OSC read-only. Check loopback binding, authorization, stale commands, stop, target changes, missing values and readback. Exercise both package modes and simulated MIDI. | [Automation](AUTOMATION.md), [OSC](OSC.md), [Home Assistant](HOME_ASSISTANT.md) and [MIDI](MIDI.md) tests. Templates and simulated messages qualify only the paths exercised. |
| Analysis | Cross-check known signals and reference calculations. Reject clipping, invalid ranges and dropouts. Preserve measurement provenance, warnings and desktop/CLI agreement. Distinguish trim, predictions, relative measurements and calibrated SPL. | [Measurement guide](MEASUREMENTS.md) and [earlier regression cases](VALIDATION-v1.0.0.md). Record inputs, expected values, tolerances, actual errors and limitations. |

The [v3.3.0 qualification plan](TESTING.md#v330-verification) raises the Demo target to 250,000 half-steps and one hour of dashboard sampling across 120 keyboard cycles. Run desktop checks separately at five scales including 175%. Preserve deadline misses and verify cleanup even when a late result succeeds.

## Hardware and interoperability

When hardware is deferred, keep these cases **NOT RUN** for the candidate. Previous [A7V observations](A7V-HARDWARE.md) apply only to the tested combination. Synthetic profiles do not establish physical support. Keep live stereo recall and live group writes disabled pending their own controlled qualification. Sub PRO inspection stays read-only.

- For an authorized live session, use the [hardware plan](VALIDATION-v1.0.0.md). Record aliases, models, firmware, routing and initial state for each side. Preserve independent backups and the settings those backups omit. Confirm upstream mute or disconnection before relevant tests. Treat microphone access, audible playback and gain changes as distinct permissions.
- Stop on a wrong target, unexpected playback, unexplained gain, an ignored stop or uncertain restoration. Keep the source muted while unresolved. Record the incident. Reconnect read-only and compare each speaker independently to its own baseline, including omitted settings. Record **R1 Left** and **R1 Right** separately for affected channels.
- Separate acknowledgement, fresh LAN readback, physical LED observation and acoustic measurement. Record microphone, calibration, gain, position, signal, reference and uncertainty for acoustic claims. Record actual external application versions and hardware for integration claims.

## Release and certification record

| Stage | Decision and evidence |
| --- | --- |
| Candidate | Verify the tested revision, version, release notes, guides, scoped results and unresolved issues. Record any differences between the tested tree and the release commit. No required case may be unresolved. |
| Native builds | Link the [workflow](../.github/workflows/build.yml). Check the complete Windows, macOS and Linux x64 and ARM64 matrix, desktop startup and standalone CLI. Build both Windows installers. Record which architectures actually ran [install and uninstall](../packaging/windows.ps1). |
| Publication | Check the tag and commit, release status, notes and download links. Compare the expected [package inventory](../packaging/release.py) with the manifest, versioned assets, aliases, sizes and SHA-256 list. Distinguish server metadata from files downloaded and hashed locally. |
| Installed release | In an isolated Windows guest, check upgrade from the prior supported release, registration, installed payload against the verified ZIP, startup, CLI parity and focused feature tests. Record the actual package, platform and method. Treat clean install and upgrade as separate observations. |
| Sign-off | Publish the result by scope in the tracker with evidence and remaining limits. A failed post-publication check keeps qualification open. Report the affected downloads, track the remedy and verify the corrected build. Preserve the original evidence. |

The build workflow automates native tests, packaging and upload checks. The release tracker records the additional review, Windows Sandbox exercises, public download verification and any human observations. For v2.0.0, publish a matrix by model, platform and feature with separate columns for simulation, installed software, physical control, acoustic and external integration evidence.

For v4 and later, feature branches run the expensive native matrix through the pull-request event only. Pushes run it on `main`, and manual dispatch remains available. The workflow cancels a superseded PR revision but never cancels a main build. Release publication still requires the existing `Release v…` commit gate after merge. Record the PR revision that passed; a cancelled obsolete revision is not evidence.

**Example sign-off for v1.6.0** · Build `7cbfab7` qualified for the [19 software and packaging checks](VALIDATION-v1.6.0.csv) recorded on 17 December 2026. Eight checks remained unrun, including visible Demo, ARM64 installer execution, physical equipment, restoration, acoustic and external integration cases. See the [release tracker](https://github.com/fantuz/adamaudio-controller/issues/21) for the verification history.
