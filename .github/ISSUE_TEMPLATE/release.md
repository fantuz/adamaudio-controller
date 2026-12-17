---
name: Release qualification
about: Track the candidate, publication and verified downloads for a milestone
title: "Validate and publish ADAM Controller v"
---

## Candidate and scope

Give the version, commit or candidate fingerprint, milestone and feature issues. Copy the [blank sheet](https://github.com/fantuz/adamaudio-controller/blob/main/docs/VALIDATION-template.csv) and record required scopes, supported combinations and explicit deferrals before testing. Use the [project criteria](https://github.com/fantuz/adamaudio-controller/blob/main/docs/QUALITY.md).

## Before publication

- [ ] Link feature results, failures, fixes and retests. Explain changes since the tested candidate.
- [ ] Verify Windows Sandbox isolation, lint, full suite, startup, CLI version, fault plans, endurance, target isolation and relevant integrations.
- [ ] Record UI scale, focus, duration and frame checks separately from human observations.
- [ ] Update guides, validation sheet and release notes. Check private data and commit identity.
- [ ] Check the complete native workflow matrix, packages and both Windows installer builds. Identify install and uninstall coverage by architecture.

## After publication

- [ ] Verify the public tag, commit, release status, download links, package inventory, aliases, manifest and SHA-256 values. Name the files independently downloaded and hashed.
- [ ] Check the isolated Windows upgrade, installed versions and files, startup, CLI parity and focused packaged tests.
- [ ] Link the published release, qualification record, limitations and remaining issues before closing the tracker and milestone.

## Qualification record

Repeat a row for each scope and environment. Record PASS, FAIL, BLOCKED, INCONCLUSIVE or NOT RUN. A checked box alone is insufficient evidence.

| Build and date | Scope and platform | Required or deferred | Criterion | Observation and outcome | Evidence or follow-up |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

List any intentionally disabled features. State which scopes qualified and which still lack evidence.
