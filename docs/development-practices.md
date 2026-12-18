# ADAM Controller engineering practices

This agreement applies to contributors, maintainers and coding agents. Use it for
planning and review. Record any exception, its reason, the risk and how to verify
the alternative in the PR.

## Project profile

ADAM Controller is an independent desktop remote for one ADAM Audio
A Series monitor or a stereo pair. Ethernet carries control and diagnostics.
The interface supplies audio over XLR or RCA. The [quality standard](QUALITY.md)
governs qualification. Read the [roadmap](ROADMAP.md), [coverage matrix](COVERAGE.md)
and relevant [test procedures](TESTING.md) before setting acceptance criteria.

- Start in Demo with synthetic data, isolated preferences and loopback.
  Keep live connections read-only until explicitly enabled. Leave local
  automation off by default. Preserve live HTTP and OSC read-only access,
  Sub PRO inspection only and the restrictions on live stereo recall and
  group writes.
- Before any write, validate every target, its identity, capabilities, fresh
  state and limits. Test a second room with an identical pair. Reject stale,
  replaced or mixed targets before the first write. On lost acknowledgement,
  re-read each side independently. Never retry blindly or overwrite an
  intervening adjustment during recovery.
- Keep [stereo matching](MATCH.md) confined to one simulated pair.
  In [planning](../adamcontroller/matchplan.py), preserve measurement
  provenance and separate the predicted change from any measured follow-up.
  Only reduce the louder side. Reject clipping, incompatible sources and
  out-of-range trims. In [rehearsal](../adamcontroller/matchcycle.py), interrupt
  after mute, verify restoration and compare the other pairs' settings and
  histories. Reopening a project must leave its cues disarmed.
- Treat speaker writes, microphone capture and audible playback as separate
  permissions. For an authorized bench test, mute or disconnect the source
  and preserve independent baselines. Stop on unexpected gain, playback,
  wrong-target activity or uncertain recovery. Stay muted and verify each side
  read-only against its own baseline, including settings omitted by backups.

## Checks for this project

Use an isolated Python 3.12 environment with [runtime packages](../requirements.txt)
and Ruff. For headless tests set `QT_QPA_PLATFORM` to `offscreen` and use
the Linux Qt dependencies and Xvfb setup in [CI](../.github/workflows/build.yml).
From the repository root, these checks cover stereo planning, recovery,
Qt interaction and Demo startup.

```sh
python -m ruff check .
python -m unittest discover -s tests -p "test_match*.py" -v
python run.py --smoke-test
```

For target selection or concurrency, run `python -m tests.stress_studiolab`.
Check 1,000 commands across 32 peers, 4,000 writes confined to four targets,
zero drops and exact restoration. Record duration. CI exercises the offline
suite, desktop and standalone CLI on Windows, macOS and Linux x64 and ARM64.
Building both Windows installers leaves execution coverage to verify separately.

## Evidence and delivery

Use the [release tracker template](../.github/ISSUE_TEMPLATE/release.md)
and a fresh copy of the [results sheet](VALIDATION-template.csv).
Set required scopes and numerical tolerances first. Keep deferred checks
**NOT RUN**, preserve failures beside retests and separate offscreen,
visible, installed, physical readback and acoustic results.

Reserve a `Release v` subject on main for authorized publication. Verify the
tag, public assets, aliases and checksums. Record which downloads were hashed
locally. In Windows Sandbox disable external networking, microphone, camera
and clipboard sharing. Test clean install and upgrade separately, including
project preservation, recovery after damage and CLI parity.

## From a request to a review

1. Check the existing issue, open PRs, local changes and current `main`.
   Name the affected boundary, expected result and recovery plan. Protect
   unfinished edits. Reproduce a defect with the smallest shareable fixture
   and keep a regression that fails on the previous behavior.
2. Use one focused branch and PR per requested change in this repository.
   Keep an integrated request in reviewable commits. Reuse an existing PR
   when asked. Preserve history and never push directly to `main`.
3. Run the focused tests, relevant lint and `git diff --check`. When remote
   work is authorized, commit and push the first coherent tested change
   and open a draft PR. Save the branch, URL and exact head SHA. If blocked,
   retain a local patch or bundle and explain what prevented the push.
4. Keep related issues current within the agreed scope. Record what is fixed,
   outstanding criteria and a follow-up owner or issue. Close only after
   merge and verified acceptance, with authorization. Keep a partial fix open
   or link the explicitly agreed narrower follow-up.

## Safe changes and useful measurements

- Arrange private reporting with the maintainer. Keep unresolved exploit details,
  reproductions, credentials, private inputs and identifying logs out of
  public reports. Use synthetic or approved fixtures, record provenance
   and review license terms before redistribution. Add a boundary regression
   for security fixes and keep sensitive reproductions private.
- Bound individual inputs and total queued or concurrent work. Reserve
  capacity before allocating. Test the limit and one over, a timeout,
  cancellation and failure. Confirm resources return to baseline, including
  workers, file handles, temporary files and reservations.
- Compare a retained release or commit on the same fixture, toolchain and
  hardware. Record workload, duration, warm-up, median and tail or range,
  failures and correctness alongside speed. Use small local probes and
  reproducible CI runs for broad comparisons. Retain sanitized raw results.
- Keep user-facing defaults, examples, errors, recovery and support claims
  aligned with the behavior. For interface changes check keyboard access,
  narrow layouts and unavailable or stale state.

## Review and release gates

- Use GitHub Actions for the broader matrix. Check that each required job
  covers the current head or its current proposed merge with the target.
  After a branch update, recheck the revision, results and review threads.
  Require passing results before merge. Explain missing, skipped or blocked
  checks. Diagnose failures before retrying only affected jobs. Keep the
  original failure and the retest. Batch related changes before expensive
  platform builds, especially on scarce macOS runners.
- For guidance-only edits, check links, examples, entry points and the PR
  template. The [guidance check](../.github/workflows/practice-links.yml)
  checks those files for structure and local references. Reviewers verify
  the substance. An editorial change grants no new product qualification.
- Review the complete diff against the current base. Resolve unexpected
  deletions, dependency changes and conflicts. Preserve both histories
  when supported. After an authorized merge compare the landed tree and
  intended changes against the reviewed revision and any intervening work.
- Merge, version, tag and publish only within the request and after the
  applicable gates pass. Check automatic release triggers first. Use
  least-privilege jobs and immutable action revisions. Tie verified artifacts
  to the tag commit, check published hashes and install or upgrade on the
  claimed targets. Preserve existing published bytes and report gaps.

## Evidence to leave behind

Record the tested SHA, environment, command or fixture, expected result,
actual result and remaining limits. Distinguish review, automated tests,
replay, packaged execution and real operation. A sustained-load claim
needs a duration, workload and failure criteria. Mark unrun checks
**NOT RUN** with a reason. Link the issue, CI result or sanitized record.

### Example acceptance test

Interrupt a Demo pair after mute. Record the saved values and verified restoration
for each side, any unexpected write to another pair and what still needs a
physical bench.
