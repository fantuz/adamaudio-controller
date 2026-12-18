# Contributing to ADAM Controller

Start with the [engineering agreement](docs/development-practices.md) for safe
monitor control, measurement provenance and recoverable changes. Coding agents
also read [AGENTS.md](AGENTS.md).

Start in Demo on loopback. Treat microphone access, playback and speaker writes as
independent permissions. Re-read the exact target after a lost acknowledgement.

Use [project discipline](docs/QUALITY.md) and the [coverage
matrix](docs/COVERAGE.md). Keep a simulated rehearsal distinct from visible
interaction, hardware readback and acoustic results.

Use a branch targeting `main`. Run the focused [project
checks](docs/development-practices.md#checks-for-this-project) and fill in the
[pull request template](.github/pull_request_template.md). Give the exact
revision, relevant tests, results and unverified cases. Keep sensitive material
private.
