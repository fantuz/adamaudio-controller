# Roadmap to v2.0.0

[v2.0.0](https://github.com/fantuz/adamaudio-controller/milestone/7) connects [stereo measurement and planning](MATCH.md), guarded one-pair Demo control, automation, interruption recovery and export through Studio and the CLI. The [coverage matrix](COVERAGE.md) and [release tracker](https://github.com/fantuz/adamaudio-controller/issues/46) record the scope of the integrated tests and the upgrade from v1.9.0.

[v1.9.0](https://github.com/fantuz/adamaudio-controller/milestone/6) adds [keyboard navigation and guidance, plot and timeline optimizations, local installation recovery checks and an offline self-test](READINESS.md). The [release tracker](https://github.com/fantuz/adamaudio-controller/issues/40) separates native builds, Windows x64 repair, simulated controls and deferred hardware. Use the [coverage matrix](READINESS.md#evidence-for-v200) to plan the remaining observations.

[v1.8.0](https://github.com/fantuz/adamaudio-controller/milestone/5) adds [portable Studio projects](PROJECTS.md), guarded scene previews, one-shot Demo timelines and reversible A/B comparisons. [Verification](https://github.com/fantuz/adamaudio-controller/issues/35) covers disarmed reopen, target identity, exact differences, failure rollback and an isolated upgrade. Scheduling, scene transfer and comparison stay in Demo.

[v1.7.0](https://github.com/fantuz/adamaudio-controller/milestone/4) adds the [offline calibration workbench](CALIBRATION.md) and rehearses interrupted stereo recall. [Verification](https://github.com/fantuz/adamaudio-controller/issues/30) covers the simulated references and isolated recovery. Physical paired backup, readback and acoustic tests remain deferred. Live recall stays disabled.

[v1.6.0](https://github.com/fantuz/adamaudio-controller/milestone/3) introduces [Studio](STUDIO.md) for multiple simulated rooms, speaker groups, device status, a 32-device lab, capability profiles and scoped automation. [Release verification](https://github.com/fantuz/adamaudio-controller/issues/21) includes identical-model isolation, fault handling and unselected write counts.

The [v1.5.0 milestone](https://github.com/fantuz/adamaudio-controller/milestone/2) covers [local automation](AUTOMATION.md), [OSC](OSC.md), [Home Assistant](HOME_ASSISTANT.md), [MIDI mappings](MIDI.md) and [release checks](https://github.com/fantuz/adamaudio-controller/issues/13). Live HTTP and OSC access stays read-only. The [previous milestone](https://github.com/fantuz/adamaudio-controller/milestone/1) covered six [offline workflows](OFFLINE.md). The following milestones describe proposed scope.

| Remaining validation | Work | Verification |
| --- | --- | --- |
| Physical and acoustic | Verify individual monitors, independent restoration and room measurements when authorized. | Record device readback separately from observed LEDs and calibrated measurements. |
| Platform and interoperability | Extend [Windows x64 Demo validation](TESTING.md#windows-x64-demo-validation) to other displays and platforms. Check screen reader speech, Windows ARM64 Setup, MIDI hardware and a deployed Home Assistant instance. | Record each environment and result separately. Keep deferred claims open until tested. |

## How to track a change

Use the [project quality standard](QUALITY.md) for acceptance decisions, evidence and release checks. Start with a [change issue](../.github/ISSUE_TEMPLATE/change.md) or a [release tracker](../.github/ISSUE_TEMPLATE/release.md).

1. Check existing issues before opening a new one. Associate each work item with its release and record the acceptance criteria, affected models and test boundary.
2. Post a progress comment when work begins and when implementation is ready for verification. Record blockers and changes of direction where they affect the outcome.
3. Link the implementation commit, tests and observed results. Keep private addresses, serials, recordings and user paths out of the public record.
4. Close an item when its criteria pass. Leave unresolved work open or link a follow-up with its own scope. Record any deferred hardware checks explicitly.
5. Verify the release tag, packages, checksums and public downloads. Add the release link and validation status to the release tracker before closing the milestone.
