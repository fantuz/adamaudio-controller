# Roadmap to v2.0.0

The [v1.5.0 milestone](https://github.com/fantuz/adamaudio-controller/milestone/2) covers [local automation](AUTOMATION.md), [OSC](OSC.md), [Home Assistant](HOME_ASSISTANT.md), [MIDI mappings](MIDI.md) and [release checks](https://github.com/fantuz/adamaudio-controller/issues/13). Live HTTP and OSC access stays read-only. The [previous milestone](https://github.com/fantuz/adamaudio-controller/milestone/1) covered six [offline workflows](OFFLINE.md). The following milestones describe proposed scope.

| Milestone | Next work | Verification |
| --- | --- | --- |
| v1.6.0 | Multiple rooms, speaker groups and additional model profiles | Model independent rooms in the lab. Prove that a group operation cannot affect an unselected pair. |
| v1.7.0 | Stereo recall and acoustic calibration on real equipment | Keep live stereo recall disabled until paired backup, interrupted operations and readback have passed controlled hardware tests. Compare microphone results against independent references. |
| v2.0.0 | Integrate control, planning, measurements, recovery and automation | Verify upgrade paths, repeatable end-to-end workflows and supported platforms. Publish a matrix distinguishing physical checks from synthetic coverage. |

## How to track a change

1. Check existing issues before opening a new one. Associate each work item with its release and record the acceptance criteria, affected models and test boundary.
2. Post a progress comment when work begins and when implementation is ready for verification. Record blockers and changes of direction where they affect the outcome.
3. Link the implementation commit, tests and observed results. Keep private addresses, serials, recordings and user paths out of the public record.
4. Close an item when its criteria pass. Leave unresolved work open or link a follow-up with its own scope. Record any deferred hardware checks explicitly.
5. Verify the release tag, packages, checksums and public downloads. Add the release link and validation status to the release tracker before closing the milestone.
