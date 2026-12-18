# v2.0.0 coverage by model, platform and feature

**[v2.0.0 at f869834](https://github.com/fantuz/adamaudio-controller/commit/f86983472c8f1dd5587e2ed722682a1c6165f2f7) passed 25 checks.** The 24 release checks and the [Windows x64 Demo follow-up](TESTING.md#windows-x64-demo-validation) are recorded in the [results sheet](VALIDATION-v2.0.0.csv). The user confirmed normal operation without visible flicker on the A7V profile. Eight checks remain **NOT RUN**, including screen reader speech, now tracked separately from visible interaction. Simulation cannot establish physical compatibility.

## Models

| Model | Simulation | Installed software | Physical control | Acoustic evidence | External integration |
| --- | --- | --- | --- | --- | --- |
| A4V | Reference, limits and eight faults | Both Windows x64 CLIs, complete and interrupted match | Experimental, deferred | Deferred | Simulated queue only |
| A44H | Reference, limits and eight faults | Both Windows x64 CLIs, complete and interrupted match | Experimental, deferred | Deferred | Simulated queue only |
| A7V | Two independent pairs, eight faults, rehearsal and undo | Visible Windows x64 Demo validated, GUI modules, both CLIs and project upgrade | [Prior observations](A7V-HARDWARE.md), deferred for v2.0.0 | Deferred | Loopback and simulated queue |
| A77H | Reference, limits and eight faults | Both Windows x64 CLIs, complete and interrupted match | Experimental, deferred | Deferred | Simulated queue only |
| A8H | Reference, limits and eight faults | Both Windows x64 CLIs, complete and interrupted match | Experimental, deferred | Deferred | Simulated queue only |
| Sub8 PRO | Read-only AES70 and target exclusion | Self-test boundary and rejected control profile | Read-only, deferred | Deferred | Deferred |
| Sub10 PRO | Read-only AES70 and target exclusion | Self-test boundary | Read-only, deferred | Deferred | Deferred |
| Other or conflicting identity | No model-specific writes | No dedicated profile | Unsupported | Deferred | Deferred |

## Platforms

The native jobs use packaged entry points. Only Windows x64 has a dedicated Setup execution and saved-data upgrade exercise. A package build alone cannot confirm visible desktop behaviour, assistive speech or physical compatibility.

| Platform | Simulation | Installed or packaged software | Physical control | Acoustics | External integration |
| --- | --- | --- | --- | --- | --- |
| Windows x64 | Full suite, four display scales, endurance, 32 peers | Clean setup and uninstall, v1.8.0 upgrade and visible Demo, v1.9.0 upgrade in Windows Sandbox, repair, installed modules and both CLIs | Deferred | Deferred | Local HTTP, OSC, synthetic MIDI and Home Assistant templates |
| Windows ARM64 | Native suite | Desktop startup, file inventory, bundled and standalone CLI, Setup build only | Deferred | Deferred | Simulations and loopback |
| Linux x64 | Native suite | Desktop startup, file inventory, bundled and standalone CLI | Deferred | Deferred | Simulations and loopback |
| Linux ARM64 | Native suite | Desktop startup, file inventory, bundled and standalone CLI | Deferred | Deferred | Simulations and loopback |
| macOS Intel | Native suite | Packaged startup and standalone CLI | Deferred | Deferred | Simulations and loopback |
| macOS Apple silicon | Native suite | Packaged startup and standalone CLI | Deferred | Deferred | Simulations and loopback |

## Features and limits

| Feature | Simulation | Installed software | Physical control | Acoustics | External integration |
| --- | --- | --- | --- | --- | --- |
| [Stereo matching](MATCH.md) | Reference, exported traces, saved sessions, follow-up and three bands | Desktop and CLI reports, two scenes | Demo transfer only | Predicted residual and supplied follow-up kept separate | Local files |
| [Studio](STUDIO.md) and [projects](PROJECTS.md) | Single-pair identity, group guards, undo, stopped reopen | v1.9.0 workspace and project, match export and reload | Live group writes disabled | Deferred | Services stop on Match entry |
| [Automation](AUTOMATION.md) | Queue expiry, mute readback, rollback, stale and wrong target | Complete and interrupted CLI workflows | Live services read-only | No playback | No external Home Assistant deployment or physical MIDI input |
| [Recovery](READINESS.md) | Missing, changed and unreadable file cases | Same-version Setup repair on Windows x64 | Live stereo preset recall disabled | Deferred | Local files only |
| [Controller and measurements](CALIBRATION.md) | Protocol and calibration fixtures | Demo startup and offline analysis | Both A7V restore checks deferred | Mic, playback and calibrated SPL untested | No device discovery during tests |

This is the project’s [internal quality record](QUALITY.md). It carries no manufacturer endorsement or independent certification. Retain separate baselines and obtain authorization before any [hardware checks](VALIDATION-v1.0.0.md).
