# Roadmap to v2.0.0

The [v1.4.0 milestone](https://github.com/fantuz/adamaudio-controller/milestone/1) tracks the six [offline workflows](OFFLINE.md), testing and publication. The following milestones describe proposed scope. Validation on physical devices is tracked separately from simulation.

| Milestone | Next work | Verification |
| --- | --- | --- |
| v1.5.0 | Local automation, OSC and Home Assistant integration, and MIDI mapping | Start with a local read-only status interface and simulated controls. Test access boundaries, stale data, rate limits and disconnects. |
| v1.6.0 | Multiple rooms, speaker groups and additional model profiles | Model independent rooms in the lab. Prove that a group operation cannot affect an unselected pair. |
| v1.7.0 | Stereo recall and acoustic calibration on real equipment | Keep live stereo recall disabled until paired backup, interrupted operations and readback have passed controlled hardware tests. Compare microphone results against independent references. |
| v2.0.0 | Integrate control, planning, measurements, recovery and automation | Verify upgrade paths, repeatable end-to-end workflows and supported platforms. Publish a matrix distinguishing physical checks from synthetic coverage. |

## How to track a change

1. Check existing issues before opening a new one. Associate each work item with its release and record the acceptance criteria, affected models and test boundary.
2. Post a progress comment when work begins and when implementation is ready for verification. Record blockers and changes of direction where they affect the outcome.
3. Link the implementation commit, tests and observed results. Keep private addresses, serials, recordings and user paths out of the public record.
4. Close an item when its criteria pass. Leave unresolved work open or link a follow-up with its own scope. Record any deferred hardware checks explicitly.
5. Verify the release tag, packages, checksums and public downloads. Add the release link and validation status to the release tracker before closing the milestone.
