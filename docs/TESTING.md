# ADAM Controller verification guide

Use the [quality standard](QUALITY.md) to choose the required cases and the [blank results sheet](VALIDATION-template.csv) to record a decision for each scope. Keep the original failures alongside the results of any retests.

## v4.2.6 Windows upgrade cleanup and native cold start

[Milestone 36](https://github.com/fantuz/adamaudio-controller/milestone/36) ·
[Cleanup #246](https://github.com/fantuz/adamaudio-controller/issues/246) ·
[Native cold start #249](https://github.com/fantuz/adamaudio-controller/issues/249) ·
[Windows ARM64 acceptance #250](https://github.com/fantuz/adamaudio-controller/issues/250) ·
[Release tracker #247](https://github.com/fantuz/adamaudio-controller/issues/247) ·
[Retained v4.2.5 tracker #242](https://github.com/fantuz/adamaudio-controller/issues/242) ·
[Qualification results](VALIDATION-v4.2.6.csv)

Preserve immutable tag `v4.2.5`, exact release commit
`7ebdac4dd2fa2a5dea9b6104b3f92583859e526a` and its complete private draft.
Do not rewrite, retag, relabel or publish v4.2.5. Retain exact-main run
53080100962 attempt 2, protected run 53085430266 and its two exact
`phase=complete predicate=passed count=33 cleanup=completed` receipts. The
private complete draft contains 34 assets, 16 manifest records and 33 checksum
lines; both native records are Accepted and stapled. This evidence remains
private historical input, not permission to publish v4.2.5.

### Retained Windows failure and control

Keep the two v4.2.5 Sandbox sessions as separate results:

- **Clean-install control — PASS.** A fresh network-disabled Sandbox passed
  28/28 checks. Six staged asset hashes agreed, all 375 portable files matched
  byte-for-byte, uninstall completed in 528 ms and an unrelated setting was
  preserved.
- **Public v3.9.1 upgrade — FAIL.** A separate fresh Sandbox passed 19 checks
  through registration, Demo preservation, startup, bundled and standalone CLI
  models/self-test and `verify-install` (`checked=374`). Exact payload
  comparison then found 27 obsolete v3.9.1-only x64 runtime paths. Failure
  cleanup completed.

Do not convert the clean PASS into an upgrade PASS. The local main-PC clean
installation is additional clean-path evidence only. User-created
`adam_controller.yaml` and `recorder.html` are outside the v3.9.1 and v4.2.5
installer inventories; preserve them as user data rather than reporting them
as product residue.

### Exact predecessor boundary

The public v3.9.1 release source is exact commit
`b021823e04c5931d33a347e4defe899075311f97`. Cleanup has exactly two reviewed
architecture manifests:

| Setup architecture | Obsolete paths | Public-v3.9.1 installation-manifest SHA-256 |
| --- | ---: | --- |
| x64 (`x86_64`) | 27 | `7f12b53467ef73cec3942f19efe5ede768a1ae02a4246e73a0de9fbd58bc02cc` |
| ARM64 | 26 | `96fc882acf9696ee170f46d779c6b7edb899e2abe6bc6849f4301ae6c2eea3eb` |

Every obsolete path is under `_internal/`, with exact size and SHA-256 in the
reviewed architecture file. They comprise obsolete NumPy 2.5.5 metadata and
licence files, the old architecture-specific OpenBLAS payload and, only on
x64, `api-ms-win-crt-private-l1-1-0.dll`.

Before removing any target, require all of the following:

1. Windows uninstall registration reports exactly version `3.9.1` for ADAM
   Controller and resolves to the expected canonical install root.
2. The running Setup architecture matches the selected predecessor manifest.
3. The registered uninstaller identity, exact predecessor inventory and every
   obsolete target's expected SHA-256 agree with the reviewed data.
4. The root, parents and targets are ordinary in-root paths, not reparse points,
   links, substitutions or paths that escape through canonicalization.
5. Every required target exists exactly as reviewed. Missing, altered, damaged
   or unexpected state aborts the upgrade before the first delete.

Do not use wildcards, discover candidates by pattern, run the old executable or
continue after a failed preflight. The deletion phase may address only the
prevalidated manifest entries. A negative test must snapshot the complete
target set first, induce one failure and prove that every target byte remains
after rejection.

### Focused and packaged checks

Run the focused source suite named by issue #246 before the complete regression.
Cover both manifests, version and architecture selection, registration and
uninstaller mismatches, canonical-root rejection, missing and changed targets,
wrong hashes, files outside the install root, reparse points and a simulated
failure on the first and last manifest entries. Prove that clean installs,
same-version repair and v4.2.5 upgrades cannot select the v3.9.1 cleanup path.

Repeat the same safety cases against the packaged Setup helper or an equivalent
frozen boundary. Preserve the first failure and the corrected retest in
[the v4.2.6 results sheet](VALIDATION-v4.2.6.csv). Then run lint, documentation
links, the complete offline suite, packaged startup, both CLIs, installer repair
and uninstall diagnostics. Record actual counts only after each run; an unrun
case remains **NOT RUN**.

Exact-head run 53184419755 attempt 4 is retained as a separate failure: the
packaged Intel `adamctl` did not finish its first `hello` inside the former
five-second universal deadline. Test the repaired bridge with a delayed valid
first response, a silent established request and a fresh retry. The first valid
response in a session has at most 15 seconds; later requests retain five
seconds. An explicit shorter deadline must still win. Timeout, cancellation and
stop must terminate the helper, reset the session and never replay a request.
Repeat the real packaged-helper integration on Intel and Apple silicon without
a workflow retry, skip or larger job-level allowance masking the result.

### Isolated Windows acceptance

Use fresh Windows Sandbox instances with external networking and input
redirection disabled. Stage exact hashes before starting each case.

1. **Clean v4.2.6 x64.** Install with Demo off, check registration, exact
   payload, startup, models, self-test and `verify-install`; repair, uninstall
   and prove immediate residue absent while an unrelated sentinel remains.
2. **Public v3.9.1 x64 → v4.2.6.** Install the unchanged public v3.9.1 asset,
   create deterministic Demo and unrelated-preference sentinels plus
   `adam_controller.yaml` and `recorder.html` exports, then upgrade. Require all
   27 reviewed obsolete paths absent, the exact v4.2.6 payload present, both
   exports byte-identical, preferences preserved, startup/CLI/integrity checks
   passing, and uninstall clean.
3. **Public v3.9.1 ARM64 → v4.2.6.** On native Windows ARM64, repeat the same
   procedure against the 26-path ARM64 manifest. A Setup build or x64 emulation
   is not execution evidence. The hosted `windows-11-arm` job must download the
   exact same-run installer artifact from the x64 build job and run it without
   rebuilding or uploading another copy. Pin the public predecessor Setup to
   SHA-256
   `b43803f13a49f8d3a7460a5ce6828edcf2b0c25cdf36110cacb7bd0cec57e713`.
4. **v4.2.5 → v4.2.6.** Upgrade the exact private v4.2.5 Windows candidate and
   prove the v3.9.1 cleanup path was not entered. Require payload, Demo,
   preferences, exports, startup, CLIs, repair and uninstall to pass.
5. **Fail before delete.** In an isolated copy of each predecessor layout,
   alter one gated identity or target at a time. Require a clear refusal and a
   byte-for-byte unchanged target snapshot after every rejection.

Never add a preserved export to the installer payload comparison. Record it in
the export-preservation case. A successful x64 case does not pass ARM64.

### v4.2.6 qualification results

Exact software parent `e0a821a1ce47ca24029c6ee6273963fa67860fbf` passed
exact-head run 53200132102 attempt 2 on all six hosted platforms. Both Windows
installers were built in the x64 job; native x64 and ARM64 acceptance consumed
the same artifact. The ARM64 job did not rebuild or upload a second copy. The
first Intel attempt stopped before product tests because its runner image could
not load a TLS library. Retain that **BLOCKED** result beside the successful
failed-job-only retry.

Reviewed final head `e8d98a05037609f62044757b169062f5da850352` passed its
own exact-head run 53256416190 attempt 2 on all six platforms, both installer
builds and native Windows ARM64 acceptance. Its first Intel attempt stopped at
runner-image TLS preflight before product tests and remains a separate
**BLOCKED** result. PR #248 landed as exact release commit
`0756008d2ce5e3ebe123065730e8fa94c9543f4b`; exact-main run 53262461434
attempt 2 repeated the full matrix and staged the standard private draft.

Fresh hash-bound Windows Sandbox package runs produced these qualifying
results:

- clean v4.2.6 passed 15/15 checks, same-version repair, exact 377-file payload,
  uninstall and unrelated-preference preservation;
- public v3.9.1 passed 21/21 checks through removal of all 27 reviewed paths,
  payload, Demo/preferences/exports, repair and uninstall;
- private v4.2.5 passed 20/20 checks without entering public-v3.9.1 cleanup,
  preserving Demo, preferences, two exports and the deletion marker; and
- damaged-predecessor and junction-linked cases each passed 11/11 checks,
  returned exit 7 before deletion and kept all 27 snapshots byte-identical.

Every qualifying guest bound its exact WSB, launcher, guest and inputs; disabled
networking, audio/video input, clipboard, printers and vGPU; stopped Windows
Audio; and observed zero non-loopback IPv4 and IPv6 addresses. Keep the earlier
unbound runs **INCONCLUSIVE**, two initialization-only attempts **BLOCKED** and
the first bound no-output launch **BLOCKED**. Their unchanged retries do not
erase those records.

The first source guest stopped on a null Windows PowerShell `ExitCode` before
product tests. The repaired direct process wrapper passed PowerShell 5 and 7
regressions. A second guest reported 1,800 total cases: 1,759 executed without
failure and 41 tool-dependent skips. It correctly rejected a zero-skip
expectation imported from the tool-rich hosted runner. A distinct
reference-only guest then recorded those 41 Windows-Sandbox tool skips (29
Bash, 12 PowerShell 7) and explicitly reported `NOT_AN_ACCEPTANCE_PASS`.
Independent review bound that inventory to the exact candidate.

The fresh acceptance passed Ruff. Of the 1,800-test inventory, 1,759 executed
with zero failures, errors, unexpected successes or expected failures; all 41
tool-dependent skips matched the reviewed inventory. Exact-head hosted Windows
ran all 1,800 with no skip. Demo smoke, CLI 4.2.6, Home Assistant templates,
32-peer Studio stress and 250,000 linked Demo half-steps also passed.
The 60.2-second core idle/focus observation grew traced heap by 5,912 B, below
1 MiB. Separate offscreen gates passed 500/500 pointer selections at 100%,
125%, 150%, 175% and 200% plus four short scale/focus runs. The uninterrupted
7,200.3-second 100% observation completed 240 keyboard cycles, 7,085 stable
frame/focus samples and 72,003 heartbeat ticks, with zero gaps over 500 ms,
longest 157 ms and p50/p95/p99 94/110/110 ms. Traced heap grew 183,799 B and
peaked at 249,319 B. No runtime Python or child process survived completion.
These results do not establish visible native PySide behavior, deployed Home
Assistant, physical MIDI or other external automation; those remain **NOT
RUN**.

### Release gates

Issue #246 may close only after the exact implementation and fail-before-delete
checks pass for both manifests. Under issue #247, publication additionally
requires:

- independent complete-diff review, exact-head CI and all six hosted platforms;
- the bounded native-helper cold-start, established timeout, cancellation and
  packaged-helper integration checks on both hosted Mac architectures;
- both Windows installers, hosted native x64/ARM64 acceptance and the isolated
  x64 acceptance cases above;
- a release commit on `main` with exact-main CI and private standard-draft
  verification;
- a fresh immutable v4.2.6 tag, protected Intel and Apple-silicon completion at
  `phase=complete predicate=passed count=33 cleanup=completed`, and independent
  verification of the complete 34-asset private draft; and
- physical Intel macOS 15 Gatekeeper, visible SwiftUI Preview, accessibility,
  recovery and stapling acceptance before unchanged verified bytes are made
  public and independently downloaded again.

The complete-diff/exact-head, native-helper, Windows-acceptance and
exact-main/private-standard-draft gates are complete. Independent verification
matched the 30-asset standard private draft, immutable tag and the complete
34-asset draft assembled by protected run 53268139207; both native records are
Accepted and stapled. Both protected receipt-report steps passed, but supported
Actions, REST and GraphQL metadata expose no Summary text. Human inspection of
the authenticated run Summary also showed no job-summary cards. Exact displayed
confirmation of `phase=complete predicate=passed count=33 cleanup=completed`
for each job is
therefore **INCONCLUSIVE** because it was unavailable in the inspected GitHub
Summary. Physical Intel macOS 15 acceptance and public download verification
remain **NOT RUN**.

Do not infer v4.2.6 results from retained v4.2.5 evidence. Hardware, A7V or
subwoofer LAN, physical phone, microphone, playback and acoustic checks remain
**NOT RUN**.

## v4.2.5 reviewed native input

[Milestone 35](https://github.com/fantuz/adamaudio-controller/milestone/35) ·
[Repair #241](https://github.com/fantuz/adamaudio-controller/issues/241) ·
[Release tracker #242](https://github.com/fantuz/adamaudio-controller/issues/242) ·
[Retained v4.2.4 tracker #239](https://github.com/fantuz/adamaudio-controller/issues/239) ·
[Candidate results](VALIDATION-v4.2.5.csv) · [Design](NATIVE-MACOS.md)

Preserve immutable tag `v4.2.4`, exact release commit
`6119e7c7a7443200db331eb007167f549f452ef8`, the private unpublished 30-asset
draft and protected run 53021064766. Record exact-tag preflight as **PASS**,
both protected architectures as **FAIL** at
`phase=input_receipt predicate=failed count=28 cleanup=completed`, signed
artifact upload and final assembly as **NOT RUN**, and the draft as
unpublished. Do not retry, rewrite, retag or publish v4.2.4. Do not open a
protected log or artifact.

The two ordinary, non-secret reviewed inputs from exact-main run 53012918714
reproduce both failure cases. Each real `ditto --keepParent` ZIP contains an
explicit `ADAM Controller Swift Preview.app/` directory that the old extractor
rejects before layout validation. Each receipt also contains executable and
helper hashes captured before ad-hoc signing, while its ZIP contains the
changed post-sign bytes. Keep the ordinary artifact names, sizes and sanitized
hash comparison as evidence, then remove temporary downloads. This is package
provenance evidence, not a protected credential result.

Run the focused regression first:

```sh
python -m unittest -v tests.test_macos_native tests.test_macos_notarization
python -m unittest -v tests.test_apple_keychain_native tests.test_apple_signing_diagnostic
python -m unittest -v tests.test_ci_policy tests.test_release
python -m ruff check .
```

The ZIP allowlist must accept the app-root member only when it has the exact
expected name and is a directory. A root regular file, symbolic link,
duplicate, traversal, alternate root or unexpected child must still fail.
Retain entry-count, per-file, total-size, bundle-layout and executable-mode
bounds. Exercise the same shape emitted by the production `ditto` command;
the synthetic fixture must not silently omit the root again.

Before signing, verify the staged unsigned layout and helper smoke as before.
After ad-hoc signing, recompute the executable and helper digests and write
those post-sign values into the reviewed receipt. A signing stub that changes
both binaries must produce matching receipt and archive hashes. A resealed or
stale inner digest must fail before any Developer ID product signature.

The ordinary Mac build must run the same secret-free exact-input validator
against the real archive and adjacent receipt before uploading either file.
Check format, schema, version, source revision, bundle, minimum macOS, signing
mode, expected architecture, outer digest, extracted inner digests, layout and
Mach-O architecture. The protected pre-secret step must call that shared path,
and the single secret-bearing process must validate the input again. Do not
weaken the protected verifier or regenerate provenance inside the protected
job. Existing certificate, public leaf pin, Team ID and App Store Connect key
remain unchanged.

Then require a new exact-head pull-request run and exact-main run across all six
hosted platforms and both Windows installers. Independently download and
verify the private 30-asset standard draft before creating a fresh immutable
lightweight tag. Both protected jobs must report exactly
`phase=complete predicate=passed count=33 cleanup=completed`; only then may
final assembly add the four receipt-verified native assets.

Verify the complete 34-asset private draft, aliases, manifest, checksums,
public pins and receipts. Run isolated Windows Sandbox clean-install and
upgrade checks, then physical Intel macOS 15 Gatekeeper, Demo, accessibility,
appearance, idle and recovery acceptance. Publish unchanged bytes only after
every required row passes, and independently re-download and hash all public
assets. Physical monitors, LAN, phone, microphone, playback and acoustics
remain **NOT RUN**.

### v4.2.5 source/workflow checkpoint

PR run [53026245818](https://github.com/fantuz/adamaudio-controller/actions/runs/53026245818)
tested exact source/workflow head `743a8b03d09e0c12609a8e723fd384923c696179`.
Attempt 1 passed Windows x64/ARM64, Ubuntu x64/ARM64 and macOS ARM64. The
Intel macOS 15 image retained its known early TLS-library failure before any
project test or package step; the compiled `cryptography` extension referenced
a missing Homebrew OpenSSL library. The affected-job-only attempt 2 used the
configured `macos-26-intel` fallback and passed.

All six platforms completed **1,771 tests**. Both Mac lanes passed the native
keychain smoke with `phase=complete predicate=passed cleanup=completed`, the
packaged-helper Swift suite with 8/8 tests and the new real-`ditto` input check
with `Native preview input verification completed.` Both Windows installers
also passed; release-draft staging correctly skipped on the pull request. The
results-only successor commit must repeat the exact-head matrix before merge.
Exact-main draft staging, protected signing, Windows Sandbox and physical Intel
macOS 15 acceptance remain **NOT RUN**.

## v4.2.4 fresh-inode signing probe

[Release/repair tracker #239](https://github.com/fantuz/adamaudio-controller/issues/239) ·
[Retained v4.2.3 tracker #237](https://github.com/fantuz/adamaudio-controller/issues/237) ·
[Candidate results](VALIDATION-v4.2.4.csv) · [Design](NATIVE-MACOS.md)

Preserve the immutable v4.2.3 commit, tag, 30-asset private draft and protected
run 52975585302. Record exact-tag preflight as **PASS**, Intel as **FAIL** at
`identity_probe_sign`, ordinal 18, with cleanup completed, Apple silicon as
**NOT RUN** because it acquired no runner and executed zero steps, and final
assembly as **NOT RUN** because it was skipped. Do not interpret the broad
Intel phase as proof that `codesign` ran: it began before search-list snapshot,
activation, probe materialization and signing.

Run the focused source and lifecycle regression first:

```sh
python -m unittest -v tests.test_apple_keychain_native tests.test_apple_signing_helpers
python -m unittest -v tests.test_apple_signing_diagnostic tests.test_macos_keychain_smoke_policy
python -m unittest -v tests.test_macos_notarization tests.test_ci_policy tests.test_release
python -m ruff check .
```

The protected process must expose separate fixed, no-secret phases for search
snapshot, activation, public-leaf validation, probe materialization, ad-hoc
signing/strict verification and Developer ID access signing before the existing
policy, leaf-extraction and pin checks. The fake `security` harness must read
back the exact activated list and the exact restored list before deletion, and
reject a different, missing, duplicated or reordered list. Every injected
failure must retain its exact phase and independent cleanup result without
printing identities, paths, arguments, search-list entries or tool output.

Create the disposable signing target from fresh project-owned bytes. It must
not copy metadata, flags, ownership, ACLs or extended attributes from a system
file. Set a deterministic executable mode, ad-hoc sign the fresh inode, and
strictly verify that signature before testing the imported private key. Only
the disposable access probe may disable timestamping; helper, executable and
app product signatures must keep hardened runtime and timestamping.

On both ordinary hosted macOS lanes, run the secret-free native smoke before
the full suite. It must create an isolated temporary keychain, generate an
ephemeral self-signed code-signing identity, import its PKCS#12 material, set
the bounded partition list, activate and read back the temporary-first search
list, fresh-inode ad-hoc sign/verify, identity sign/verify/extract, restore the
exact original list, and delete the temporary keychain. Use no project secret,
Apple account or network service. After success, prove the default keychain is
unchanged and temporary material is gone. The smoke must call the production
fresh-inode helper and independently reject copied flags, extended attributes,
mode drift, byte drift or inode reuse.

Then require a new exact-head pull-request run on all six hosted platforms,
both Windows installers and standard private-draft staging. Independently
download and verify the 30-asset private draft before creating a new immutable
lightweight tag. Protected preflight must bind that tag, exact main revision
and private target. Both protected Mac jobs must report exactly
`phase=complete predicate=passed count=33 cleanup=completed` before final
assembly may add the four signed-preview assets.

Verify the complete 34-asset private draft, aliases, manifests, checksums,
public pins and receipts. Only then run clean-install and upgrade checks in
Windows Sandbox and visible Gatekeeper, Demo, accessibility, appearance, idle
and recovery checks on the Intel MacBook Pro with macOS 15. Publish the
unchanged draft only after every gate passes, then re-download and verify every
public asset. Physical monitors, LAN, phone, microphone, playback and acoustics
remain **NOT RUN**.

## v4.2.3 temporary keychain activation

[Release/repair tracker #237](https://github.com/fantuz/adamaudio-controller/issues/237) ·
[Retained v4.2.2 tracker #235](https://github.com/fantuz/adamaudio-controller/issues/235) ·
[Candidate results](VALIDATION-v4.2.3.csv) · [Design](NATIVE-MACOS.md)

Preserve the immutable v4.2.2 tag, 30-asset private draft and protected run
52947921860. Record its preflight as **PASS**. Record both protected
architectures as **FAIL** at `identity_probe`, ordinal 18, with cleanup
completed and no signed-artifact upload. Record final assembly as **NOT RUN**
because it was skipped. Do not open protected logs or infer whether the
combined probe failed while signing, checking policy, extracting the leaf or
comparing the pin.

Retain PR run 52952240026 as **NOT RUN** after its deliberate supersession for
the private-draft notes repair. Retain run 52954224425 as **FAIL**: four
Windows/Linux platforms passed, Apple-silicon executed zero steps before an
allocation cancellation, and Intel exposed both the recurring hosted OpenSSL
library defect and a candidate harness defect. The fake protected-process
helper used Bash-4 uppercase expansion, which macOS Bash 3.2 rejects. Use
portable event labels, statically reject `${name^^}` and `${name,,}` syntax,
then require a fresh exact-head run; do not reuse the four earlier passes for a
changed candidate.

Immediately after dependency installation on each hosted Mac, import the public
`cryptography.x509` API and the `x509` symbol from the compiled
`cryptography.hazmat.bindings._rust` extension. This preflight must run before
Swift and the full Python suite, so a broken runner library fails in seconds
and an affected-job retry selects the configured macOS 26 image. Do not install
or symlink another OpenSSL and do not skip or weaken TLS tests.

Run the lifecycle and bounded-phase regression first:

```sh
python -m unittest -v tests.test_apple_keychain_native tests.test_apple_signing_helpers
python -m unittest -v tests.test_apple_signing_diagnostic tests.test_macos_notarization tests.test_ci_policy
python -m ruff check .
```

The fake `security` harness must snapshot the exact user keychain search list
without evaluating its output. After issuer and explicit PKCS#12 identity
import and partition-list authorization, it must prepend the isolated
temporary keychain while preserving every original entry and order. The
temporary keychain stays active through the identity probe, native object
signing, Apple submission, stapling and fresh reopen verification. Cleanup
must restore the exact original list before deleting the temporary keychain.
An empty original list restores with zero arguments.

Inject snapshot, activation, probe, notarization, exact-restore, delete and
lock failures. Activation failure must stop before the probe. A primary failure
must still attempt restoration. Restore failure must fail closed, lock and
retain the temporary keychain rather than deleting it, and report cleanup as
retained only when locking succeeds. Delete failure after successful restore
must also lock and retain. No argument, output, canary, identity, keychain path
or prior search-list entry may reach the bounded report.

Replace the combined identity probe with four closed receipt phases:
`identity_probe_sign`, `identity_probe_policy`, `identity_probe_extract` and
`identity_probe_pin`. Each injected failure must retain its exact attempted
phase and fixed four-token grammar. Successful protected jobs must end with
exactly `phase=complete predicate=passed count=28 cleanup=completed`. The
source-controlled leaf SHA-256, Team ID, Apple generic anchor, Developer ID G2
issuer OID and Developer ID Application leaf OID remain exact; do not add a
fallback certificate or weaken the requirement.

Review the complete diff to confirm that exactly six secrets still enter one
protected process, no dependency is installed or code rebuilt, credential
representation is unchanged, and only the temporary keychain lifecycle and
safe phase granularity changed. The public release inventory remains 30 assets
before signing and 34 after both protected previews pass.

Run the complete offline suite, smoke startup, CLI/version checks and all six
hosted platforms for the exact v4.2.3 head. Both Windows installers must pass.
Stage a new private 30-asset draft, create a new immutable v4.2.3 tag and pass
tag/source/draft preflight. Both protected architectures must independently
sign, verify the pinned identity, reach Apple acceptance, staple and reopen.
Final assembly must verify the exact 34-asset private inventory, aliases,
manifest, checksums and minimal notarization evidence. After upload verification,
recheck the exact remote main, lightweight tag and private-draft target before
replacing the earlier 30-asset draft text with the generated complete notes.
Re-read the release and reject a public release, target change or body that is
not logically identical to `build/release-notes.md`.

Only that unchanged complete draft proceeds to isolated Windows Sandbox x64
clean-install/upgrade acceptance and the Intel MacBook Pro macOS 15 Gatekeeper,
version/helper, Demo-profile, controls, recovery, accessibility, appearance
and idle checklist. Apple-silicon visible installation, physical monitors,
LAN, phone, microphone, playback and acoustics remain **NOT RUN**.

## v4.2.2 explicit PKCS#12 identity import

[Release/repair tracker #235](https://github.com/fantuz/adamaudio-controller/issues/235) ·
[Retained v4.2.1 tracker #231](https://github.com/fantuz/adamaudio-controller/issues/231) ·
[Candidate results](VALIDATION-v4.2.2.csv) · [Design](NATIVE-MACOS.md)

The immutable v4.2.2 candidate passed its exact-main build, installers,
private standard-draft staging and independent 30-asset verification. Protected
preflight passed. Both architectures then reported `identity_probe` failure at
ordinal 18 with cleanup completed; neither uploaded a signed preview and final
assembly was skipped. The draft remains private. The procedure below is
retained as the candidate's original qualification plan; actual results are in
the linked sheet and v4.2.3 tracks the next repair.

Preserve the immutable v4.2.1 tag, 30-asset private standard draft and protected
run 52927100934. Record preflight as **PASS**. Record the Intel result as
**FAIL** at `identity_import`, with bounded ordinal 14 and cleanup completed;
the signed-artifact upload was skipped. Record the cancelled zero-step
Apple-silicon job and skipped final assembly as **NOT RUN**. Do not infer a wrong
password, malformed identity, missing private key or PKCS#12 compatibility
cause from the bounded phase alone, and do not open protected logs or secret
values.

Run the focused import regression first:

```sh
python -m unittest -v tests.test_apple_keychain_native
python -m unittest -v tests.test_apple_secret_material tests.test_apple_signing_diagnostic
python -m ruff check .
```

The fake `security` harness must receive the identity import as exactly one
owner-only decoded P12, an explicit `-f pkcs12`, the unchanged password, the
same temporary keychain and `/usr/bin/codesign` trust target. It must reject a
missing, misspelled, duplicated or reordered format argument and a truncated or
substituted password. The issuer certificate remains a separate certificate
import and must not be treated as PKCS#12. Inject the retained
`identity_import` failure and every other protected phase, and require the
original phase, fixed four-token summary, nonzero result and completed or
explicitly retained cleanup without printing a secret or path canary.

Review the complete diff to confirm that no credential representation, secret
name, environment scope, keychain search-list behavior, identity policy,
notary input or public release inventory changed. The protected process must
still receive exactly six secrets, install no dependencies and rebuild
nothing. The explicit format is a parser selection, not evidence that the P12
password, private key or Apple service is valid.

Run the complete offline suite, smoke startup, CLI/version checks and all six
hosted platforms for the exact v4.2.2 head. Both Windows installers must build
and pass their packaged checks. Stage a new 30-asset private standard draft,
create a new immutable v4.2.2 tag and require the tag/draft/source preflight to
pass before secrets.

Run Intel and Apple-silicon protected jobs independently. Each must report
exactly `phase=complete predicate=passed count=25 cleanup=completed`, upload its
receipt-verified signed preview and pass Developer ID policy, public leaf pin,
Apple acceptance, stapling and fresh reopen. A repeated `identity_import` or
any later failure is a failed candidate: preserve the phase evidence, do not
retry unchanged and do not claim a cause from fixed output. Assembly starts
only after both architectures pass and must produce the exact 34-asset private
inventory with matching aliases, manifest, SHA-256 values and notarization
receipts.

Only that unchanged complete draft proceeds to isolated Windows Sandbox x64
clean-install/upgrade acceptance and the Intel MacBook Pro macOS 15 Gatekeeper,
version/helper, Demo-profile, controls, recovery, accessibility, appearance and
idle checklist. Apple-silicon visible installation, physical monitors, LAN,
phone, microphone, playback and acoustics remain **NOT RUN**.

## v4.2.1 protected-signing diagnostics

[Release/repair tracker #231](https://github.com/fantuz/adamaudio-controller/issues/231) ·
[Retained v4.2.0 tracker #228](https://github.com/fantuz/adamaudio-controller/issues/228) ·
[Candidate results](VALIDATION-v4.2.1.csv) · [Design](NATIVE-MACOS.md)

Preserve the v4.2.0 tag, private draft and protected run 52474998787. Record
preflight as passed, both architecture jobs as failed inside the opaque combined
step and assembly as **NOT RUN** because it was skipped. Do not infer identity,
Apple, stapling, reopen or cleanup status and do not open protected logs or
secret values to diagnose that candidate.

Run the focused repair first:

```sh
python -m unittest -v tests.test_apple_secret_material tests.test_apple_signing_diagnostic tests.test_apple_keychain_native
python -m unittest -v tests.test_macos_notarization tests.test_apple_signing_helpers tests.test_ci_policy
python -m ruff check .
```

The receipt must be an absolute regular non-symlink file in `RUNNER_TEMP`, at
most 4 KiB and mode 0600 on the hosted Mac. It has exact fields and types.
Duplicate or unknown keys, Boolean integers, an unknown phase, a mismatched
phase ordinal, a skipped/repeated/reversed transition or an inconsistent
primary/cleanup state fail closed. Updates use a same-directory atomic replace.
The current-phase ordinal identifies the attempted boundary; it is not a count
of successful phases.

Inject a failure at every allowed phase. The no-secret summary must always use
exactly `phase`, `predicate`, `count` and `cleanup` tokens. Invalid receipt state
uses fixed invalid sentinels in the same grammar. Neither output may contain a
secret canary, identity, fingerprint, Team/key/issuer identifier, submission
UUID, tool text or path. Never upload the receipt.

Review the workflow as three boundaries: no-secret initialization, one
secret-bearing process and a no-secret `if: always()` summary. Exactly six
secret expressions remain in the protected process. The initializer, summary
and artifact uploader receive none. Keep tracing and environment dumps absent.
The `runner.temp` path exists only in step scope. Capture P8 validation,
notary-profile storage and Apple tool output. Keep Apple's raw UUID in memory
only. The transient Actions receipt may carry its SHA-256 digest for assembly;
logs, phase summaries and public release assets carry neither value.

Exercise P12 Base64 and both accepted P8 forms: original PKCS#8 PEM and one
Base64 layer containing that PEM. Reject double encoding, malformed or partial
DER, extra PEM text, excessive input, wrong key/issuer formats, linked or
existing output paths and non-owner-only output. No failure may echo its input.

The protected job must not install Python dependencies, invoke PyInstaller,
build Swift code or modify the user keychain search list. Select the exact
successful `build.yml` push run for the current `main` SHA and independently
select the latest unexpired, attempt-qualified native input for each
architecture. Cover a failed-job rerun where one architecture remains from an
earlier attempt. Reject duplicate, malformed, expired or future-attempt names.
Before exposing secrets, recheck the remote main head and tag target. Preflight
and assembly use their established `contents: write` boundary to inspect the
private draft; the signing matrix must retain `contents: read`.

Verify the downloaded directory contains exactly the expected ZIP and receipt.
After extraction and before `signing_environment()` or `codesign`, compare the
exact receipt schema, archive digest, bundle identity, minimum macOS, helper
digest and executable digest. Reseal a receipt with a false inner digest while
keeping the archive digest valid and require failure before signing.

Exercise cleanup success, primary failure, primary success plus cleanup
failure, deleted keychain, retained locked keychain, failed lock and
credential/private-directory removal failure. The original primary phase and
result must survive every cleanup outcome. A sensitive-remnant failure stays
nonzero and cannot report cleanup completed.

Pin every official action in both producer and protected workflows to a
reviewed commit. Record separately that version-ranged cross-platform Python
requirements are not a hashed reproducibility guarantee; a lock, SBOM or
attestation remains follow-up hardening rather than evidence for this repair.

Then run the complete offline suite, smoke startup, CLI/version checks and the
six hosted platforms. Build both Windows installers and stage a new private
v4.2.1 draft before creating its immutable tag. The protected run must pass
preflight, both Mac architectures, Developer ID policy, Apple acceptance,
stapling, fresh reopen and final private inventory. Preserve any failure and
use its bounded phase evidence before preparing another candidate; do not
rewrite a tag or retry blindly.

Only after the complete private draft exists, run the existing offline Windows
Sandbox clean-install/upgrade acceptance and the Intel macOS 15 Gatekeeper and
visible preview checklist. Hardware, LAN, phone, microphone, playback and
acoustics remain **NOT RUN**.

## v4.2.0 external DSP interchange

[Tracker #215](https://github.com/fantuz/adamaudio-controller/issues/215) ·
[Guide](EXTERNAL-DSP.md) ·
[Merged read-only adapter PR](https://github.com/fantuz/t.racks-studio/pull/6)

Start offline. Patch sockets, ADAM sessions, microphone and playback entry
points. Run the strict format, CLI and widget checks before the full suite:

```sh
python -m unittest -v tests.test_externaldsp tests.test_externaldsp_cli tests.test_externaldspui
python -m ruff check .
python -m unittest discover -s tests -v
```

Check both topology templates. Transparent-front-end must use only outputs 1/2,
keep every DSP input/output stage at identity and leave crossover stages manual
on the legacy Sub8. Active-2×4 must route L→main L/sub L and R→main R/sub R,
link processing within each pair, keep dynamics bypassed, mark the secondary
Sub8 low-pass conflict and record its manual maximum at 150 Hz. Reject crossfeed,
duplicated roles, unlinked pairs, input processing, nonidentity output PEQ/gain/
polarity/delay and a DSP-after-Sub8 route.

Exercise every numeric boundary and one value beyond it. Reject booleans,
NaN/Inf, boosts, more than six filters, unknown/duplicate fields, wrong schema,
wrong checksum, excessive nesting, files above 128 KiB and existing output
names. Mutate each topology's embedded canonical source digest and crossover,
reseal the outer checksum and confirm that both forgeries are rejected. Confirm
failures contain no private path. Keep Sub8 absent from the live
model registry; Sub8 PRO remains a different read-only AES70 profile.

In the desktop, switch both templates, export JSON and text, reopen JSON and
compare the exact document with the CLI. Check keyboard focus, narrow layout,
light/dark palettes and repeated open/close. Every screen must say offline and
apply unavailable. No live monitor state can enable application.

In Windows Sandbox, disable external networking, audio input, playback, camera,
clipboard, printer and input redirection. Repeat source and packaged CLI/UI
checks. Verify
`tests/fixtures/adamaudio-external-dsp-v1-transparent.json` has raw SHA-256
`f741a9d7e46afbf658779b19bcc75212200eca4db63e5d36f886412b68b92020`.
The t.racks protocol test must consume its byte-identical copy, reproduce both
embedded digests and return `apply: false`. It must expose no raw file parser,
reject text and byte input, and statically forbid device/session/transport,
command, dynamic-import, network, WebHID and WebSerial dependencies. This is
fixture-level compatibility, not evidence of physical application.

Physical DSP application, ADAM readback, microphone, playback and acoustic
validation are **NOT RUN**. A USB identity/snapshot made by the separate
read-only fork does not qualify this interchange or its signal-chain values.

## v4.2.0 feedback-window completion regression

[Flake tracker #225](https://github.com/fantuz/adamaudio-controller/issues/225) ·
[Release tracker #228](https://github.com/fantuz/adamaudio-controller/issues/228)

Run `tests/test_feedback.py` before the complete suite. Each GUI test must use
its own temporary durable History database. The harness waits in a bounded Qt
event loop for the worker's `finished` signal, cleared `busy` and `pending`
state, and an advanced dashboard completion count. A timeout must report the
requested action, safe pending action, signal/completion counts, worker state,
event-loop activity and elapsed time.

The deterministic success case holds the fake live level write behind an
Event while the Qt loop continues to deliver. The watchdog case withholds the
Event, requires the bounded diagnostic failure, then releases and drains the
same worker in `finally`. One hundred local iterations covered 900 window
tests without a failure; repeat the focused class under load on Windows x64
and ARM64 in CI. Do not change product timeouts, AES70 deadlines, SQLite
durability, transport behavior or production `busy` handling to make the test
pass.

## v4.2.0 native macOS preview

[Candidate results](VALIDATION-v4.2.0.csv) ·
[Release tracker #228](https://github.com/fantuz/adamaudio-controller/issues/228) ·
[Tracker #210](https://github.com/fantuz/adamaudio-controller/issues/210) ·
[Bridge #211](https://github.com/fantuz/adamaudio-controller/issues/211) ·
[Notarization #212](https://github.com/fantuz/adamaudio-controller/issues/212) ·
[Qualification #213](https://github.com/fantuz/adamaudio-controller/issues/213) ·
[Identity derivation #224](https://github.com/fantuz/adamaudio-controller/issues/224) ·
[Design](NATIVE-MACOS.md)

Run the Python contract and existing offline checks first:

```sh
python -m unittest -v tests.test_nativebridge tests.test_readiness
python -m unittest -v tests.test_macos_native
python -m unittest -v tests.test_apple_signing_helpers tests.test_macos_notarization
python -m ruff check .
```

The workflow regression must prove that the repository defaults to read-only,
only preflight and final assembly receive `contents: write`, and the protected
signing matrix does not. Preflight must read the private draft and reject a tag
whose version, release subject, target commit or draft state differs. Keep the
failed v4.1.0 preflight as retained evidence beside the v4.1.1 retest.

Run the executable synthetic identity and keychain cases on Bash. The protected
step receives six values; `APPLE_SIGN_ID` is no longer an input. Normalize only
Unicode whitespace and invisible format marks copied with the ten-character
uppercase Team ID. After P12 import, query only the fresh temporary keychain
with the code-signing policy and require exactly one valid numbered identity,
which proves a certificate/private-key pair. Reject zero, multiple, malformed,
short, non-hex and certificate-only inventories without echoing the inventory.

Sign a disposable Mach-O probe with the derived fingerprint and explicit
keychain. Its strict requirement must include Apple's generic anchor, the exact
Team OU, the Developer ID G2 issuer OID and Developer ID Application leaf OID.
Extract the public leaf and require its DER SHA-256 to match
`packaging/apple_developer_id.json`. The pinned Team and leaf were checked
read-only against five identical public `.cer` copies; no P12, password or API
key was read. Reject a wrong Team, wrong same-Team leaf, self-signed, expired or
untrusted identity with a generic diagnostic. There is no fallback or automatic
certificate rotation.

Before PyInstaller, snapshot the exact user keychain search list with the
lossless codec, select only the temporary keychain and restore the original
argument array before deletion. Exercise spaces, empty lists, malformed and
injected listings, activation failure, build failure, restore failure and the
EXIT cleanup. Do not use shell evaluation. Re-enumerate the identity after the
build and fail on drift. Direct `codesign` calls continue to name the temporary
keychain explicitly.

Keep the symmetric v4.1.1 and v4.1.2 protected failures as retained evidence;
neither reached P12/P8 parsing, a keychain, build, signing, Apple, notarization
or stapling. The v4.1.3 Intel job reproduced the protected input failure before
keychain creation. Its Apple-silicon job was later cancelled without running
any steps and remains **NOT RUN**, not a success. Preserve both states without
rewriting their tag, draft or run.

On both hosted Mac architectures, run Swift unit tests and a release build
before the Python suite. Build the standalone `adamctl`, then repeat the Swift
tests with `ADAMCTL_PATH` pointing at that exact helper. The integration must
complete hello, enable A7V Demo and one −0.5 dB step. Preserve the current
PySide macOS build, startup and CLI package results separately.

Test malformed and oversized frames, duplicate IDs, stale revisions, unknown
methods, invalid models and steps, read-only Sub PRO profiles, missing helper,
timeout, cancellation and helper exit. Confirm controls lock on failure and a
retry starts a fresh offline session without replay. The Python boundary test
must continue to refuse file, socket, monitor and audio access.

Signing tests use synthetic tools and placeholders. A trusted tag-only run must
sign and separately verify the helper, main executable and outer app, use
hardened runtime and a secure timestamp,
obtain `notarytool` acceptance, staple the app, create the final ZIP after
stapling and verify a fresh extraction with strict `codesign`, `spctl`, stapler
and the helper integration. Every object and the reopened archive must retain
the Apple anchor, exact derived fingerprint, Team OU and both certificate OIDs.
The private receipt records the pinned public leaf SHA-256; final assembly
rejects another leaf. Record missing credentials, identity ambiguity, restore
failure or Apple refusal as **BLOCKED/NOT RUN**.

Publication uses two phases. The release commit first stages the existing
cross-platform packages in a private draft. The tag-only signing workflow then
adds the two receipt-verified stapled preview ZIPs and regenerates all aliases,
the manifest and checksums, but leaves the draft private. Publish those exact
unchanged bytes only after the Intel macOS 15 and Windows Sandbox acceptance
records pass. Preserve a failed or cancelled hosted attempt beside its retest.

On the Intel MacBook Pro with macOS 15, use the downloaded stapled ZIP. Record
Gatekeeper launch, version/helper identity, each A Series Demo profile, linked
half-steps, Mute, Dim, reset, Sub PRO locking, cancellation/retry, relaunch,
keyboard traversal, VoiceOver labels, resizing, both appearances and at least
60 seconds of idle observation. Confirm no unexpected local-network or
microphone prompt. Apple-silicon install/visible behavior, physical monitors,
LAN control, microphone, playback, phone and acoustics remain **NOT RUN**.

## v4.0.0 verification

[Candidate results](VALIDATION-v4.0.0.csv) · [Release tracker #208](https://github.com/fantuz/adamaudio-controller/issues/208) · [A7V deferrals](VALIDATION-v4.0.0-A7V.csv)

Use one branch and one pull request. GitHub runs the full six-platform matrix for the PR and again on `main`, but not for a duplicate feature-branch push. Superseded PR revisions cancel. Preserve the installer and release dependency chain.

In source and the packaged Windows app, start in Demo and open **Studio → Review**. Cover a room, group and individual pair. Mark and clear each stage, switch targets, edit topology, reopen, attach synthetic Explorer evidence, verify stopped recovery and export new JSON and HTML names. The saved ledger and bundle must contain no Studio names, IDs, serials, paths, addresses, notes or tokens. Corrupt, stale and interrupted progress must leave Studio unchanged. The crosswalk contains A01–A22 and related H cases but leaves hardware **NOT RUN**.

Run focused checks before the complete regression:

```sh
python -m unittest -v tests.test_studioqualification tests.test_studioqualificationui tests.test_ci_policy
python -m unittest -v tests.test_studiorooms tests.test_studiocompact tests.test_qualification tests.test_qualificationui tests.test_verificationplan tests.test_verificationplanui
python -m ruff check .
python -m unittest discover -s tests -v
```

Repeat source, clean install and v3.9.1 upgrade checks in Windows Sandbox with external networking, audio input, camera, clipboard, printer and input redirection disabled. Exercise the Review tab at 100%, 125%, 150%, 175% and 200%, including 768 × 452, long labels, keyboard traversal, repeated open/close and stable idle frames. Compare installed files with the tested archive. Keep six hosted builds, Windows installers and publication evidence separate. Physical A7V, microphone, playback, phone, MIDI hardware and Home Assistant deployment remain **NOT RUN**.

### v4.0.0 candidate checkpoint

On 26 December 2026, the exact Windows x64 portable archive with SHA-256 `2A09826814A97DDF752D12A0BD5F88AF1D7C309083BF2C2C23D07BEE13CD634E` passed an offline Windows Sandbox run. The guest verified all 371 manifest entries, all 11 packaged self-tests—including the seven-stage Studio Review and 22-check crosswalk—Demo matching and desktop smoke startup. External networking, audio input, camera, clipboard and printer redirection were disabled. This automated offscreen run does not establish native five-scale rendering, visible flicker, installation or upgrade behavior; those stay **NOT RUN** until tested separately.

## v3.9.1 verification

[Results sheet](VALIDATION-v3.9.1.csv) · [Release tracker #205](https://github.com/fantuz/adamaudio-controller/issues/205) · [A7V deferrals](VALIDATION-v3.9.1-A7V.csv)

Repeat the [v3.9.0 checks](#v390-verification) and the full regression suite
in Windows Sandbox with external networking, clipboard, audio input, camera
and printer sharing disabled. Use Demo, generated data and loopback only.
Run native Windows and offscreen UI checks separately at 100%, 125%, 150%,
175% and 200%. Keep installed and human observations separate.

| Case | Exercise | Expected result |
| --- | --- | --- |
| UI1 | Simulate one Check, keep a new draft, add Right, then undo twice. Stop and restart autosave. Interrupt a draft update and choose a fresh file. | The saved count reads 1 take, 2 takes, 1 take and 0 takes. The message describes the actual write. Preserve the previous file on failure. A negative reading that rounds to zero loses its minus sign on display only. |
| UI2 | Search Tools for Virtual phone. Press Enter, hold it and release. Press Enter again. Repeat with keypad Enter, unavailable and changed actions, no matches and blank input. | First press focuses an enabled result. Repeats launch nothing. The next deliberate press on that result chooses it once. Unavailable or empty searches stay in the field. |
| UI3 | Run Manual retry, Clock jump and One slow reply at default and extreme timing settings. | Explain one confirmed delivery, when to get fresh probes and how to read overlap. Check wrapped text and reachable controls at 560 × 400. |
| UI4, D4 | Repeat the popup and two-hour Demo exercises. | 500 pointer selections per environment. Each of 240 keyboard cycles also focuses Virtual phone from search without opening it. Stable idle images and focus, traced growth under 1 MiB, no commands and a clean worker exit. Record gaps over 500 ms. |
| WB | Run the A8H Workbench timing checks below. | Keep the original deadline, drain late work, verify restoration and release both locks. |

Run these checks in addition to the complete suite.

```sh
python -m unittest tests.test_toolswindow tests.test_surveydraftui tests.test_virtualphone tests.test_virtualphoneui
python -m unittest tests.test_workbench tests.test_rehearsal tests.test_history tests.test_presets
python -m tests.stress_workbench
python -m tests.stress_popups
python -m tests.stress_interface --seconds 7200
```

### v3.9.1 Windows Demo validation

**D3 passed on 25 December 2026.** After the Windows x64 upgrade from
v3.9.0 to [v3.9.1](https://github.com/fantuz/adamaudio-controller/releases/tag/v3.9.1)
(`b021823`), the [user confirmed](https://github.com/fantuz/adamaudio-controller/issues/205#issuecomment-8077344771)
that the A7V Demo worked normally with no visible flicker or Python crashes.
The [results sheet](VALIDATION-v3.9.1.csv) records 27 passes and eight
deferred checks. It retains four earlier failures and one blocked build.

The following observations came from automated checks on the installed app.

| Area | Result |
| --- | --- |
| Room survey | The draft followed 1, 2, 1 and 0 takes. Undo updated the active draft and left the stopped draft unchanged. Restarting autosave cleared the old notice. Review, HTML and CLI used “1 take”. The small negative step error rounded to zero without a minus sign. The saved reading retained full precision. |
| Tools | Enter and keypad Enter focused a matching tool. A second press opened it. Blank and unmatched searches launched nothing. |
| Virtual phone | Manual retry confirmed one delivery after four attempts. Clock jump withheld the offset and requested fresh probes. One slow reply explained the 4/5 overlap. |
| Visible window | Across seven views, 116 stationary frames yielded 109 comparisons with no changes. Sampling cannot rule out flicker between frames. Windows recorded no matching application crash or hang during the check interval. |
| Isolated processes | Across five scales from 100% to 200%, 650 application checks and 15 simulated crash-monitor checks passed. A separate 91-second run recorded 89 stable samples, a longest timer interval of 141 ms and a clean exit. |

The earlier [two-hour runs](https://github.com/fantuz/adamaudio-controller/issues/205#issuecomment-8075409325)
recorded seven and eight timer intervals over 500 ms. Both completed 240
keyboard cycles. The [installed package checks](https://github.com/fantuz/adamaudio-controller/issues/205#issuecomment-8076728536)
passed after two [verification script interruptions](https://github.com/fantuz/adamaudio-controller/issues/205#issuecomment-8076680220)
before the 125% tests. The shipped application did not change.

Windows ARM64 installer execution, physical monitors and subwoofers,
microphone, playback, physical phone, MIDI and live Home Assistant checks
remain **NOT RUN**. All [22 physical A7V checks](VALIDATION-v3.9.1-A7V.csv)
remain deferred.

### Development observations

The first regression cases reproduced incorrect singular counts, a minus
sign on rounded zero and an Undo message that contradicted the saved draft.
Restarting autosave could leave a previous warning in the footer. Retests
check both the recovered rows and the current message. Review, HTML and
plain CLI output now agree on counts, and JSON still contains numeric counts.

Return and keypad Enter originally left focus in the search field. The
keyboard cases check the focused control and the number of commands
separately. In Virtual phone, generic advice suggested refreshing a selection
after a confirmed delivery. The retest checks the message and delivery count
for all three affected scenarios, including the narrow dialog.

### Windows source results

The [isolated Windows x64 rerun](https://github.com/fantuz/adamaudio-controller/issues/205#issuecomment-8073474323)
at `88f7e63` passed all 1,641 tests in 837.851 seconds. The first pass
covered 1,637 tests before the final draft and report checks. The rerun
verified all five simulated models, 250,000 half-steps and restoration
after 4,000 intended writes to loopback peers.

The [display matrix](https://github.com/fantuz/adamaudio-controller/issues/205#issuecomment-8073679092)
passed 106 feature tests and 11 rendering tests per scale in each
environment, plus 500 pointer selections per environment. Studio and
Survey produced 480 stable comparisons with no focus changes. These are
automated observations. The sheet preserves this source checkpoint. See
[#205](https://github.com/fantuz/adamaudio-controller/issues/205) for
the two-hour run, final builds, installer and public package results.

### Hosted package timing

Two initial Intel Mac jobs [reached the 30-minute job limit](https://github.com/fantuz/adamaudio-controller/issues/205#issuecomment-8074196442).
One passed the suite in 1,503.529 seconds and completed the desktop smoke
test before the interruption during CLI packaging. The job was therefore
raised to 50 minutes. The [v4.2.4 corrected-head retry](https://github.com/fantuz/adamaudio-controller/actions/runs/52986682778/attempts/2)
then passed TLS preflight, the native keychain smoke and the Swift contract,
but reached that 50-minute limit while the full suite was still advancing.
The last completed module was `test_virtualphoneui`; only the workbench and
workflow modules and package steps remained. Intel now has 65 minutes for
those fixed gates, the suite, both packages and upload. Other desktop jobs
retain 30 minutes. Individual test deadlines are unchanged. Require complete
packages on every platform before release.

### Workbench review

[PR #149](https://github.com/fantuz/adamaudio-controller/pull/149#issuecomment-8072977122)
proposed waiting for queued delivery and retaining timeout evidence.
The current test already includes both. It times the click itself and checks
the pair history transaction introduced in [#180](https://github.com/fantuz/adamaudio-controller/pull/180).
The [original trace](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7901527730)
recorded 7,146 ms in history operations and 1 ms between signal and delivery.
Keep the eight-second limit. A deliberately late completion must still count
as late after successful cleanup. A separate delayed-commit exercise must
complete all six transactions within the limit and retain eight records.

### Publication

Verify the published downloads, then run a clean setup, Demo opt-in repair
and uninstall on Windows x64. Separately upgrade from v3.9.0 and compare
the installed files with the verified ZIP. Check preferences, previous
projects, installed and portable CLI results and the installed application
modules at all five scales. Record final results in
[#205](https://github.com/fantuz/adamaudio-controller/issues/205).
Hardware, acoustic testing and deployed integrations stay **NOT RUN**.

## v3.9.0 verification

[Results sheet](VALIDATION-v3.9.0.csv) · [Release tracker #200](https://github.com/fantuz/adamaudio-controller/issues/200) · [A7V deferrals](VALIDATION-v3.9.0-A7V.csv)

Use the [v3.4 isolation and packaging procedure](#v340-verification)
with v3.4.0 as the upgrade baseline. Run the regression suite and stress
programs in Windows Sandbox with external networking, microphone, camera,
clipboard and printer sharing off. Use fresh processes at 100%, 125%,
150%, 175% and 200%. Separate native guest windows, offscreen rendering
and any human observation. Keep physical equipment disconnected from tests.

| Case | Exercise and criteria |
| --- | --- |
| V1 | Reopen a saved room session. Match microphone response, sign and orientation. Reject unknown evidence. Run 120 synthetic setups against separate filter calculations within 0.01 dB. Keep individual losses visible. |
| V2 | Interrupt draft replacement and recover prior data. Test delivery during confirmation. Run both browser fixtures and 200 rounds of 17 virtual phone scenarios. Require 1,000 deliveries, 1,600 recoveries and 800 expected blocks. |
| V3 | Compare four sessions, test 24 and 25 entries, undo and cancel. Check incomplete discovery, mismatched identity, unavailable timing, fixed labels and anonymous CSV. |
| V4 | Screen EDT, T20 and T30 over 120 generated linear curves within 1 ms. Withhold poor signals and abrupt drops. Verify alternatives preserve the seat, sub and original sketch. |
| V5 | Rehearse simultaneous routes, same-model pairs in different rooms, one expired request, ceiling rejection, stale destinations and unchanged original history. Reject event 65. |
| V6 | Exercise F6, Tab and reverse navigation on short displays. Check 500 popup selections, trace an injected 640 ms delay and record gaps over 500 ms during two hours of Demo. Require 240 cycles, stable dashboard images and focus, under 1 MiB of retained traced growth, no commands and clean shutdown. |

```sh
python -m unittest tests.test_eqworkflow tests.test_eqworkflowui tests.test_surveydraft tests.test_surveydraftui
python -m unittest tests.test_networkhistory tests.test_roomreview tests.test_roomroutes tests.test_studiocompact tests.test_desktop_stability
python -m tests.stress_popups
python -m tests.stress_virtualphone
python -m tests.stress_interface --seconds 7200
node tests/phone_browser.mjs
node tests/remote_browser.mjs
```

After publication, compare the public assets to the manifest and
checksums. Run both clean Setup and an upgrade from v3.4.0 on Windows x64.
Verify preserved projects, settings, CLI parity, installed bytes and tests
loaded from installed modules. Record post-publication evidence in #200.

### v3.9.0 development observations

- Initial simulations exposed a stale microphone orientation when moving to
  raw evidence, a removed Studio group falling back to the first pair,
  incomplete searches drawn as zeros, and a decay estimate from a bad
  signal with no warning text. The regression cases failed before each
  fix. All passed in the [1,630-test Windows rerun](https://github.com/fantuz/adamaudio-controller/issues/200#issuecomment-8067804232).
- The first staging snapshot omitted the release notes. Packaging caught
  the missing file. The full rerun included the notes and passed both
  inventory tests. No incomplete package was published.
- The compact screen test requested more workspace than native Windows
  offered at 175% and 200%. The corrected test uses the available work
  area and keeps the focus and footer assertions. All five scales passed
  96 feature checks and 11 rendering checks per scale on both native
  Windows and offscreen Qt. Each environment also passed 500 separate
  pointer selections. This does not identify the cause of the earlier
  intermittent Intel macOS test.
- Use [the release tracker](https://github.com/fantuz/adamaudio-controller/issues/200)
  for final endurance totals, the exact merge revision, hosted build
  status, download hashes and installed results. The sheet in the tag
  records candidate results at the time of the review.

## v3.4.0 verification

[Results sheet](VALIDATION-v3.4.0.csv) · [Release tracker #191](https://github.com/fantuz/adamaudio-controller/issues/191) · [Physical checklist](VALIDATION-v3.4.0-A7V.csv)

Start with the [v3.3 procedures](#v330-verification), including the full suite, fault scenarios, stress tests and browser fixtures, in a fresh Windows Sandbox. Disable external networking, microphone, camera, printer and clipboard redirection. Keep input files read-only and results separate. Use fresh processes for native Windows and offscreen Qt at 100%, 125%, 150%, 175% and 200%. Keep the guest display connected for native popups.

| Case | Acceptance |
| --- | --- |
| V1 · Dropdowns | Check [shared controls](DESKTOP.md) and eight selector factories. Verify that a one-pixel crop fails the geometry check. Exercise first open, reopen, short and scrolling lists, keyboard cancellation, disabled and editable fields. |
| V2 · EQ | Run [the three examples](EQ.md#understand-the-eq-recommendation). Expect Standard, Conservative and No correction. Check both the held-out and full preview benefits, the 0.10 dB threshold, weak evidence, UI, HTML and CLI. |
| V3 · Heatmap | Compare [24 bands](SURVEY-MAP.md#explore-the-frequency-heatmap) over five positions. Verify signed differences within 0.01 dB, withheld mismatches, channel order, reference changes and optional estimates excluded from the summary. |
| V4 · Diagnostics | Check partial discovery, direct read success, identity mismatch, stale or incompatible evidence, missing samples, timeouts and retries. Reverse and clear the [advice](DIAGNOSTIC-COMPARISON.md#next-steps). Match CSV content and check redaction. |
| V5 · Phone | Run 200 rounds of [14 scenarios](VIRTUAL-PHONE.md). Expect 600 direct deliveries, 1,400 recoveries, 800 intentional blocks and no sockets. Reject a late upload after refresh without losing the newer phone display. Check missed confirmation and expired timing messages separately. |
| V6 · Stability | Sample the A7V Demo dashboard for one hour and navigate Tools 120 times. Require unchanged idle images, restored focus, no unexpected commands, under 1 MiB retained Python heap growth, a completion marker and a clean exit. Record timer gaps over 500 ms. Test crash detection with a simulated exit code. |

Run these focused checks from the repository root in addition to the full suite.

```sh
python -m unittest tests.test_desktop_choices tests.test_choice_inventory tests.test_interface_monitor
python -m unittest tests.test_eqrecommendation tests.test_eqvalidationui tests.test_areaheatmap tests.test_areaheatmapui
python -m unittest tests.test_recoveryadvice tests.test_diagnosticdiffui tests.test_virtualphone tests.test_virtualphoneui tests.test_phone
python -m tests.stress_interface --seconds 3600
```

After publication verify a clean installation and an upgrade over v3.3.1 separately. Match installed files to the downloaded Windows x64 ZIP. Compare installed and portable CLI output and retest the menus and new workflows against installed modules. Keep visible human observation separate. Physical equipment, microphone and playback are **NOT RUN** by scope.

### v3.4.0 development observations

- Short menu fixtures reproduced clipping in eight desktop areas. A longer phone scenario title also needed more room at 200%. The shared control and shorter title passed the local five-scale retest.
- Two heatmap layouts overflowed with a fallback font. Stacking controls fixed the narrow view. A native Windows test then exposed a 14-pixel scrollbar width change during resizing. The heatmap now reserves that space. A separate Studio menu sample changed at 125% without a size change. The keyboard fixture now opens away from the pointer and waits for exposure before comparing exact frames. The original cause remains unconfirmed.
- A partial search could hide a withdrawn or unresolved peer. Both counters are checked even when the other endpoint is found. Compact diagnostics now keep guidance and context in separate tabs.
- The host needed its offline dependency set for the phone tests. Two stalled development runs were stopped when a test inspected progress while holding the request lock. The test now reads after completion. A delayed upload could also erase a newer display confirmation. Refresh now retires the previous ticket. The combined phone and diagnostic retest passed all 40 checks.

### v3.4.0 Demo sign-off

**D3 passed · Windows x64 · A7V Demo · 25 December 2026.** After upgrading from v3.3.1 to [v3.4.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v3.4.0) (`f9f66f51c13c`), the [user confirmed](https://github.com/fantuz/adamaudio-controller/issues/191#issuecomment-8056235017) normal operation with no visible flicker or Python crashes.

The [automated Windows checks](https://github.com/fantuz/adamaudio-controller/issues/191#issuecomment-8056019356) verified all 378 installed files against the published ZIP and exercised the following examples.

| Feature | Observed in the installed Demo |
| --- | --- |
| Dropdowns | Source showed all four choices and Profile showed both. F4 opened the list and End reached the last virtual phone scenario. |
| EQ recommendation | Standard improved the held-out mean by an extra 0.489 dB for shared peaks. The conflict example recommended **No correction** because Standard made one held-out position 1.598 dB worse. |
| Heatmap | At 100 Hz and 20 cm left, the simulated stereo difference fell from +0.85 to +0.38 dB. **Change** showed −0.47 dB. Interpolated estimates left the five-position range unchanged. |
| Network guidance | The example distinguished missed discovery from successful direct reads. **Swap** reversed the slot 2 latency trend and cleared the previous advice. |
| Virtual phone | A simulated wake-up delivered one take after five probes. An expired invitation blocked the upload and delivered none. |
| Stability | Keyboard focus returned to Tools. All 170 frames matched within their 11 stationary intervals. Windows logged no matching controller or Python crashes or hangs. Sampling can miss brief changes. |

At each of five scales from 100% to 200%, 50 installed-module checks and three simulated crash-monitor cases passed offscreen. An earlier run passed the 53 cases but failed the isolation check when Python requested the host name. With a synthetic name, the same restrictions held and all five runs exited cleanly. A separate 90.9-second run returned 89 stable dashboard samples and three keyboard cycles with no timer gap over 500 ms.

The [one-hour Sandbox test](https://github.com/fantuz/adamaudio-controller/issues/190#issuecomment-7927003458) recorded ten timer gaps over 500 ms. None recurred in the [15-minute repeat](https://github.com/fantuz/adamaudio-controller/issues/190#issuecomment-7927407695). The cause remains unconfirmed. The [results sheet](VALIDATION-v3.4.0.csv) also retains the original menu and heatmap failures. All [22 physical A7V checks](VALIDATION-v3.4.0-A7V.csv), microphone, playback and live integrations remain **NOT RUN**.

## v3.3.1 verification

[Original Windows defect #181](https://github.com/fantuz/adamaudio-controller/issues/181) · [Results sheet](VALIDATION-v3.3.1.csv) · [Release and installed results #182](https://github.com/fantuz/adamaudio-controller/issues/182)

In the installed Windows x64 v3.3.0 Demo, **Source** partly hid **Five positions · Conflict** on first open and **Profile** clipped **Standard**. Both were still selectable by keyboard. The dialog used Qt's default dropdowns. v3.3.1 uses the [shared desktop control](DESKTOP.md) for both fields. A successful selection alone cannot rule out clipping.

Use the [Windows Sandbox isolation and regression procedure](#v330-verification) with A7V Demo, guest-local preferences and a connected guest desktop. Run the following in a fresh process for each `QT_SCALE_FACTOR` of 1, 1.25, 1.5, 1.75 and 2. Check `QT_QPA_PLATFORM=offscreen` and native `windows` separately.

```sh
python -m unittest -v tests.test_multieq_popups tests.test_multiequi tests.test_eqvalidationui
```

1. Start with an empty project and open [Multi-position EQ](EQ.md#multi-position-eq). Open each list by mouse and by **F4**. Before scrolling, compare the full bounds of all four **Source** rows and both **Profile** rows with their list viewports. No row should be cut off when there is space for the list.
2. Select the last item, reopen and inspect both ends again. Move the highlight to the first item with **Home** and press **Escape**. The previous selection and preview must remain unchanged, and focus must return to the field. Repeat for both keyboard and pointer selection.
3. Check **Five positions · Conflict** with **Standard**. The preview should warn of increased error at **20 cm right**. Switch to **Five positions · Shared peaks** and check that the warning clears. Confirm that the preview leaves project data unchanged and starts no audio or monitor connection.
4. Try ten project groups alongside the four examples. Check that the list shows at most eight rows at once and that **End** and **Home** scroll to a complete row at each end.

After publication, check a clean Windows x64 install separately from an upgrade over v3.3.0. Verify the payload against the release ZIP, then repeat the menu checks against installed code. Distinguish automated results from human Demo sign-off. Hardware, microphone and playback tests remain **NOT RUN**.

### v3.3.1 Demo sign-off

**PASS · Windows x64 · A7V Demo · 21 December 2026.** After upgrading from v3.3.0 to [v3.3.1](https://github.com/fantuz/adamaudio-controller/releases/tag/v3.3.1) (`be7d14aec15b`), the [user confirmed](https://github.com/fantuz/adamaudio-controller/issues/182#issuecomment-7920810342) that both Multi-position EQ menus rendered correctly with no visible flicker or Python crashes.

| Check | Observation |
| --- | --- |
| Installed desktop | All four **Source** rows and both **Profile** rows were fully visible on first open and reopen. Mouse and keyboard selection updated the preview. **Escape** kept the previous selection in each menu. |
| Simulated preview | **Five positions · Conflict** with **Standard** predicted a 1.254 dB increase in error at **20 cm right**. Switching to **Five positions · Shared peaks** cleared the warning. |
| Visible stability | Images stayed stable within each sample series. There were 26 samples per menu, 10 of the preview and 10 of the dashboard. The app stayed responsive and Windows logged no matching crash or hang. Sampling can miss brief changes. |
| Installed modules, offscreen | All 12 focused tests passed. Source (60 frames), Profile (61 frames) and the idle dashboard (598 frames over 60 seconds) each stayed stable. |

The [release workflow](https://github.com/fantuz/adamaudio-controller/actions/runs/50817753497) passed all eight jobs. Separate Windows Sandbox checks covered a [clean install](https://github.com/fantuz/adamaudio-controller/issues/182#issuecomment-7915222205) and an [upgrade](https://github.com/fantuz/adamaudio-controller/issues/182#issuecomment-7915600852). All 378 installed files matched the verified Windows x64 ZIP. The [five-scale automated retest](https://github.com/fantuz/adamaudio-controller/issues/181#issuecomment-7915576855) matched all 30 installed menu captures to the source runs.

The [results sheet](VALIDATION-v3.3.1.csv) retains the v3.3.0 clipping failure and the initial macOS runner allocation block. Windows ARM64 installer execution, physical monitors and restoration, microphone, playback and live integrations remain **NOT RUN**.

## v3.3.0 verification

[Results sheet](VALIDATION-v3.3.0.csv) · [Release and installed results #179](https://github.com/fantuz/adamaudio-controller/issues/179) · [Deferred A7V checks](VALIDATION-v3.3.0-A7V.csv)

Follow the isolation and startup procedure for [v3.2](#v320-verification). Use a fresh Windows Sandbox desktop with external networking, microphone, camera, printer and clipboard redirection disabled. Use generated inputs and loopback only. Repeat the source checks below and the previous browser, CLI scenario, Studio and packaging checks. Use separate native Windows and offscreen processes at **100%, 125%, 150%, 175% and 200%**. Open native menus only with the guest desktop connected.

| Area | How to check the result |
| --- | --- |
| [EQ validation](EQ.md#validate-eq-at-held-out-positions) | Omit each of five positions in turn for both strategies. Compare predicted error independently within 0.01 dB. Check contradictory and identical traces and the printable report. |
| [Take history](SURVEY.md#keep-and-replace-attempts) | Save, reopen, replace and resume interrupted work. Preserve failed attempts and original Check provenance. Try stale, duplicate and incompatible replacements. Confirm that switching sides removes the previous reminder. |
| [Diagnostic comparison](DIAGNOSTIC-COMPARISON.md) | Compare two groups of generated reports. Distinguish service, port and search evidence. Withhold missing values. Check the exported CSV for identifiers, credentials and paths. |
| [Studio backups](STUDIO.md#studio-backups) | Rehearse 1,000 recoveries. Use corrupt and newer schemas, interrupted saves and separate destinations. Compare the original bytes and ensure that recovered automation is disarmed. |
| [Automation rehearsal](AUTOMATION.md#automation-rehearsal) | Replay 100,000 synthetic events. Check simultaneous commands, stale requests, disarm and deterministic results. Do not open a real port or MIDI device. |
| [Desktop](DESKTOP.md) | At each scale check keyboard movement, menus, focus, labels, clipping, timed status and stable frames. Replay the same Discovery lab timeline twice, then change a setting. Only the changed data should update. |

Run the [source commands below](#v320-verification) from this revision. The endurance defaults now cover 250,000 linked half-steps in 50 Demo sessions, a one-hour dashboard run with 120 Tools cycles, 1,000 HTTPS starts and 2,000 virtual phone sessions. Add these exercises.

```sh
python -m tests.stress_rehearsal
python -m tests.stress_workbench
python -m unittest -v tests.test_eqvalidationui tests.test_retakehistoryui tests.test_diagnosticdiffui tests.test_rehearsalui tests.test_studiorecoveryui tests.test_desktop_access
python -m unittest -v tests.test_qualification_popups tests.test_connection_contrast tests.test_pairreview_contrast tests.test_file_dialogs
```

For [#74](https://github.com/fantuz/adamaudio-controller/issues/74), repeat the Workbench suite ten times with `ADAM_TEST_DIAGNOSTICS=1`. Record the ordinary timing separately. The forced delay must miss the original eight-second deadline, drain the worker, close history and restore the test state. In a separate exercise add 1.01 seconds per commit. The interrupted A8H rehearsal and restore must retain eight entries in six commits and still finish within eight seconds. Inject a failure on either baseline insert and verify that both roll back before the first change. The [unforced Windows x64 trace](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7901329073) recorded 7,146 ms in history operations and one millisecond from signal to delivery. It does not distinguish slow storage from host scheduling. [PR #149](https://github.com/fantuz/adamaudio-controller/pull/149) is a historical comparison for this path.

Compare the published Windows x64 payload with the portable ZIP, retain an isolated v3.2.0 profile through upgrade, then repeat the focused tests against installed modules. Report image sampling separately from a human viewing the desktop. Physical monitor control, phone, MIDI devices, live Home Assistant, microphone and playback remain **NOT RUN**.

### v3.3.0 failure and retest record

- A development snapshot predated the release notes. The package matrix correctly rejected it. The subsequent suite includes the versioned notes and the missing-package negative test.
- Changing a reused Check previously changed eligibility for older takes. The original Check must precede the affected measurements. A replacement never turns earlier failed evidence into a pass. Repeated non-flat data cannot establish independent consistency.
- The first Studio retention logic counted damaged revisions. A failed save could also affect retention. The new tests verify valid revisions, interrupted saves and a disarmed independent copy. The original workspace is preserved.
- On [Windows x64](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7901527730), history operations took 7,146 ms in an 8,219 ms rehearsal. At 1.01 seconds added per commit, the previous code missed the deadline at 8,221 ms. Stereo baseline entries now share one transaction. The first write includes the database schema. Tests verify all eight entries in six commits, rollback of either failed insert and unchanged full synchronization. The intentional 8.15-second stall must still time out, release both locks and verify both simulated channels.
- A disconnected Windows Sandbox display prevented native popups from opening. After reconnection, replay still changed the Discovery lab scrollbar on a short screen at 200% in five of six trials. Avoiding duplicate table updates alone was insufficient. Services showed the same change in six of fourteen trials. The pointer crossed the scrollbar during resizing while the scroll position stayed fixed. Both dialogs now use a steady scrollbar. Keep the whole-window pixel checks, original delays and a separate short-window keyboard test.

Use [the release record](https://github.com/fantuz/adamaudio-controller/issues/179) for the tested revisions, timing data and final counts. Sampling does not measure display behavior between frames.

## v3.2.0 verification

[Results sheet](VALIDATION-v3.2.0.csv) · [Demo sign-off](#v320-demo-sign-off) · [Release and installed results](https://github.com/fantuz/adamaudio-controller/issues/170) · [Deferred A7V checks](VALIDATION-v3.2.0-A7V.csv)

Use a clean Windows Sandbox with external networking, audio and video inputs, printer and clipboard redirection disabled. Use a read-only input folder, separate results and guest-local preferences. Begin in Demo. Run the [v3.1 checks](#v310-verification) and the following additions. Use separate processes for offscreen and native Qt at 100%, 125%, 150% and 200%. Confirm an active guest desktop before opening native popups.

| Scope | Pass condition |
| --- | --- |
| [Discovery lab](DISCOVERY-LAB.md) | Replay every case and adapter. Verify the search cutoff, one retry after a new allow rule, duplicate suppression, separate direct reads, timeout exhaustion and immediate stop on identity mismatch. No sockets or writes. |
| [Services & Security](SERVICE-CHECKS.md) | Run 125 starts for each of four services. Check denial before authentication, 500 distinct keys and certificates, cleanup, occupied ports, private reports, template mismatches and preservation of a running listener. |
| [Virtual phone](VIRTUAL-PHONE.md) | Run 100 rounds of ten scenarios. Expect 200 deliveries, 500 recoveries and 300 intentional blocks. Check the lost-reply deadline, display receipt, one delivery per accepted transfer and zero network or audio calls. |
| [Retakes](SURVEY.md) | Withhold bad and reused inputs. Separate changed conditions, mismatches and missing work. Select an indicated task without altering takes or starting a measurement. |
| [Listening area](SURVEY-MAP.md) | Verify 24 bands, five matching positions, separate sides, range changes, possible peaks and dips, confidence, withheld data and protected HTML and CSV output. |
| UI | At all four scales, exercise popup selection, narrow layouts, legible spin fields, keyboard focus and stable frames. Verify 100,000 half-steps in 50 Demo sessions. Sample the dashboard for 30 minutes, opening Tools every 30 seconds. Check command count, focus and identical images after closing Tools. |

Run the following from the repository root with development dependencies installed. The endurance command uses real elapsed time. Frame sampling cannot prove absence of visible flicker between samples.

```sh
python -m ruff check .
python run.py --smoke-test
python run_cli.py --version
python -m unittest discover -s tests -v
python -m tests.stress_demo
python -m tests.stress_studiolab
python -m tests.stress_https
python -m tests.stress_virtualphone
python -m tests.stress_interface
python -m unittest -v tests.test_discoverylabui tests.test_virtualphoneui tests.test_servicetestui tests.test_surveyinsightsui tests.test_toolswindow
node tests/phone_browser.mjs
node tests/remote_browser.mjs
```

### Workbench timeout review

At v3.2.0, [#74](https://github.com/fantuz/adamaudio-controller/issues/74) was still open. See the later [Workbench review](#workbench-review). The tests adapt [PR #149](https://github.com/fantuz/adamaudio-controller/pull/149) to time the full click through queued GUI delivery. Set `ADAM_TEST_DIAGNOSTICS=1` and run `python -m unittest -v tests.test_workbench`. The normal A8H request has eight seconds. Two forced delays must miss their 20 ms deadline, then drain within a separate cleanup budget. Verify one completion signal, two released locks, removal of temporary state and exact restoration of both sides. A late success cannot turn the missed deadline into a pass.

### Failure and retest history

- Large fallback fonts and resizing initially clipped Discovery lab and changed its timeline after replay. Reflowing the selectors and rows fixed the local checks. At native 200%, the timeline still had only 19 pixels for a 35-pixel row, and the survey test requested 1,000 pixels where Windows allowed 762. The lab now scrolls above a fixed footer. The survey test fits its wide pass to the available screen and still exercises the 575-pixel width.
- Reviewing native captures revealed pale Discovery lab inputs on white. The painted contrast test reproduced 1:1 before explicit colors. All 21 new desktop checks passed separately at each of the four scales on native and offscreen Qt after correction.
- Initial service shutdown testing exposed a late worker callback. Results now travel through a queue. Phone timing tests caught a lost reply charging an extra round trip. At 400 ms one-way delay the first timeout now costs exactly 20 seconds. See [#165](https://github.com/fantuz/adamaudio-controller/issues/165) and [#166](https://github.com/fantuz/adamaudio-controller/issues/166).
- The first full Windows Sandbox suite passed 1,480 tests, but the separate startup check failed there and in Linux builds because it expected four survey tabs. It now checks all six, including the identity of both new pages, and constructs the new tools with no active service. Isolated Windows startup passed on retest.

The [Windows Sandbox run](https://github.com/fantuz/adamaudio-controller/issues/170#issuecomment-7892924446) passed 1,481 tests, all 256 native and offscreen dialog checks and 196 fallback checks. The 30-minute run retained focus and identical dashboard images across 1,759 samples and 60 keyboard cycles. The [tagged sheet](https://github.com/fantuz/adamaudio-controller/blob/v3.2.0/docs/VALIDATION-v3.2.0.csv) recorded 27 passes before publication. The [release record](https://github.com/fantuz/adamaudio-controller/issues/170#issuecomment-7894094143) verified the remaining 11 build, package and installation cases, bringing the release total to 38 passes and 9 deferrals.

### v3.2.0 Demo sign-off

**[D3 passed on 21 December 2026](https://github.com/fantuz/adamaudio-controller/issues/170#issuecomment-7899976953).** After the upgrade from v3.1.0 to v3.2.0 (`387115a3a022`), the user confirmed normal A7V Demo operation on Windows x64 with no visible flicker or Python crashes. The [results sheet](VALIDATION-v3.2.0.csv) now records **39 passed and 8 deferred**.

| Evidence | Observation |
| --- | --- |
| Installed application | All 378 files matched the verified ZIP. All 156 focused tests against installed modules passed without skips. Windows recorded no matching application errors, hangs or crash reports during the check. |
| Discovery lab and Virtual phone | The lab rejected a simulated replacement Right monitor and verified the original pair after reset. The virtual phone delivered once in a normal run and once after recovering a missing display receipt. |
| Services & Security | All four temporary HTTPS services verified access and key rotation on loopback. Selecting port 8765 twice flagged both rows. Restoring Studio to 8766 cleared the warnings and all four checks passed again. |
| Retakes | The 20-take Guided example produced 24 recommendations. Selecting Left, After, 20 cm forward filled in Capture without starting a recording or changing the take count. |
| Listening area | Each side showed 24 bands at five positions. Independent calculations matched all 240 CSV rows and 48 printable HTML rows. While reviewing Right, the footer kept the previous Left retake reminder until the next notification. The selected side, values and exports were correct. |
| Desktop | Page Up, Page Down, Home and End moved focus through Tools. Ten idle captures matched within each of six views. A separate offscreen run produced 603 unchanged dashboard samples over 60.016 seconds with stable focus and no unexpected commands. |

An extra dashboard run was **inconclusive**. One frame changed before minimization interrupted capture, and user input prevented the retry. The 60 completed visible samples exclude that run. Sampling cannot rule out flicker between observations.

Windows ARM64 installer execution, physical monitors, separate Left and Right restoration, microphone and playback, physical MIDI, live Home Assistant and physical phone checks remain **NOT RUN**. All [22 A7V hardware cases](VALIDATION-v3.2.0-A7V.csv) remain deferred under [#160](https://github.com/fantuz/adamaudio-controller/issues/160).

## v3.1.0 verification

[Software results](VALIDATION-v3.1.0.csv) · [Deferred A7V tests](VALIDATION-v3.1.0-A7V.csv) · [Release evidence](https://github.com/fantuz/adamaudio-controller/issues/161)

Start with isolated preferences, a Demo pair and all services stopped. Use Windows Sandbox with external networking, audio and video input, printer and clipboard redirection disabled. Use loopback for TLS. Leave the host installation and trust settings alone.

| Check | Required result |
| --- | --- |
| [LAN details](LAN-DIAGNOSTICS.md) | Use simulated adapters and delayed advertisements. Confirm cancellation, anonymized results, separate direct verification and rejection of changed identities. A failed connection followed by opening Explorer must send no automatic request. |
| [Reconnection](LAN-DIAGNOSTICS.md#recover-a-verified-connection) | Simulate a timeout on the second identity and a stale reply. Exhaust the wait budget, cancel during a wait and verify recovery with the original pair. No replay or automatic editing. |
| [Observation](QUALIFICATION.md) | Rehearse missed and successful LED checks. The countdown cannot issue commands. A visual pass requires separate observation, readback and fresh restoration evidence. Review previous attempts. |
| [Changes](NETWORK-HEALTH.md) | Check consecutive notification batches, polling and unavailable trim. Confirm that missing readings do not count as setting changes. Inspect redacted exports. |
| [Phone](CONNECTION-CHECKS.md) | Run both browser simulations. Reject stale display receipts. A served selection must remain unconfirmed until the page acknowledges it. |
| [Readiness](SURVEY.md) | Compare two matching Demo snapshots. Change one condition, swap identities and delay a response. Rehearse drift, noise, clipping and interruption with no audio device. |
| [HTTPS](HTTPS.md) | Check four independent listener keys, verified loopback connections, rejected plaintext, wrong-host and untrusted clients, missing credentials, public export and key rotation. |

Run the full suite and both browser simulations. Repeat the [native dialog checks](#v301-dialogs) at 100%, 125%, 150% and 200%. Check the new discovery and readback selectors too. Review the first, middle and last selection of each case list before scrolling. Confirm that the last row fits even at 200% on a short desktop.

### Retests

The [preflight record](https://github.com/fantuz/adamaudio-controller/issues/161#issuecomment-7888622129) covers the earlier 1,427-test snapshot. The next run passed 1,432 tests. A visual review then found a light interval editor on Windows. A dark field, revised heading layout and a new contrast test passed in the revised dialog. The survey comparison also uses a dark scrollbar. An initial preview timed out while waiting for the analysis worker and the helper shut down too early. The retest yielded to the worker while processing events and waited for completion before closing.

Earlier checks caught a wide adapter selector, a clipped final adapter row, an unsolicited Explorer read after a failed simulated connection, repeated redraws on unchanged background reads and two attribution errors in the change history. The regressions cover these cases. The first local TLS runner lacked the project's cryptography and QR packages. The rerun used the isolated dependencies.

The revised list initially passed offscreen but the Windows 200% run still clipped H18. Its last pixel was 199 in a viewport ending at 190 or 188. Starting at the last item could hide H09. The popup now extends over the selector when needed to keep complete rows on screen. The targeted native rerun passed all three popup tests. Keep the initial failure alongside the four-scale matrix.

The [pre-CI source snapshot](https://github.com/fantuz/adamaudio-controller/issues/161#issuecomment-7888776173) passed 1,433 tests in Windows Sandbox. One 100% native Operator result popup closed during a concurrent preview. The exact cause is unknown. Running each native window separately passed 11 checks per scale and two additional 100% runs. The same 11 checks passed offscreen at all four scales, with 49 further regression checks per scale. See [the tracker](https://github.com/fantuz/adamaudio-controller/issues/161) for checks that require hosted builds or published packages.

Windows and Linux CI then exposed a [60-second timing error](https://github.com/fantuz/adamaudio-controller/issues/161#issuecomment-7888989020). With a start of 4.002 s, subtracting it from 64.002 s rounded the result below 60 s. Compare the clock to the deadline directly for snapshot age, delayed reads and phone display receipts. Four checks reproduced the failure. All 19 focused tests passed after the fix. The [corrected source run](https://github.com/fantuz/adamaudio-controller/issues/161#issuecomment-7889088908) passed 1,433 tests. The [display retest](https://github.com/fantuz/adamaudio-controller/issues/161#issuecomment-7888889236) records the separate Sandbox disconnect and recovery.

### v3.1.0 Demo sign-off

**[D3 passed on 20 December 2026](https://github.com/fantuz/adamaudio-controller/issues/161#issuecomment-7890862852).** After upgrading from v3.0.1 to v3.1.0 (`9656c0622781`), the user confirmed normal A7V Demo operation on Windows x64 with no visible flicker or Python crashes. At [release sign-off](https://github.com/fantuz/adamaudio-controller/issues/161#issuecomment-7889941019), 32 cases had passed and 9 were deferred. The [updated results](VALIDATION-v3.1.0.csv) now show **33 passed and 8 deferred**.

| Evidence | Observation |
| --- | --- |
| Installed software | All 378 payload files matched the release ZIP. The 94 installed checks and 26 additional web checks passed without skips. Four HTTPS listeners used distinct keys on loopback. |
| Visible Demo | The observation countdown finished with zero hardware entries. Change history showed separate mute and Desk events. The phone panel stayed in no-audio mode. Readiness compared both snapshots and flagged simulated drift, noise, clipping and interruption. |
| LAN and phone | The LAN details click was blocked before any scan. Discovery and reconnection used simulated monitors. A loopback client verified phone confirmation expiry and recovery. |
| Visible stability | All 66 frames were stable within five separate sampling intervals totaling 23.006 seconds. A longer live capture was inconclusive when the inspection connection dropped. Windows logged no matching controller or Python crashes or hangs during the session. |
| Offscreen stability | The first test tried to focus Rear panel before the Demo pair was ready. After waiting for the button to become available, 600 frames matched over 60.015 seconds with no focus changes. |

### Physical work deferred

The [22-check plan](https://github.com/fantuz/adamaudio-controller/issues/160) is independent of the 26-case qualification log. Keep the earlier bench outcomes intact. Future operators must recheck identity, baseline, source isolation and permissions. Verify each side separately. Never interrupt an active write. Power cycling, physical phones, microphone and playback are outside this session.

## v3.0.1 dialogs

[Original v3.0.0 defects](https://github.com/fantuz/adamaudio-controller/issues/150) · [Results](VALIDATION-v3.0.1.csv) · [Release verification](https://github.com/fantuz/adamaudio-controller/issues/151)

The [Windows Sandbox source run](https://github.com/fantuz/adamaudio-controller/issues/151#issuecomment-7878826236) passed 1,393 tests. The separate dialog matrix passed 10 checks per scale on both Windows and offscreen Qt. At 200%, an early test tried to capture the phone hint below the viewport. The [retest](https://github.com/fantuz/adamaudio-controller/issues/150#issuecomment-7878772336) scrolled it into view and verified its contrast on both desktop palettes. At [release sign-off](https://github.com/fantuz/adamaudio-controller/issues/151#issuecomment-7879741684), 26 cases had passed and 8 were deferred.

### Windows x64 A7V Demo validation

**[D3 passed on 20 December 2026](https://github.com/fantuz/adamaudio-controller/issues/151#issuecomment-7880011978).** After the upgrade from v3.0.0 to v3.0.1 (`555e926`), the user confirmed normal operation, all three visual fixes and no visible flicker or Python crashes. The results now total **27 passed and 7 deferred**. Microphone and playback remain **NOT RUN**.

The [separate installed checks](https://github.com/fantuz/adamaudio-controller/issues/150#issuecomment-7879982575) matched all 378 installed files against the desktop ZIP and passed 56 packaged tests. All six Hardware qualification menus showed the last row in full. Both Connection checks tabs were readable. The empty Operation history header stayed dark past the Right column. The isolated suite also covered a populated table.

The first dashboard sample was inconclusive. It included pointer movement and 25 changes across 288 frames. On repeat, all 360 frames were identical over 62.8 seconds. Across 74 frames from four dialog views, no view changed while idle. Sampling can miss brief changes. Windows logged no ADAM Controller or Python crashes or hangs during the check.

### Repeat the dialog checks

Start in A7V Demo with services stopped. Use the controller theme. Run the following command in a fresh process at each `QT_SCALE_FACTOR` of 1, 1.25, 1.5 and 2. Set `QT_QPA_PLATFORM` to `offscreen` first, then `windows` on an active Windows desktop. Repeat with the installed modules. Keep the microphone and playback off.

```sh
python -m unittest -v tests.test_qualification_popups tests.test_connection_contrast tests.test_pairreview_contrast tests.test_file_dialogs
```

1. Under **Tools → Diagnostics → Hardware qualification**, inspect phase, case, monitor, result, evidence and export format. Check all three case lists, including the ten reversible checks. At each opening, compare the first and last row bounds with the viewport before scrolling. Verify Escape returns focus without changing the value. Select the last item and return to the first with both keyboard and pointer. Record a deferred attempt and check “1 entry”, then “2 entries” after a second attempt.
2. Under **Tools → Automation → Connection checks**, switch from Services to Phone and back. Inspect the tabs, status, hints, address, port and certificate fields on both light and dark desktop palettes. Require at least 4.5:1 contrast for normal and selected text. Leave pairing stopped.
3. Under **Tools → Studio → Snapshot & recovery → Operation history**, inspect the unused space after the last column with no entries and with a simulated operation. It should match the section fill across the full width. Verify that the columns still fit their contents.
4. Repeat the [file and input dialog checks](#file-and-input-dialog-contrast). Record native interaction separately from offscreen rendering, human observation and device testing.

### Windows reference views

These captures use native Qt widgets at 100% scale in Windows Sandbox with synthetic data. The original v3.0.0 menus hid 12 logical pixels of the final row at this scale. Check the lower edge of **Deferred** before moving the selection.

![Evidence menu showing the complete Deferred row](../assets/qualification-evidence-301.png)

The phone form should remain legible with no invitation active. Check the two certificate placeholders, port number and help text.

![Phone tab with readable certificate fields and pairing stopped](../assets/connection-phone-301.png)

The header should continue to the right edge after the final status column, regardless of whether the history contains entries.

![One simulated operation with a continuous dark header](../assets/operation-history-301.png)

## v3.0.0 monitor qualification

The [isolated source run](https://github.com/fantuz/adamaudio-controller/issues/144#issuecomment-7876316097) passed 1,387 tests on Windows x64, including 46 in the five new modules. Six Windows layout failures with fallback fonts led to a revised action grid and responsive qualification form. The retest passed 41 checks per scale, plus 192 frame and focus comparisons each for Studio and Survey. A [separate read-only test](https://github.com/fantuz/adamaudio-controller/issues/143#issuecomment-7876321085) found that fast replies could appear as zero milliseconds on Windows. After switching the duration measurement to a high-resolution timer, both A7Vs completed a five-minute retest with no timeouts. Direct connection worked. Automatic discovery missed both monitors on that network.

The CSV captures the source checkpoint. Use [#144](https://github.com/fantuz/adamaudio-controller/issues/144) for subsequent workflow runs, package and upgrade results, and [#143](https://github.com/fantuz/adamaudio-controller/issues/143) for individual hardware checks.

Start in Demo with separate preferences. Run the full test suite and the focused modules `tests.test_qualification`, `tests.test_qualificationui`, `tests.test_pairreview`, `tests.test_networkhealth` and `tests.test_connectionchecks`. Check all four display scales. Exercise each of the following before collecting live readings.

1. Open [Hardware qualification](QUALIFICATION.md). Record independent simulated outcomes, retain a failed attempt and its retest, reopen privately and check all three report formats for identifying data.
2. Save a [private snapshot](PAIR-RECOVERY.md). Check wrong identities, a missing read, an interrupted operation and a fresh comparison. No review action may replay an edit.
3. Open [Network health](NETWORK-HEALTH.md). Compare fresh, stale and interrupted readings. Rehearse simultaneous edits and verify that a stale panel cannot overwrite newer settings.
4. Check [local integrations](CONNECTION-CHECKS.md) when stopped, stale and fresh. On loopback, reject an invalid invitation, pair once and verify the selection. Reject audio uploads in check-only mode. Close the window and confirm the listener stops.

The [results sheet](VALIDATION-v3.0.0.csv) and [release tracker](https://github.com/fantuz/adamaudio-controller/issues/144) distinguish the candidate, native jobs and published downloads. Record H01–H26, recovery per side and limitations in [the A7V bench record](https://github.com/fantuz/adamaudio-controller/issues/143). Check cabinet identity, mute or disconnect the source upstream and preserve each current baseline before authorized edits. Disconnect Ethernet only when idle after restoration. Use simulation for mid-write loss. No microphone or playback in this run.

## v2.9.0 verification plans

On 19 December 2026 the [published build](https://github.com/fantuz/adamaudio-controller/actions/runs/50523409143) at `ab9ba12` passed 1,341 tests per platform on Windows, macOS and Linux x64 and ARM64. Both Windows installers built. Windows x64 passed installation, repair and uninstall. [Public verification](https://github.com/fantuz/adamaudio-controller/issues/127#issuecomment-7872600955) covered 14 packages, 14 aliases, the manifest and all 29 checksum entries. Separate downloads verified the Windows x64 installer, desktop ZIP, CLI ZIP and metadata.

The [isolated Windows run](https://github.com/fantuz/adamaudio-controller/issues/127#issuecomment-7871799629) included 46 focused checks and 24 higher-scale cases. The [Windows x64 upgrade](https://github.com/fantuz/adamaudio-controller/issues/127#issuecomment-7872665267) preserved the project, Guided survey and preferences. All 378 files matched the published ZIP. All 459 tests passed in 49.459 s across 120 installed modules. The desktop and both CLIs produced matching plans from v2.8.0 exports. Automated Windows interaction passed at four scales. Human and physical verification were **NOT RUN** at publication.

After publication, a [read-only A7V check](A7V-HARDWARE.md#v290-read-only-follow-up) verified two independent firmware readings, panel stability and the saved positions. [Paired controls](A7V-HARDWARE.md#v290-paired-controls) and a [Right-only brightness restore](A7V-HARDWARE.md#v290-brightness-backup-and-restore) then passed the scoped LAN checks. The [post-release sheet](VALIDATION-v2.9.0-A7V.csv) records each recovery check, the read-only retry and the inconclusive visual comparison at 128. Full H1–H4 coverage and acoustic testing remain open.

[Release tracker](https://github.com/fantuz/adamaudio-controller/issues/127) · [Results](VALIDATION-v2.9.0.csv) · [Planner guide](VERIFICATION-PLAN.md)

Run `python -m unittest -v tests.test_verificationplan tests.test_verificationplan_cli tests.test_verificationplanui tests.test_plan_integration` in the isolated test environment. Check Windows keyboard navigation, readable labels, focus and narrow layouts at 100%, 125%, 150% and 200%.

1. From the disconnected controller, open **Tools → Diagnostics → Verification plan…**. Confirm that the example is available only with Demo enabled and no live connection. Compare desktop and CLI output for the same two saved inventories.
2. Try the Demo pair. Expect the first application to match, the second to differ and both bootloaders to match. Review Slot 1 and flag a different step in Slot 2. Confirm independent progress and unchanged **Hardware NOT RUN**.
3. Verify the model-specific steps for baseline only, expired evidence, missing or reordered slots, a different source, Sub PRO and an unknown model. No checklist may initiate a device operation.
4. Verify cancellation and malformed data leave the previous plan in place. Save both formats. Check existing files are protected and replacing either input clears all marks.
5. Repeat with v2.8.0 exports on the installed release. Validate the standalone and installed CLIs, printable text, JSON, Windows interactions and retained prior project separately from physical and human checks.

## v2.8.0 firmware comparison

On 19 December 2026 the [published build](https://github.com/fantuz/adamaudio-controller/actions/runs/50516584095) at `f952827` passed 1,320 tests per platform on Windows, macOS and Linux x64 and ARM64. Both Windows installers built. Windows x64 passed installation, repair and uninstall. [Public verification](https://github.com/fantuz/adamaudio-controller/issues/124#issuecomment-7871713386) covered 14 packages, 14 aliases, the manifest and all 29 checksum entries. Separate downloads verified the Windows x64 installer, desktop ZIP, CLI ZIP and metadata.

The [final source retest](https://github.com/fantuz/adamaudio-controller/issues/124#issuecomment-7870970108) included the new contrast and component range checks. The [Windows x64 upgrade](https://github.com/fantuz/adamaudio-controller/issues/124#issuecomment-7871725147) preserved the project, Guided survey and preferences. All 378 files matched the published ZIP. All 438 tests passed in 49.949 s across 118 installed modules. The desktop and both CLIs produced matching comparisons from v2.7.0 exports. Automated Windows interaction passed at four scales. Human and physical verification remain **NOT RUN**.

[Release tracker](https://github.com/fantuz/adamaudio-controller/issues/124) · [Results](VALIDATION-v2.8.0.csv) · [Comparison guide](INVENTORY-PREVIEW.md#compare-firmware-reports)

Run `python -m unittest -v tests.test_inventoryfile tests.test_inventorydiff tests.test_inventory_cli tests.test_inventory_compare_ui` in the isolated test environment. Repeat the UI cases at 100%, 125%, 150% and 200%.

1. Read v2.7 inventory files for single slots and pairs. Accept valid input padded to 65,536 bytes. Reject one more byte, duplicate fields, malformed data, unsupported fields or a date inconsistent with its ID. Recover with a valid file.
2. Compare two synthetic A7V slots. Change only the second application and check that Slot 1 still matches and both bootloaders match. Try a missing slot, an unknown profile, a Sub PRO bootloader, different sources and fault replay. Never infer identity from a matching model.
3. Check **Open before…**, **Open after…**, **Use current**, keyboard switching, narrow layout and protected export. Keep the original selection on cancellation or rejected input. Check both tab states and the summary on a light desktop for at least 4.5:1 text contrast.
4. Advance the current observation to 60 seconds while choosing a save path. The exported comparison must hide expired versions and retain the earlier file unchanged. Confirm matching output from the CLI for two saved files.
5. After upgrading Windows x64 from v2.7.0, repeat with actual v2.7 inventory exports and compare the two packaged CLIs and desktop. Keep human observations and physical firmware checks separate.

The [initial Windows display failure](https://github.com/fantuz/adamaudio-controller/issues/123#issuecomment-7870809087) was visible in captured frames despite passing interaction checks. The first regression sampled a near-white selected tab on a light desktop. With explicit dark surfaces and focus styling, 78 focused tests and 51 additional interface checks passed. Both standard and narrow windows passed the scripted workflow at all four scales.

The [bootloader boundary test](https://github.com/fantuz/adamaudio-controller/issues/123#issuecomment-7870875526) caught an out-of-range component and a secondary error in the test helper. Each component now follows the decoder’s unsigned 32-bit range and decimal format. The focused retest passed all 26 cases. Keep zero, maximum, overflow and leading-zero examples in the reader tests.

## v2.7.0 inventory verification

On 19 December 2026 the [published build](https://github.com/fantuz/adamaudio-controller/actions/runs/50504793036) at `a228f97` passed all 1,295 tests on each of the six Windows, Linux and macOS x64 and ARM64 targets. Both Windows installers built. Only x64 installation was exercised. The [public inventory](https://github.com/fantuz/adamaudio-controller/issues/119#issuecomment-7869950280) matched 14 versioned packages, 14 aliases, the manifest and 29 checksum entries. Independent downloads covered Windows x64 Setup, desktop ZIP, CLI ZIP and both metadata files.

The [Windows Sandbox retest](https://github.com/fantuz/adamaudio-controller/issues/119#issuecomment-7868782542) includes the [dashboard regression](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7868707121) and [recovery](https://github.com/fantuz/adamaudio-controller/issues/102#issuecomment-7868723884). An expired Device information read had cleared Inventory while the dashboard kept a cached build. The dashboard now clears the cache and counts one failure. It preserves the separate UDP counters. [Windows ARM64 traces](https://github.com/fantuz/adamaudio-controller/issues/118#issuecomment-7869056963) confirm the A77H brightness edit and restore passed with the five-second deadline unchanged.

The [installed x64 retest](https://github.com/fantuz/adamaudio-controller/issues/119#issuecomment-7869983106) upgraded from v2.6.2. Registration, 378 files, preferences, the original project and Guided survey, startup and CLI parity passed. All 413 tests against 115 installed modules passed in 49.164 s. At 125%, 150% and 200%, the 20 inventory, four file picker and three popup cases passed again. The 100% cases are included in the 413. Scripted Windows interaction exercised both simulated A7V slots, the Sub8 PRO profile, replay, guide and export at all four scales. Human observation, real hardware, phone pairing, microphone and playback remain **NOT RUN**.

[Release checks](https://github.com/fantuz/adamaudio-controller/issues/119) · [Results](VALIDATION-v2.7.0.csv) · [Inventory procedure](#firmware-inventory-and-replay) · [Brightness timing](#demo-brightness-and-history-timing)

Run the inventory sequence at 100%, 125%, 150% and 200% on Windows. Repeat against the installed application modules after upgrading from v2.6.2. Confirm the previous project, Guided survey and Demo preference survive the upgrade. Keep automated interaction, human observation and physical testing separate.

## v2.6.2 dialog verification

The [published build](https://github.com/fantuz/adamaudio-controller/actions/runs/50490786312) passed 1,275 tests per platform across Windows, macOS and Linux x64 and ARM64. Both Windows installers built. The x64 runner exercised installation, startup, repair and uninstall. [Public verification](https://github.com/fantuz/adamaudio-controller/issues/114#issuecomment-7867795260) covered the tag, release notes, 14 packages, 14 aliases, manifest and 29 checksums. Windows x64 Setup and both x64 ZIPs also passed independent download and hash checks.

The [isolated Windows x64 upgrade](https://github.com/fantuz/adamaudio-controller/issues/114#issuecomment-7867833493) from v2.6.1 preserved preferences, the project and Guided survey. All 378 installed files matched the desktop ZIP. The installed and portable command-line tools agreed. The initial 100% scale run passed 391 tests in 46.72 seconds against 110 installed modules. Four file and input dialog tests and three popup tests passed at each scale, including repeats at 125%, 150% and 200%. These were automated checks. Native OS picker appearance, human interaction, hardware and acoustic tests remain **NOT RUN**.

The release candidate passed the [shared dialog checks](https://github.com/fantuz/adamaudio-controller/issues/114#issuecomment-7867217104) on an isolated Windows x64 desktop. At 100%, 125%, 150% and 200%, 32 focused cases, 135 renders and 12 keyboard and pointer cases passed. File text measured 14.53:1 and the lowest selected text sample measured 4.74:1. On six Studio tabs, 192 offscreen comparisons at 979 × 638 logical pixels held focus and static content during polling (16.344 seconds of sampling).

The [first source archive](https://github.com/fantuz/adamaudio-controller/issues/114#issuecomment-7867257078) omitted the release notes. The package test detected the missing file. The rebuilt archive added the notes, README, roadmap and coverage updates. Application and test code stayed identical. The [results sheet](VALIDATION-v2.6.2.csv) separates both attempts from the [publication and upgrade checks](https://github.com/fantuz/adamaudio-controller/issues/114).

## File and input dialog contrast

On a light desktop, start in Demo and open **Analysis & calibration → Live meter → Mic file → Mic response · subtract dB**. Leave the microphone off. Use a temporary folder with a subfolder and a sample `.cal` file. The [original failure](https://github.com/fantuz/adamaudio-controller/issues/112#issuecomment-7860784819) paired light application text with white system backgrounds in Qt dialogs.

1. Check the first frame and the settled view. Inspect the sidebar, column headers, file list, filename and both dropdowns. Switch between Details and List. Select text and a file, then use Tab and Shift+Tab to check focus. Escape must cancel the import.
2. Repeat with Save and folder selection. Verify the returned paths and change the file filter. Cancel a save and check that no file appeared. Inspect **Rename response** and **Front LED brightness** in Demo and cancel both.
3. Run `python -m unittest tests.test_file_dialogs -v` at 100%, 125%, 150% and 200% using `QT_SCALE_FACTOR` values 1, 1.25, 1.5 and 2. On Windows, run with both `QT_QPA_PLATFORM=windows` and `offscreen`. Require at least 4.5:1 contrast for normal and selected text. The tests force Qt widgets so the desktop's choice of native picker cannot mask a regression.

The [results sheet](VALIDATION-file-dialogs.csv) records the baseline and [retest across five window styles](https://github.com/fantuz/adamaudio-controller/issues/112#issuecomment-7860869539). System-owned file dialogs retain their platform appearance and require a separate visual check.

## Published v2.6.1 software checks

The [release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.6.1) at [bbe9983](https://github.com/fantuz/adamaudio-controller/commit/bbe99839c015ec2deff80f1af004df97f0128fcb) passed 1,271 tests on each of six targets in the [published build](https://github.com/fantuz/adamaudio-controller/actions/runs/50439101300). Both Windows installers built. [Public verification](https://github.com/fantuz/adamaudio-controller/issues/107#issuecomment-7860484247) covered the tag and commit, 14 packages and their 14 aliases, metadata and 29 checksums. We independently downloaded and hashed Windows x64 Setup, the desktop ZIP and the CLI ZIP.

In a clean, isolated Windows x64 guest, [Setup upgraded v2.6.0 to v2.6.1](https://github.com/fantuz/adamaudio-controller/issues/107#issuecomment-7860514544). All 378 installed files matched. The original preferences, project and Guided survey survived. Startup and both CLI builds passed, as did 387 tests in 47.92 seconds with the application loaded from 110 installed modules. We checked three popup cases at each scale.

| Check | Original observation and retest |
| --- | --- |
| Native dropdowns | [Two disconnected attempts](https://github.com/fantuz/adamaudio-controller/issues/107#issuecomment-7860104852) failed 23 visibility assertions each at 100%. With [an active guest desktop](https://github.com/fantuz/adamaudio-controller/issues/107#issuecomment-7860137227), the same snapshot passed visibility, keyboard and pointer checks at 100%, 125%, 150% and 200%. |
| Local automation on 8766 | [The HTTP test](https://github.com/fantuz/adamaudio-controller/issues/105#issuecomment-7860136637) returned 401 without a token and 200 with it. A second bind failed. An HTTPS client received an unexpected end of file while the HTTP service remained available. The original browser failure has no confirmed cause. |
| Phone recorder | [Three loopback sessions](https://github.com/fantuz/adamaudio-controller/issues/107#issuecomment-7860018371) reached the selected measurement without microphone access. [Physical iPhone confirmation](https://github.com/fantuz/adamaudio-controller/issues/108) remains open. |
| A7V calibration | [With Demo off](https://github.com/fantuz/adamaudio-controller/issues/110#issuecomment-7860512951), the offline and simulated read-only pair checks both produced +1.50 dB from the same two REW files. The first driver sampled a routine layout refresh too early. The retest waited for it to finish and verified unchanged monitors. |
| A8H rehearsal | [31 tests](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7860033579) passed, including both simulated restores after a deliberately slow backup. The intermittent trigger remains open in [#74](https://github.com/fantuz/adamaudio-controller/issues/74). |

The [results sheet](VALIDATION-v2.6.1.csv) records **58 PASS and ten NOT RUN**. These results exclude human Demo observation, Windows ARM64 installer execution, physical devices and restores, microphone and playback, real Wi-Fi, MIDI hardware and deployed Home Assistant.

## v2.6.1 listener and recorder checks

Use Windows Sandbox x64 with networking, microphone, camera, clipboard and printer redirection disabled. Start in Demo and use loopback only. Record the scope for each row in the [results sheet](VALIDATION-v2.6.1.csv) and [tracker #107](https://github.com/fantuz/adamaudio-controller/issues/107).

1. Run `python -m unittest tests.test_automation tests.test_automationui tests.test_studioauto tests.test_osc tests.test_remote tests.test_remoteui tests.test_remotebridge tests.test_phone tests.test_surveyui`. Hold TCP and UDP ports with separate listeners. Check **NOT STARTED**, the exact service and port, keyboard focus, disabled credentials, rollback of HTTP after OSC failure, and retry on the original port. Check that the first listener remains in control.
2. At 100%, 125%, 150% and 200% check Local automation, Studio, Browser remote and Phone. Verify readable error messages, stable frames and retained focus. Keep the running countdown out of static frame comparisons. Check that **Stop** clears invitation and progress.
3. Run `node tests/phone_browser.mjs` and `node tests/remote_browser.mjs`. Check single-use links, repeated scans, strict origins, UTF-8 JSON, status and timeout messages, permission interruption, local WAV fallback and explicit uploads. Verify that microphone permission alone cannot establish a pairing.
4. Run `python -m tests.check_phone_browser` and `python -m tests.check_remote_browser --loopback`. The recorder test checks the generated certificate fingerprint, limits trust to its public key in a disposable Edge profile and exercises the actual HTTPS service. Expect **Paired**, After, Guided, Desk, Right, **Mic off** and no take. Keep real phones and audio **NOT RUN**.

5. For [CAL1](https://github.com/fantuz/adamaudio-controller/issues/110), disable Demo in temporary preferences. Block audio APIs, speaker discovery and network traffic. Run the menu checks offline and with an in-memory read-only A7V pair. Select a synthetic input without starting a stream. Verify the six analysis tabs, three survey modes, Phone, WAV, three workbench tabs and bass planning. Import two synthetic REW responses with a known +1.50 dB gap and require ±0.01 dB. Check both delay previews with matching local profiles. Wait for the normal read-only refresh on closing Layout, then compare both original snapshots. Repeat with installed application modules.

The original Firefox reset by itself does not identify the listener. The original iPhone report concerned a failed **Pair with desktop** action after page load. The earlier UI also allowed microphone use before pairing, retained a stale invitation on same-tab rescans and rejected an explicit UTF-8 JSON charset. These are independent test cases. [Issue #108](https://github.com/fantuz/adamaudio-controller/issues/108) tracks physical confirmation.

After a Sandbox display connection error, the [replacement guest](https://github.com/fantuz/adamaudio-controller/issues/107#issuecomment-7860282998) repeated all 1,271 tests in 255.716 seconds. All passed. It also repeated the five-model plans, startup, Home Assistant checks, 50,000 linked half-steps and 1,000 group commands on 32 loopback peers. No writes reached other targets.

The [v2.6.1 source run](https://github.com/fantuz/adamaudio-controller/issues/107#issuecomment-7860051699) passed all 1,271 tests in 291.437 seconds. [Listener and browser evidence](https://github.com/fantuz/adamaudio-controller/issues/107#issuecomment-7860018371) includes the initial test driver error and same-build retest. [Candidate package checks](https://github.com/fantuz/adamaudio-controller/issues/107#issuecomment-7860057909) passed 267 tests against 102 frozen modules. Release verification is recorded separately.

## Published v2.6.0 software checks

[Release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.6.0) · [Commit ffc8e1e](https://github.com/fantuz/adamaudio-controller/commit/ffc8e1e058c65961cbc19ec69eaebffbd96e12ae) · [Test results](VALIDATION-v2.6.0.csv) · [Tracker #101](https://github.com/fantuz/adamaudio-controller/issues/101)

The [final Windows Sandbox run](https://github.com/fantuz/adamaudio-controller/issues/101#issuecomment-7859047940) passed all 1,264 tests in 257.658 seconds with the fallback font. The local package passed 247 tests on 90 frozen modules. The browser manager passed 32 native checks at four scales and 63 tab and font checks without horizontal scrolling. At 100%, 227 identical samples in 60.172 seconds retained focus through 114 client polls. No human observation is inferred from these results.

Both [branch](https://github.com/fantuz/adamaudio-controller/actions/runs/50429652428) and [PR](https://github.com/fantuz/adamaudio-controller/actions/runs/50429658614) checks passed after the compact layout fix. The [release workflow](https://github.com/fantuz/adamaudio-controller/actions/runs/50431176081) passed 1,264 tests on each Windows, macOS and Linux build for x64 and ARM64. It built both installers and exercised install, repair and removal on Windows x64.

[Public artifact checks](https://github.com/fantuz/adamaudio-controller/issues/101#issuecomment-7859388191) matched the tag, notes, manifest, 14 versioned files, 14 aliases, 30 asset digests and 29 checksum entries. Independent downloads covered the manifest, checksum file, Windows x64 installer, desktop ZIP and CLI ZIP. We compared the other package hashes against GitHub metadata.

The isolated Windows x64 upgrade verified 378 files from v2.5.0 and all 378 files from v2.6.0. Preferences, Demo opt-in, model, stereo project and guided survey survived. Both CLI copies passed the same checks. The installed archives passed 380 tests on 109 modules in 48.23 seconds, including 3 popup cases repeated at each additional scale. The host installation was untouched.

The current [results sheet](VALIDATION-v2.6.0.csv) records 55 passes and ten **NOT RUN** cases. These include hands-on Demo review, ARM64 installer execution, physical speakers, mobile devices, audio, acoustics, hardware MIDI and deployed Home Assistant. The earlier v2.5.0 Demo verdict applies to that version alone.

## Browser remote verification

[Guide](REMOTE.md) · [Results](VALIDATION-v2.6.0.csv) · [Tracker #101](https://github.com/fantuz/adamaudio-controller/issues/101)

Use an isolated Windows guest with external networking, microphone, camera, clipboard and printer redirection disabled. Use Demo and loopback only. Close the browser remote before leaving the test.

1. Run `python -m unittest -v tests.test_remote tests.test_remoteui tests.test_remotebridge`. Check four browsers and refusal of a fifth, one-use pairing, expiry, permissions, revocation, endpoint isolation, strict origins, TLS and redaction. Require 10,000 simulated commands without a duplicate action or final drift.
2. Run `node tests/remote_browser.mjs` and `node tests/phone_browser.mjs`. Check stable updates, keyboard repeats, stale status, hidden tabs, uncertain responses, sequence cancellation and a separate recorder session.
3. With Edge installed in the guest, run `python -m tests.check_remote_browser --loopback`. Verify 12 viewports in three states, touch targets, rotation, focus, exact-origin pairing, approval, a mute readback and leaving. These are browser simulations. Do not count them as camera or Wi-Fi tests.
4. In A7V Demo, expect −9 and −8.5 dB initially. One linked increase gives −8.5 and −8 dB. On a fresh pair, Dim stops at −20 and −19.5 dB. Restore must reproduce both originals. Check a lowered limit and reject a one-channel mismatch. Change the model and confirm the original client loses access.
5. In Studio, target one of two A7V rooms. Check the other remains unchanged, then test a single pair and a group. Change a member while readings differ. Reject the previous request even if the on-screen summary stayed the same. Switching targets must end access.
6. At 100%, 125%, 150% and 200% inspect Pairing, Browsers and Activity, including the Automatic port label. Sample 60 seconds of idle frames at 100% with polling. Record focus, frame count and differences. Keep visible human observations under D3.

### Candidate observations

The combined Studio test on `ccf2882bc581` reached the 12 requests per second limit. The thirteenth request returned 429. The revised test checks the target type locally and retains the rate limit. A compact preview also exposed an empty Automatic port label. Restoring standard spin buttons fixed the rendering. Snapshot `60ec025386fc` passed 40 focused tests, 216 layout and focus comparisons and 225 identical idle frames over 60.172 seconds. The permanent test checks the rendered label inside the frame.

Two preliminary snapshots were staged before the release notes were added. That caused one packaging error in each run of 1,262 tests. The [complete snapshot](https://github.com/fantuz/adamaudio-controller/issues/101#issuecomment-7858915752) with the notes and the [inventory preview](INVENTORY-PREVIEW.md) passed 1,263 tests in 289.466 s. [Four-client checks](https://github.com/fantuz/adamaudio-controller/issues/101#issuecomment-7858933079) confirmed 30 actions across all five packaged Demo models.

The first [branch](https://github.com/fantuz/adamaudio-controller/actions/runs/50428773594) and [pull request](https://github.com/fantuz/adamaudio-controller/actions/runs/50428825360) checks caught a compact layout failure on both Windows architectures. The guest launcher had restored the font directory before the full suite. Clearing `QT_QPA_FONTDIR` after setup reproduced the same 46 px overflow in Pairing and 32 px in Browsers at 560 × 460. The manager now measures the address and buttons before arranging them. With both regular and fallback fonts, all eight manager tests passed and all three tabs had zero horizontal overflow. Repeat both font configurations when testing Windows.

For [#74](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7858719798), run `python -m unittest tests.test_workbench -v` with `ADAM_TEST_DIAGNOSTICS` set to the results folder. Compare wall and worker CPU time around capture, history, backup and verification. A slow backup must release its lock and restore both channels after a missed wait. The forced delay demonstrates recovery. It does not identify the cause of a spontaneous delay.

## Published v2.4.0 and v2.5.0 software checks

| Release | Windows Sandbox x64 | Native workflow | Public Windows x64 upgrade | Results |
| --- | --- | --- | --- | --- |
| [v2.4.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.4.0) · [c81eee7f](https://github.com/fantuz/adamaudio-controller/commit/c81eee7fa9c06f98617122f2e90914d905fabf92) | [1184 source tests](https://github.com/fantuz/adamaudio-controller/issues/83#issuecomment-7854715550), 71 locally packaged tests | [All six builds](https://github.com/fantuz/adamaudio-controller/actions/runs/50400948015) | [2.3.0 → 2.4.0](https://github.com/fantuz/adamaudio-controller/issues/83#issuecomment-7855458164), 378 files, 215 tests on 103 installed modules in 34.36 s | [43 passed, nine deferred](VALIDATION-v2.4.0.csv) |
| [v2.5.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.5.0) · [9c3c4170](https://github.com/fantuz/adamaudio-controller/commit/9c3c4170ea59429feb298f52259126cd1278f8b0) | [1221 source tests](https://github.com/fantuz/adamaudio-controller/issues/88#issuecomment-7854790816), 206 locally packaged tests | [All six builds](https://github.com/fantuz/adamaudio-controller/actions/runs/50404396889) | [2.4.0 → 2.5.0](https://github.com/fantuz/adamaudio-controller/issues/88#issuecomment-7855739795), 378 files, 339 tests on 105 installed modules in 43.36 s | [49 passed, eight deferred](VALIDATION-v2.5.0.csv) including [visible Demo](#installed-v250-demo-validation) |

Each release has 14 versioned packages, 14 matching aliases and two metadata files. The [v2.4.0 record](https://github.com/fantuz/adamaudio-controller/issues/83#issuecomment-7855458164) and [v2.5.0 record](https://github.com/fantuz/adamaudio-controller/issues/88#issuecomment-7855739795) link the tag and workflow to the checksums. We verified all 30 GitHub asset digests and the 29 checksum entries for each version. We downloaded and hashed the two metadata files, the Windows x64 installer, desktop ZIP and CLI ZIP independently.

Both Windows installers built. Only x64 ran the installation tests. The guest started with the public v2.3.0 installer and upgraded through both versions. At each step the installed files matched the desktop ZIP. We checked registration, Demo startup, preferences, the prior project and survey, and installed and portable CLI results. Tests loaded application modules from the installed archives with source fallback blocked. Three popup cases ran at 100%, then again at 125%, 150% and 200%.

### Failures and repeat checks

[Issue #74](https://github.com/fantuz/adamaudio-controller/issues/74) tracks both Windows observations. The first v2.4.0 publication workflow stopped before tagging when the Preferences background measured 239. After correcting the fallback, two ARM64 jobs exposed black text. [Individual label and checkbox palette checks](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7854602026) preserved the dark background and restored readable text. The same fix is in both releases. The first and settled samples and the zero-overflow assertion remain in the regression suite.

On the corrected v2.4.0 release commit, the [first Windows x64 run](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7855131879) passed Preferences and missed two A8H rehearsal deadlines. The worker reached the first save at 8,000 ms in the ordinary case. A separate guest test inserted 8.15 seconds of delay before the first save. The original timeout fired, then both simulated channels matched their baselines, both locks cleared and the temporary folder disappeared. The [unchanged hosted retry](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7855415911) passed all 1,184 tests in 219.745 seconds. The intermittent slowdown remains unexplained.

The [v2.4.0](https://github.com/fantuz/adamaudio-controller/issues/83#issuecomment-7854061469) and [v2.5.0](https://github.com/fantuz/adamaudio-controller/issues/88#issuecomment-7854129817) feature runs cover the library, automation and unchanged display paths. Later runs repeated full discovery, Preferences, install and package checks on each revised build. The sections below retain the earlier failures and the separate [shutdown correction](https://github.com/fantuz/adamaudio-controller/issues/90).

### Installed v2.5.0 Demo validation

**D3 passed on 19 December 2026.** After a direct upgrade from v2.3.0 to v2.5.0 (`9c3c417`) on Windows x64, the [user confirmed](https://github.com/fantuz/adamaudio-controller/issues/88#issuecomment-7857120861) normal operation in A7V Demo with no visible flicker or Python crashes. The [original release record](https://github.com/fantuz/adamaudio-controller/blob/fdbb084fddfb6c9865f1b147f1e99209418b6ec3/docs/VALIDATION-v2.5.0.csv) preserves the 48 earlier passes. D3 brings the [current results](VALIDATION-v2.5.0.csv) to 49 passes and eight deferred checks.

The [installed application checks](https://github.com/fantuz/adamaudio-controller/issues/88#issuecomment-7857094653) exercised ten workflows separately from the human observation. All 378 installed files matched the public desktop ZIP.

- **Project library.** Searching for `desk` found one of the three examples. Comparing the 80 Hz and 100 Hz versions exported four differences to CSV. Calibration history flagged the changed crossover and warned that earlier results might be stale. The restored copy matched the stored checksum. A summary excluded the source files, and importing a full archive added three independent copies. Rebuilding the index preserved all six entries and the named checkpoint.
- **Automation.** The same MIDI note previewed different actions in two banks. A Demo rule returned both trims to their starting values after a 0.5 dB step. The default HTTP port was busy, so the first start left both services off. After switching HTTP to a free port, the read-only OSC subscription reported the baseline, change and return. Both services stopped after testing. The two Home Assistant dashboard cards matched all 11 exported sensor names.
- **Display and stability.** Four Compare frames matched exactly over 62.3 seconds. Six dashboard samples spanned 64.1 seconds. Four follow-up comparisons found changes only at the left window edge. The other follow-up was reviewed visually. Sampling can miss brief flashes. Windows recorded no matching crash or hang events during 751 seconds of observation.

### Deferred checks

Eight checks remain **NOT RUN** for both releases. They cover Windows ARM64 Setup execution, physical monitors and subs, separate left and right restoration, live playback and microphone input, a real phone on Wi-Fi, MIDI hardware and a deployed Home Assistant instance. The [v2.4.0 sheet](VALIDATION-v2.4.0.csv) also defers its own human Demo check, for nine deferrals in total.

## Local automation verification

[Tracker](https://github.com/fantuz/adamaudio-controller/issues/88) · [Results](VALIDATION-v2.5.0.csv) · [Release notes](releases/v2.5.0.md)

Run the full offline procedure in the same isolated guest configuration as the library. For the focused checks, make PyYAML and Jinja2 available offline and use a temporary settings directory.

```text
python -m unittest -v tests.test_midi tests.test_midiprofiles tests.test_midibanks tests.test_autorules tests.test_automation tests.test_automationui tests.test_studioauto tests.test_osc tests.test_homeassistant
python -m tests.check_homeassistant
```

1. Load a legacy [MIDI profile](MIDI.md), switch banks while holding a key and drain delayed input. Expect no action until release and a new press. Compare assignments and dial values after export. Reject a duplicate key or a concurrent settings edit.
2. In [Demo rules](AUTOMATION.md#try-a-level-rule-in-demo), check zero preview writes, one action on crossing, shared cooldown and disarm on stop or target change. With simultaneous crossings, mute wins. Never test rules on a real pair.
3. Check [OSC feedback](OSC.md#watch-for-changes) with four local sockets, then one extra. Test the current token, rate cap, expiry, cancellation, stale state and target isolation. Verify that no credential appears in replies.
4. Render both [Home Assistant](HOME_ASSISTANT.md) variants for desktop and Studio, including missing, malformed and stale readings. Check signed difference, both trims known, the aging boundary at five seconds and expiry at seven. Review the dashboard without deploying it.
5. Check focus, idle content and the four automation windows at 100%, 125%, 150% and 200%. Hold the rules window for at least 60 seconds. After publication repeat the focused feature tests with installed modules. Record human, deployed and physical checks separately.

### v2.5.0 candidate runs

The [initial MIDI test](https://github.com/fantuz/adamaudio-controller/issues/84) compared JSON strings with different key order. All mappings and dial values matched. An intermediate snapshot combined the new export button with an old generator and failed to import. A clean repeat with the corrected comparison passed 154 tests. After the dashboard changes all 158 focused tests passed.

The first complete candidate `303a1884d641` passed 1,219 source tests. A separate frozen-module run reported the [shutdown error](#closing-a-controller-during-layout) in one of 197 tests. The first native popup check failed 23 visibility assertions. The guest session was later found disconnected. After reconnection the same files passed at all four scales.

The [replacement run](https://github.com/fantuz/adamaudio-controller/issues/88#issuecomment-7854129817) on `313dc9100820` passed all 1,220 source tests, all 158 focused cases and 205 tests using 84 locally built application modules. The rules view matched 316 samples in 60.141 seconds at 100%. Native keyboard and pointer checks passed at all four scales. The [sheet](VALIDATION-v2.5.0.csv) separates these results from published downloads, human review and hardware.

## Project library verification

[Tracker](https://github.com/fantuz/adamaudio-controller/issues/83) · [Results](VALIDATION-v2.4.0.csv) · [Walkthrough](LIBRARY.md)

Use temporary storage in Windows Sandbox x64 with networking, microphone, camera, clipboard and printer sharing disabled. Repeat the source tests with the installed application modules for the published upgrade. Keep user confirmation separate.

```text
python -m unittest discover -s tests -p "test_library*.py" -v
python -m unittest tests.test_projects tests.test_projectui tests.test_performance tests.test_calibrationlog_ui tests.test_workbench tests.test_demo_optin -v
python -m tests.stress_library
```

1. Index and rebuild 10,000 synthetic records. Verify the content of 1,000 revisions after removing the source. Restore the first to a new file. Check compatibility and damaged input without overwriting anything.
2. In Demo, open the library example and check changed crossover fields, relative plots and the setup warning. Inspect the default report for identifying data. Import a full archive, then try an altered one. Check all linked items or none appear.
3. Exercise all five tabs at 100%, 125%, 150% and 200%, with stable focus and repeated image comparisons. Observe Compare for at least 60 seconds. Reopen a Studio draft with cues stopped.
4. For [#74](https://github.com/fantuz/adamaudio-controller/issues/74), record the A8H worker, journal and completion events. Hold a write until an intentionally short wait expires, then verify both channels and cleanup. Keep the ordinary eight-second limit. Measure Preferences at 540 × 520 on first render and after layout, with platform defaults and a forced light fill. Require lightness below 64 at the original point. Set `ADAM_TEST_DIAGNOSTICS` to an isolated directory for local diagnostics.

### Windows investigation and library checks

The [focused Sandbox checks](https://github.com/fantuz/adamaudio-controller/issues/83#issuecomment-7853553877) passed 39 library and 49 related tests. At 960 × 680, all five tabs held focus and stable content at four scales. Compare matched 312 samples over 60.14 seconds. The stress run rebuilt 10,000 indexed records in 29.531 seconds using shared content and verified 1,000 revisions in 30.078 seconds.

For [the two intermittent observations](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7853552336), the delayed A8H test forced a missed wait during a journal write and verified both channel states, completion and cleanup. The first isolated contrast driver omitted the test class fixture and produced no usable result. With the corrected fixture and a forced light fill, removing the two new dark background selectors reproduced lightness 239. The explicit backgrounds passed at first and settled render. Both cases for each feature passed ten iterations per font configuration. Neither historical trigger has been established.

### Closing a controller during layout

[Issue #90](https://github.com/fantuz/adamaudio-controller/issues/90#issuecomment-7853905278) tracks a separate shutdown error. After the initial [1,182-test pass](https://github.com/fantuz/adamaudio-controller/issues/83#issuecomment-7853712478), a combined library and MIDI run on the next development build found a pending layout call after window deletion. On v2.4.0, snapshot `61f666e9d6a7` reproduced the deleted Controller exception in 0.172 seconds by applying desktop preferences, immediately disposing the window and processing events. A window-owned timer now stops during shutdown. Snapshot `8635c3d87817` passed the isolated case, ten fresh repetitions and 44 library, MIDI, preferences and viewport tests in 22.645 seconds. The regression also checks that an open window still receives its second layout pass.

Repeat `python -m unittest tests.test_libraryui tests.test_midiprofiles tests.test_demo_optin tests.test_viewports -v` and exercise the library and MIDI editor in the same process with packaged modules. Keep D4 open until both paths pass.

### v2.4.0 replacement run

The [new candidate](https://github.com/fantuz/adamaudio-controller/issues/83#issuecomment-7854061469) passed 1,183 source tests and 70 tests on 81 locally built application modules, including the library to MIDI transition. Native dropdown checks initially failed 23 visibility assertions twice at 100%. The guest desktop was disconnected. Reconnecting the display and running unchanged tests produced two passes at each of four scales. Check the guest session is active before native input tests. None of these automated runs establish that a user saw a flicker-free desktop.

## Bass management verification

[v2.3.0 tracker](https://github.com/fantuz/adamaudio-controller/issues/73) · [Results](VALIDATION-v2.3.0.csv) · [User guide](BASS.md)

Use Windows Sandbox x64 with external networking, audio input, camera, clipboard and printer redirection disabled. Keep the main installation untouched. Test with generated inputs, offscreen Qt and local loopback only. The separate native menu check requires the guest viewer to stay connected.

```text
python -m unittest tests.test_bass tests.test_bassimports tests.test_bassopt tests.test_bassio tests.test_bassui tests.test_subfit tests.test_survey -v
python -m unittest discover -s tests -v
adamctl bass --example 2.2 --optimise --move --output room.json
adamctl bass --session room.json --output curves.csv
adamctl bass --session room.json --output comparison.html
```

1. Compare legacy plans with the previous single-sub calculation. Check bypass, filter poles, polarity, shared output constraints, coincident sources and deep nulls. At 80 Hz, 6.25 ms is a half-cycle. The synthetic alignment case must recover 3.5 ms to within 0.25 ms.
2. Require a common reference for the REW preview. Reject unconfirmed timing, missing phase and incompatible traces. Check that stale background reads cannot replace a newer selection. Compare the map grid with point evaluations and leave missing Guided observations blank.
3. Rank the same plan twice under each priority. Include the starting layout, test swapped subs and cancel a running search. Check sensitivity, named alternatives, undo, recovery and opening an old room plan. Compare the desktop and CLI outputs. Reject damaged workspaces and preserve existing files.
4. At 960 × 680 and 100%, 125%, 150% and 200%, visit all six tabs. Check full-height menus and focus, compare eight stationary frames per tab, then keep the map idle for 60 seconds. Change frequency by keyboard and confirm an updated map. Fail on audio, pairing, discovery or speaker access.

### Windows Sandbox observations

The [focused and installer checks](https://github.com/fantuz/adamaudio-controller/issues/73#issuecomment-7849536594) cover the same application and test code as the release candidate. The 80 focused tests passed in 4.105 s. In the first visual driver, repeated waits caused a 40 s timeout for optimisation at 125%. Processing events and giving the worker time between polls fixed the driver on the same code. A separate preview in Segoe UI revealed a one-pixel vertical scrollbar on Compare. After adjusting spacing, the six tabs had zero horizontal and vertical overflow at all four scales.

All 192 stationary comparisons matched with unchanged focus. The map matched on 59 further comparisons over 60.078 s and responded to a change from 145 to 155 Hz. The two-sub search returned ten alternatives in 1.14–1.30 s on these runs. These automated observations are separate from the [installed Demo check](#installed-v230-demo-validation).

The first snapshot (`25dc1447bf63`) ran 1,137 tests with one error because it lacked the release notes required to prepare the public inventory. The packaging test passed after including the notes. The first installer run also lacked a separate startup probe. After supplying the helper, eight installation and repair paths passed with 329 verified files per installation, 13 startup probes and a successful uninstall. The final packaging change includes the guide screenshots and linked documents in the portable CLI archive.

The [first candidate](https://github.com/fantuz/adamaudio-controller/actions/runs/50360558737) used snapshot `939bfc951cb1e2d2ce6ca8697c5677d9dbb92a8a31e50b954995a18f87139103`. It passed all 1,137 tests locally with the Windows font directory configured. On GitHub, both [Windows x64](https://github.com/fantuz/adamaudio-controller/actions/runs/50360558737/job/155361204849) and [Windows ARM64](https://github.com/fantuz/adamaudio-controller/actions/runs/50360558737/job/155361205059) requested 987 px for a 750 px import test window. Publication stopped before a release was created.

### Windows fallback font retest

To reproduce, run `python -m unittest tests.test_bassimports -v` with `QT_QPA_PLATFORM=offscreen` and `QT_QPA_FONTDIR` unset. Qt used a fixed-width fallback in the Windows guest. The REW confirmation alone required 965 px. Its shorter caption still names the four conditions. A tooltip and accessible description carry the full text. The [corrected minimum](https://github.com/fantuz/adamaudio-controller/issues/73#issuecomment-7849771846) was 707 px including margins. Both the original check and the additional check after loading three traces retain the 750 px limit.

The corrected source and packaging snapshot has SHA-256 `b68a9b481cd8cdbfe4e8b867be0f49c2980d66b36ff65eb841e26e2db6f0a7bd`. Only documentation and validation records may differ at publication. The [release tracker](https://github.com/fantuz/adamaudio-controller/issues/73) records hosted builds and the public upgrade separately.

### v2.3.0 Windows regression and retests

[580b57a](https://github.com/fantuz/adamaudio-controller/commit/580b57a9ca0720d5d49d916116f520d2495166c4) passed the [corrected Windows Sandbox run](https://github.com/fantuz/adamaudio-controller/issues/73#issuecomment-7849862191) with 1,137 tests in 226.049 s using the fallback font and 80 focused tests in 4.082 s using the Windows font directory. The six tabs again produced 192 matching comparisons and the map held steady for 60.032 s. All eight Setup paths and 13 startup probes passed again.

| Check | First observation | Independent retest on the same commit |
| --- | --- | --- |
| A8H recovery in Workbench | [Windows x64](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155367757336) exceeded the eight-second wait. The worker still held a temporary journal lock at cleanup. | [Twelve isolated trials](https://github.com/fantuz/adamaudio-controller/issues/73#issuecomment-7850021600) passed in 0.734–1.469 s each. The first repetition driver omitted Qt class setup and exited before exercising the workflow. The corrected driver used the full class setup. |
| Preferences contrast | In an additional Sandbox run lasting 207.528 s, one background sample measured 239 against a required lightness below 64. The other 1,136 tests passed. | All 30 isolated trials measured 20, split equally between Windows and fallback fonts. Scrolling and control visibility passed. |

Both cases passed in a further complete Sandbox run (1,137 tests in 209.774 s) and on the [hosted Windows x64 retry](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155380156618) (1,137 in 143.210 s). Neither threshold was changed. [Issue #74](https://github.com/fantuz/adamaudio-controller/issues/74) remained open at that release. See the later [Workbench review](#workbench-review).

### v2.3.0 native packages

All six builds completed the suite, desktop smoke test and CLI packaging on the [release commit](https://github.com/fantuz/adamaudio-controller/commit/580b57a9ca0720d5d49d916116f520d2495166c4). The links below point to the successful job for each target. GitHub carried the successful builds forward across retries. The [unassigned Apple Silicon job](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155367756786) was stopped so Windows x64 could retry. GitHub cancelled the [next Apple Silicon attempt](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155380157121) for runner capacity. The same commit passed once a runner became available.

| Native platform | 1,137 tests | Desktop and CLI |
| --- | --- | --- |
| [Windows ARM64](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155367757269) | 208.981 s | PASS |
| [Windows x64](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155380156618) | 143.210 s | PASS |
| [Linux x64](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155367757450) | 92.623 s | PASS |
| [macOS x64](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155367757275) | 383.479 s | PASS |
| [Linux ARM64](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155367757381) | 129.694 s | PASS |
| [macOS ARM64](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155398032563) | 212.657 s | PASS |

[Windows Setup](https://github.com/fantuz/adamaudio-controller/actions/runs/50362454070/job/155404875496) produced x64 and ARM64 installers. On x64, setup, disconnected startup, Demo choice, repair after a missing license notice and uninstall passed. Running the ARM64 installer remains **NOT RUN**.

The [public inventory check](https://github.com/fantuz/adamaudio-controller/issues/73#issuecomment-7851405949) confirmed the [release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.3.0), commit, notes, 14 packages, 14 aliases, two metadata files and 29 checksum entries. Independent downloads covered Windows x64 Setup, the desktop and standalone CLI archives, the manifest and checksums. The CLI archive includes the offline guide screenshots.

### Published v2.3.0 Windows x64 upgrade

The [published installer upgrade](https://github.com/fantuz/adamaudio-controller/issues/73#issuecomment-7851447741) ran in Windows Sandbox. The v2.2.1 and v2.3.0 registrations, CLI versions, locations and offscreen startup matched. The A7V Demo preference and unrelated settings survived the upgrade. A project with two scenes and a calibration and a 20-take Guided survey reopened without changing either file.

All 378 desktop files matched their ZIP entries. Setup added its two uninstall files. The two CLIs independently verified the 377 files covered by the installation manifest, passed ten self-tests and eight scenarios each, and agreed on balance and survey results. For a 2.2 layout, the two reports agreed on all five listening points and the workspaces, 361-row CSV files and HTML reports matched byte for byte.

The focused suite used 92 application modules from the installed archives with source fallback blocked. All 144 tests passed without skips in 24.38 s, including all 61 new bass tests. Three popup tests ran at 100% and again at 125%, 150% and 200%. The original project, survey, preferences and installed payload remained intact.

All 34 software and packaging checks passed. The [tagged sheet](https://github.com/fantuz/adamaudio-controller/blob/v2.3.0/docs/VALIDATION-v2.3.0.csv) preserves the local results available before publication.

### Installed v2.3.0 Demo validation

**D3 passed on 18 December 2026.** After upgrading from v2.2.1 to v2.3.0 (`580b57a`) on Windows x64, the [user confirmed](https://github.com/fantuz/adamaudio-controller/issues/73#issuecomment-7852415350) normal operation in A7V Demo with no visible flicker or Python crashes.

The [installed desktop check](https://github.com/fantuz/adamaudio-controller/issues/73#issuecomment-7852201098) exercised all six tabs under **Tools → Bass management**. Layout and Crossover responded to changes in subwoofer count and filter type. Phase & timing rejected incompatible input and accepted three compatible synthetic traces. Optimisation, Undo and Redo reproduced the two simulated scores. Room map kept Guided offsets separate from predictions. Compare & export reopened both layouts with unchanged scores. The desktop and CLI HTML reports matched byte for byte.

The capture tool disconnected during the first long observation. The controller kept running. On retry the room map and dashboard stayed visually steady in samples spanning 62.6 and 61.7 seconds respectively. Windows recorded no matching crash or hang events during the session. Sampling can miss brief flashes, so D3 relies on the user's observation.

The [results sheet](VALIDATION-v2.3.0.csv) now records **35 passes and eight deferred checks**. Windows ARM64 Setup execution, physical monitors and subs, left and right restores, microphone and playback, physical MIDI, live Home Assistant and real phones over Wi-Fi remain **NOT RUN**.

## Survey dropdown verification

[Issue #65](https://github.com/fantuz/adamaudio-controller/issues/65) · [v2.2.1 qualification](https://github.com/fantuz/adamaudio-controller/issues/66) · [Results](VALIDATION-v2.2.1.csv)

Use the isolated guest described below with the controller theme. Run `python -m unittest -v tests.test_popup_scales` for separate offscreen processes. For native Windows, keep the guest desktop connected, set `QT_QPA_PLATFORM=windows` and repeat `python -m unittest -v tests.test_survey_popups` in fresh processes with `QT_SCALE_FACTOR` and `SURVEY_TEST_SCALE` both set to 1, 1.25, 1.5 and 2 in turn. The latter variable checks the effective pixel ratio.

1. In Demo, open **Tools → Room survey… → Capture**. **Check** locks Position at Seat. Open Measurement, both Guided and Roaming position lists, Speaker and Stage. Start on the first, middle and last choices where distinct. Check all labels and both edges of every row before scrolling.
2. Move the highlight with Home or End, then press Escape. Verify the earlier choice and keyboard focus. Select the last item once with End and Enter and once with the mouse. Verify the survey, phone and playback targets agree without creating any take, pairing, playing audio or contacting speakers.
3. Repeat against the installed application modules. Separately check idle frames, visible human interaction and device behavior. Synthetic rendering alone provides no human or acoustic evidence.

### Windows Sandbox x64 observations

In these Windows captures at 100% scale, the highlighted row is the starting choice. Look at the bottom edge of each menu before moving the highlight.

| Capture selector | v2.2.0 | v2.2.1 |
| --- | --- | --- |
| Measurement | ![Roaming is cut off](../assets/survey-mode-220.png) | ![Roaming fits in full](../assets/survey-mode-221.png) |
| Guided position | ![The bottom of 20 cm back is missing](../assets/survey-guided-220.png) | ![All five positions are visible](../assets/survey-guided-221.png) |

An early test with the default theme missed the defect. With the application theme, v2.2.0 failed all 13 opening cases. At the top of each list, the bottom 12 logical pixels of the last row were hidden. For example, Guided needed 135 pixels and had 123. With the list popup, the five Guided rows occupy 140 pixels and all fit. The [comparison and retest](https://github.com/fantuz/adamaudio-controller/issues/65#issuecomment-7845713555) cover all four controls.

Two v2.2.1 native attempts failed the visibility check at 100% while the desktop viewer was disconnected. After reconnecting, the same code passed 52 opening and cancellation cases and 40 mouse and keyboard selections across all four scales. The separate offscreen scale suite also passed.

The v2.2.1 source snapshot has SHA-256 `2152bf9643d218d0a7291dcc9fc6a60eae0ff1f3e8a9d1374467bfefd0c9fc2b`. Only documentation and the results sheet changed after staging. Networking, audio input, camera, clipboard and printer redirection were disabled. This isolated run excluded human observation, hardware, real phones and acoustic measurements.

All [1,076 source tests](https://github.com/fantuz/adamaudio-controller/issues/66#issuecomment-7845774413) passed in 237.872 seconds. The guest also passed the five-model recovery plans, loopback isolation, synthetic phone recorder and both CLI builds. In 50 Demo sessions, 50,000 linked half-steps completed. Idle pixels and focus held for 60.2 seconds. Survey and Studio each passed 192 static frame comparisons across four scales.

The local x64 installer passed eight Setup runs with 329 files checked each time, 13 application probes and uninstall. A clean profile started offline. Opt-in survived repair, subsequent Setup respected the in-app setting, malformed preferences defaulted to off and uninstall preserved unrelated preferences.

### Published v2.2.1 Windows x64 upgrade

All six [native builds](https://github.com/fantuz/adamaudio-controller/actions/runs/50332848177) passed 1,076 tests per target, desktop startup and packaging for the app and CLI. GitHub could not assign an Apple silicon runner on the [first attempt](https://github.com/fantuz/adamaudio-controller/actions/runs/50332848177/job/155264809653). The [retry](https://github.com/fantuz/adamaudio-controller/actions/runs/50332848177/job/155275200162) passed on the same commit. [Windows Setup](https://github.com/fantuz/adamaudio-controller/actions/runs/50332848177/job/155278425753) built for both architectures and passed installation, repair and removal on x64. ARM64 installer execution remains **NOT RUN**.

The [release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.2.1), tag and manifest matched `8d2d3279615ea3f7873561371f76afaa77524a91`. The [public file check](https://github.com/fantuz/adamaudio-controller/issues/66#issuecomment-7846490070) verified all 14 packages and 14 aliases against GitHub metadata, 30 digests and 29 checksum entries. Five independent downloads covered Windows x64 Setup, desktop and CLI archives, the manifest and checksum list.

The [isolated upgrade](https://github.com/fantuz/adamaudio-controller/issues/66#issuecomment-7846552140) preserved the v2.2.0 Demo choice, A7V profile, unrelated preference, two-scene project with calibration and 20-take Guided survey. Registration, CLI version and offscreen startup passed for both versions. All 378 installed files matched the ZIP. Only the uninstaller and its data file were additional. The installed and standalone CLIs agreed on 377 integrity checks, ten self-tests, eight scenarios, balance, simulated Check, the previous survey and recorder export.

All 83 focused tests passed in 22.427 seconds using 81 application modules loaded from the installed archives. Application source fallback was disabled. The two menu tests passed on both offscreen Qt and the native Windows desktop at all four scales. No external network attempts were recorded in these tests.

The [original release and upgrade record](https://github.com/fantuz/adamaudio-controller/blob/8d6450a8f4d6782e53e534039de96b46d77a15a8/docs/VALIDATION-v2.2.1.csv) lists 27 passes and nine deferred checks before the installed Demo sign-off. The tag retains the pre-publication record.

### Installed v2.2.1 Demo validation

**D3 passed on 18 December 2026.** After the Windows x64 upgrade from v2.2.0 to v2.2.1 (`8d2d327`), the [user confirmed](https://github.com/fantuz/adamaudio-controller/issues/66#issuecomment-7848941226) normal operation on the A7V Demo profile. The dropdowns rendered correctly, with no visible flicker or Python crashes. The [results sheet](VALIDATION-v2.2.1.csv) now records **28 passes and eight deferred checks**.

The [installed application checks](https://github.com/fantuz/adamaudio-controller/issues/66#issuecomment-7848916291) covered all four Capture selectors. The final rows were visible without scrolling, including **Roaming**, **20 cm back** and **Rear right**. Mouse selection, keyboard navigation, Escape and reopening at the last choice worked.

The open menus and survey content stayed stable across 54 Guided samples over 65.9 seconds and 16 Roaming samples over 5.8 seconds. The dashboard content stayed stable across 54 samples over 65.5 seconds. Sampling can miss brief changes between frames. The same process responded after 254 seconds, and Windows logged no matching application or Python crashes or hangs during the check.

Windows ARM64 Setup execution, physical monitors and left and right restores, microphone and playback, physical MIDI, deployed Home Assistant and real phones over Wi-Fi remain **NOT RUN**.

## Room survey verification

[v2.2.0 tracker](https://github.com/fantuz/adamaudio-controller/issues/64) · [Results](VALIDATION-v2.2.0.csv) · [Survey](SURVEY.md) · [Phone](MOBILE.md) · [Map](SURVEY-MAP.md)

Use an isolated Windows guest with networking, microphone, camera, clipboard and printer redirection disabled. Run Qt offscreen. Work from a fresh copy, using temporary settings. Use generated PCM, mock output devices and loopback only. Keep the real microphone, browser and network tests separate.

```sh
python -m unittest -v tests.test_survey_signal tests.test_surveyplayer tests.test_phone tests.test_survey tests.test_surveyui
node tests/phone_browser.mjs
python run_cli.py survey --example --mode Guided --output seats.json
python run_cli.py survey --session seats.json --output seats.html
```

1. Verify the default is OFFLINE. Open Room survey with Demo off and expect an empty page, no examples, pairing, audio selection or discovery. Enable Demo explicitly and simulate both sides at all five positions. Undo the last take and confirm **Next missing** returns to that target. Try an invalid WAV and retain earlier readings.
2. Use a disposable TLS identity on loopback. Check one-time pairing, origin, task rotation, sizes, content hash, expiry and duplicate delivery. A matching retry must receive an acknowledgement without adding a second take. Confirm no phone route can control audio or a monitor. The Node harness simulates the page and audio worklet, including delayed or missing probes, interruption, lost acknowledgements, retained WAV and local-only use.
3. Verify a flat mid-band reading within 0.5 dB, known 350 ppm drift within 100 ppm and 44.1/48 kHz inputs. Check the −6 dB step, clipping, noise, motion, missing markers and dropouts. Confirm route variation is distinct from repeatability. Use mock output only. Check confirmation, stop, device loss and changed selections.
4. Compare independent measurements and exact duplicates. Exercise the 1 dB limit, invalid evidence, unmatched settings, absent positions, HTML and CSV, JSON reload, size limits, integrity and no-overwrite checks. Verify the CLI result against desktop analysis. Use the [map guide](SURVEY-MAP.md) for expected confidence.
5. Render the 960 × 680 window with 24 generated rows at 100%, 125%, 150% and 200%. Compare eight frames per view with the baseline and check focus through Capture, Phone, simulated capture, Guided, Roaming and Takes. Repeat with Studio and loopback polling. Keep D3 separate from these offscreen checks.

### Development failures and retests

On 18 December 2026, the [HTTPS checks](https://github.com/fantuz/adamaudio-controller/issues/58) first stopped at TLS setup on `cff51d238611`. The guest runtime lacked a required public trust file. Restoring the matching runtime file exposed two abrupt Windows connection resets on invalid requests (`1a23b5eca10b`). Bounded reads allowed the rejection to reach the client. All 18 tests passed on `f319baf1b1e7`. No trust store changes ship with the app.

On `4e3c1f845745`, two [map tests](https://github.com/fantuz/adamaudio-controller/issues/62) used the wrong comparison group or failed while constructing a malformed input. The fixtures were corrected. All 41 combined checks passed on `a15594cf891f`. One of 42 desktop integration checks then failed on `a8faa18abd34` because the test client omitted the authorization scheme. With the required header and an explicit response check, 42 of 42 passed on `26fc127704b7`.

### Candidate evidence

The Windows Sandbox x64 source archive for v2.2.0 has SHA-256 `9762edc2ca2bff8e8b86343bc824f3aa34791af5f7b84666012b5a19f468e46d`. Only documentation, the results sheet and a Demo screenshot changed after the snapshot. See the [results sheet](VALIDATION-v2.2.0.csv) and [measured results](https://github.com/fantuz/adamaudio-controller/issues/64#issuecomment-7843589776). Physical phone, Wi-Fi, microphone, monitor, audible playback and human display checks are **NOT RUN**.

- The isolated guest passed all 1,073 tests in 135.664 seconds, including 42 phone and room survey tests. The browser simulation passed on the host and again inside Windows Sandbox with Node 24.24.0. Both used in-memory requests and generated samples.
- All 80 model scenario runs passed. Endurance covered 50,000 half-steps and 60.2 seconds of idle observation. Traced heap grew by 5,820 bytes. The 32-peer run verified 4,000 writes, zero outside the target and no dropped commands.
- All 192 survey and 192 Studio comparisons preserved pixels and focus. These observations apply to the offscreen renders only.
- The guest built the x64 desktop, both CLIs and a test installer. All eight Setup runs verified 329 manifest entries each. Thirteen packaged startup probes covered the fresh default, opt-in, repair, app changes, opt-out, invalid input and portable launches. Removal preserved unrelated settings. These are candidate results. The published installer requires an independent upgrade check.

### Extended phone session

The [accelerated loopback exercise](https://github.com/fantuz/adamaudio-controller/issues/58#issuecomment-7843697305) used a single TLS session. For each stage, run Check, Guided and Roaming for every position and side. Generate the Left channel at 44.1 kHz and Right at 48 kHz. Pad to 10 or 34 seconds with 1–4 seconds of leading silence. Offset the client clock, vary the delay on each of five probes and resend every upload once before polling. Verify both acknowledgements, one delivery and exact PCM equality before analysis.

The guest processed 97,257,600 unique PCM bytes in 32.20 seconds. All 96 uploads resulted in exactly 48 delivered takes. There were 240 timing probes and 576 matched comparisons across 24 locations and 24 bands. This exercise used generated audio and simulated timing variation. It does not measure real-time recording or Wi-Fi performance.

### Native workflow history

On commit [3377c78](https://github.com/fantuz/adamaudio-controller/commit/3377c782ba7d7f89efd1476bfc1795f84b9bc6a3), the first five native jobs completed. GitHub reported macOS ARM64 runner capacity constraints. The [first](https://github.com/fantuz/adamaudio-controller/actions/runs/50317443950/job/155211132727) and [second](https://github.com/fantuz/adamaudio-controller/actions/runs/50317443950/job/155221303080) Apple silicon jobs each expired after 15 minutes without a runner. Both were **BLOCKED** before testing. Both skipped installer production and publication. The [third attempt](https://github.com/fantuz/adamaudio-controller/actions/runs/50317443950/job/155231180595) obtained a runner on the same commit and retained the other five successful builds.

### Public release and downloads

The [native workflow](https://github.com/fantuz/adamaudio-controller/actions/runs/50317443950) completed on 18 December 2026. All six platforms passed 1,073 tests each without skips. Desktop builds and standalone CLIs passed on x64 and ARM64 for Windows, Linux and macOS. Both Windows installers built. The [hosted x64 check](https://github.com/fantuz/adamaudio-controller/actions/runs/50317443950/job/155233698488) verified installation, startup, CLI, preferences, a missing notice, same-version repair and removal.

The public [v2.2.0 tag and release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.2.0) matched `3377c782ba7d7f89efd1476bfc1795f84b9bc6a3`. All 14 versioned downloads, 14 aliases, links, sizes, 30 GitHub digests and 29 checksum entries agreed. The [independently downloaded files and SHA-256 values](https://github.com/fantuz/adamaudio-controller/issues/64#issuecomment-7844641540) cover the Windows x64 installer, desktop ZIP, standalone CLI ZIP, manifest and checksum list. The other files were checked against release metadata.

### Published v2.2.0 Windows x64 upgrade

The [upgrade rehearsal](https://github.com/fantuz/adamaudio-controller/issues/64#issuecomment-7844677994) used the two public x64 installers in Windows Sandbox. Both registered the correct version and passed installed CLI and offscreen Demo startup. A v2.1.0 schema-2 project with two scenes and one calibration reopened unchanged. Setup preserved the remembered model and an unrelated setting and left Demo off for a profile without an opt-in preference.

All 378 payload files matched the desktop ZIP byte for byte. The only extras were Setup's two uninstaller files. The installed and standalone CLIs each verified 377 manifest entries and agreed on 10 self-tests, eight fault scenarios, stereo balance, a four-take Check survey and a byte-identical standalone recorder.

An isolated loader ran 81 Studio, survey and phone tests in 16.573 seconds. It used 81 application modules from the installed archives and the guest runtime for dependencies. No application module fell back to checkout code. No test was skipped and there were no non-loopback attempts. The payload, project and preferences still matched after the run. These checks establish software behaviour only.

**26 required checks passed. Nine deferred cases remain NOT RUN.** The [v2.2.0 sheet](VALIDATION-v2.2.0.csv) records these separately. The tag contains the pre-publication snapshot. The completed record lives on the main branch.

## Optional Demo · v2.2.0

[Issue #56](https://github.com/fantuz/adamaudio-controller/issues/56) · [Results](VALIDATION-demo-opt-in.csv) · [Startup choices](../README.md#optional-demo)

1. Start with an isolated user profile. Run the standalone app without arguments. Expect **OFFLINE**, no discovery, blank readings and disabled level controls. **Connect monitors** and **Settings** remain available. Repeat with only a remembered Demo model. Cancel an attempted opt-in and restart.
2. In **Settings**, check **Enable Demo mode** and save. Expect a simulated pair and a model picker. Restart, change model, then clear the option and save. Expect **OFFLINE** again, including on restart. Check that temporary history is released and saved files remain. Use synthetic targets only.
3. With Demo off, check that Explorer has no example targets and Health, Audit, Analysis and Workbench wait for input. Load a local file. Confirm that no microphone, output, virtual lab or sample project starts by itself. Test the installation check separately. Explicit CLI examples and isolated smoke tests do not change the desktop choice.
4. In a disposable Windows guest, compare fresh Setup, `/DEMO=1`, repair, an in-app change followed by repair, and `/DEMO=0`. Verify both the preference and normal packaged startup each time. Retain unrelated preferences across uninstall. Check the visible wizard separately from unattended runs.

For focused regression use `python -m unittest -v tests.test_demo_optin tests.test_optin_tools tests.test_demo_session` with Qt offscreen. Keep automatic checks and visible confirmation separate. Historical results below apply to their tagged builds.

### Windows x64 development checks · 18 December 2026

These are source snapshots after v2.1.0. They still report 2.1.0 internally. They do not replace the published download or its validation record.

- On [the first build](https://github.com/fantuz/adamaudio-controller/issues/56#issuecomment-7842053053), the wizard helper missed the Setup child process. Attaching later showed Finish but missed the exit status. A fresh run followed it from startup. Screenshots showed the unchecked default and checked selection. Setup saved 1 and exited 0.
- On [the second snapshot](https://github.com/fantuz/adamaudio-controller/issues/56#issuecomment-7842104452), simulated connection failures left the controller OFFLINE even with Demo enabled. A screenshot exposed light text over the Windows scroll background in Settings. Removing the viewport and content fills restored the dialog background.
- On `9c7b8b8cb073`, all **1,030 tests** passed without skips in 133.037 seconds, including a contrast regression. The 15 focused tests passed in 16.920 seconds. Offscreen checks with Windows fonts covered both themes at 100%, 125%, 150% and 200% scale. They also revealed [shortcut selector clipping](https://github.com/fantuz/adamaudio-controller/issues/57).
- The corrected build passed 80 saved and reopened scenarios, 50,000 linked steps and 60.2 seconds of stable offscreen idle frames. Across 32 simulated peers, 1,000 group commands took 23.31 seconds with 4,000 intended writes, zero unrelated writes, zero drops and original settings verified.
- [Final package checks](https://github.com/fantuz/adamaudio-controller/issues/56#issuecomment-7842203101) verified 305 files in each of eight unattended installation states. Thirteen fresh processes loaded the GUI modules from the portable and installed executables. They verified Settings contrast and the preference across restarts with no observed network attempts. The actual executables also passed their separate smoke tests.

### Windows font fallback

[Native x64 and Arm64](https://github.com/fantuz/adamaudio-controller/issues/56#issuecomment-7842336678) each failed one Settings test on `c5e411c`. Clearing `QT_QPA_FONTDIR` reproduced the failure in the guest. Long labels forced a 742-pixel form into a 486-pixel viewport. The last checkbox extended past the right edge after scrolling. The shortcut selector could also clip the last key name with Windows fonts.

Snapshot `c7b81d251a24` uses shorter labels, wrapping descriptions and a full row for the shortcut selector. Repeat the preference tests both with the Windows font directory and with Qt fallback metrics. At 540 × 520 the fallback form now fits the 486-pixel viewport. The last checkbox ends at (473, 412) inside 486 × 418 after scrolling. Keep shortcuts disabled while testing all three ranges, Cancel and Save.

The [Windows x64 retest](https://github.com/fantuz/adamaudio-controller/issues/56#issuecomment-7842478878) passed **1,031 tests** in 127.204 seconds without skips. All six fallback checks, 21 focused tests, 48 shortcut combinations and both stress tests passed. The rebuilt package passed all eight installer cases and 13 portable and installed module checks.

## v2.1.0 · Multi-position stereo calibration

[Results sheet](VALIDATION-v2.1.0.csv) · [Release tracker](https://github.com/fantuz/adamaudio-controller/issues/55) · [Walkthrough](BALANCE.md)

The [Windows Sandbox source retest](https://github.com/fantuz/adamaudio-controller/issues/55#issuecomment-7828122803) on 18 December 2026 passed **1,022 tests** in 131.648 seconds without skips. The 85 focused tests also passed in a separate process. The guest had no external networking, clipboard, camera or microphone input. Source archive `fb4ebdc16d99` supplied the initial application and tests. Release notes were added separately before the package test.

The [first native matrix](https://github.com/fantuz/adamaudio-controller/actions/runs/50210013296) caught a clipped keyboard target on both Windows builds and two recovery timeouts on x64. In Windows Sandbox, clearing `QT_QPA_FONTDIR` reproduced a 382 px command inside a 356 px viewport. Tools now reserves the actual caption width and scrolls to the focused command after resizing. An intermediate search test selected a category in the newly compact layout. It now first checks that the categories are visible in a wide window. Recovery tests yield to the journal worker while keeping the six-second deadline. All 14 Tools and recovery tests passed with both fallback and Windows fonts on source archive `925b112aab7e`.

The generated three-seat example returned the expected 1.0 dB Left cut. The maximum absolute band imbalance was 1.50 dB before, 0.50 dB predicted and 0.40 dB in an independent simulated follow-up. At 100%, 125%, 150% and 200%, 192 comparisons covered the plot, seat filter, measurement controls, follow-up, rehearsal and history. The review pages fit at 940 × 662 and history at 960 × 670. Studio and single-position matching passed 288 additional comparisons. These are offscreen results.

The [first setup](https://github.com/fantuz/adamaudio-controller/issues/55#issuecomment-7828029608) imported a temporary runner named `tests.py` twice. The second process hit file-overwrite protection. That guest was discarded and the helper renamed. The [first independent suite](https://github.com/fantuz/adamaudio-controller/issues/55#issuecomment-7828110256) then reported two errors. The new CLI loaded NumPy for help and the versioned release notes were missing. Imports now wait until analysis, and the notes are included. Three targeted retests and the full suite passed. Export and rehearsal controls moved to the footer after the first layout required scrolling.

### Final Windows Sandbox verification

The [final source run](https://github.com/fantuz/adamaudio-controller/issues/55#issuecomment-7828404619) used Python 3.12.16 and PySide6 6.11.3 on Windows x64. Archive `925b112aab7e` matches [df1b92e](https://github.com/fantuz/adamaudio-controller/commit/df1b92e3ea5db7c1e49554a43804a01104749a0b) except for this guide. All **1,022 tests** passed in 118.740 seconds without skips, plus 85 focused checks and a separate 187-test run with a v2.0.0 project migration rehearsal. All test processes exited cleanly.

The import dialog accepted six generated baseline pairs and three follow-ups with microphone correction. It rejected a duplicate. Apply and undo preserved the other A7V pair. At the same four display scales, 1,152 idle comparisons passed across Studio (192), single-pair matching (96), calibration (192), controller and selectors (480) and Tools (192). All 20 available commands remained reachable in light and dark, full and compact layouts. These checks used offscreen rendering.

Ruff, startup, CLI version, Home Assistant templates and all 80 saved and reopened fault scenarios passed. Across 50 sessions, 50,000 half-steps passed. Idle focus and image stayed stable for 60.2 seconds with +4,992 bytes of traced Python heap change. The 32-peer test completed 1,000 group commands in 22.36 seconds. All 4,000 writes went to the four intended members, with no drops and original values restored.

```sh
python -X faulthandler -m unittest tests.test_balance tests.test_balancereport tests.test_balanceui tests.test_calibrationlog tests.test_calibrationlog_ui tests.test_selectorwindow tests.test_toolswindow tests.test_matchcycle tests.test_matchplan tests.test_matchui tests.test_workflow
python -X faulthandler -m unittest discover -s tests -v
```

### Native builds and release downloads

The [six native jobs](https://github.com/fantuz/adamaudio-controller/actions/runs/50211243841) each passed all 1,022 tests without skips and smoke-tested the desktop and standalone CLI packages. Windows and Linux passed on x64 and ARM64. macOS passed on Intel and Apple silicon. Both Windows installers built. The [x64 installer check](https://github.com/fantuz/adamaudio-controller/issues/55#issuecomment-7828577914) covered a clean install, GUI and CLI startup, a missing notice, same-version repair and uninstall. ARM64 installer execution remains deferred.

The [public release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.1.0) points to `df1b92e`. The release inventory matched 14 packages, 14 stable aliases, the manifest and the checksum file. All 29 checksum entries matched. The [independent downloads](https://github.com/fantuz/adamaudio-controller/issues/55#issuecomment-7828600281) covered Windows x64 Setup, both x64 ZIPs, the manifest and SHA256SUMS. Other packages were checked against GitHub metadata.

### Published Windows x64 upgrade

Windows Sandbox started with a verified v2.0.0 installation, a Studio workspace and a portable project with two scenes and two cues. Setup registered v2.1.0 and all 352 payload files matched the published desktop ZIP. Both CLI packages verified 351 entries. Removing a notice and altering a license in the guest produced exactly one missing and one changed entry. Running Setup again restored all 352 hashes, Demo startup and a clean CLI report.

The installed and standalone CLI passed ten self-checks each, eight fault scenarios, five profiles in normal and interrupted matching, and stereo analysis. They produced byte-identical three-seat HTML, CSV and JSON exports. Both withheld the trim on conflicting imported measurements.

An isolated Python 3.12.16 test runner loaded 103 application modules directly from the installed archives. All 187 focused tests passed in 32.312 seconds without skips. The original v2.0.0 projects stayed byte-identical. Saved review, application and follow-up records survived reopening, including room identities, stopped cues, previous scenes and undo. Undo restored the original Studio settings.

The [installed module checks](https://github.com/fantuz/adamaudio-controller/issues/55#issuecomment-7828642916) also passed 960 offscreen comparisons at 100%, 125%, 150% and 200%. Calibration accounted for 192, single-pair matching 96, the controller and selectors 480 and Tools 192. All 16 processes exited successfully. The main Windows installation was unchanged.

### Installed v2.1.0 Demo validation

**D3 passed on 18 December 2026.** After upgrading Windows x64 from v2.0.0 to [v2.1.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.1.0), the [user confirmed normal operation without visible flicker or Python crashes](https://github.com/fantuz/adamaudio-controller/issues/55#issuecomment-7841661950) on the A7V Demo profile. This brings the [results sheet](VALIDATION-v2.1.0.csv) to 33 passes and eight deferrals. The [original release record](https://github.com/fantuz/adamaudio-controller/blob/b6abf06aee76c15ddd23d940eac5c6ede2ccdce8/docs/VALIDATION-v2.1.0.csv) preserves the initial 32 passes.

- **Installed controls.** The [interactive checks](https://github.com/fantuz/adamaudio-controller/issues/55#issuecomment-7829168958) covered linked steps, independent trim, both channel windows, cancelling model selection, Tools search and keyboard navigation. The controller returned to −9.0 dB Left and −8.5 dB Right.
- **Calibration.** Three positions and three bands produced a 1 dB Left cut at Moderate confidence. The largest gap was 1.50 dB before, 0.50 dB predicted and 0.40 dB in the simulated follow-up. Reopening the separate project preserved both scenes, a stopped timeline and the history entry. All nine readings matched the CLI export. The HTML, CSV and JSON files matched the earlier release checks.
- **Stability.** After reconnecting the desktop capture tool, 12 samples of the 722 × 678 dashboard over 80.8 seconds showed changes only at the outer top and right edges. The last ten were identical over 60.7 seconds. Sampling can miss brief changes. Windows recorded no Controller, CLI or Python crashes or hangs during the check.

Screen reader speech, Windows ARM64 Setup execution, physical monitors and restoration, audio, external MIDI and deployed Home Assistant remain **NOT RUN**.

## Controller windows before v2.1.0

[Issue #48](https://github.com/fantuz/adamaudio-controller/issues/48) · [Window guide and screenshots](READINESS.md#controller-windows) · [Results and retests](VALIDATION-windows-48.csv)

On 18 December 2026, the Windows x64 source build passed 989 tests without skips, including the following 25 checks for navigation, selection, Demo controls and rendering. The full run used Python 3.12.16 and PySide6 6.11.3. The development build still reports 2.0.0. The results sheet identifies the source by the first 12 digits of its SHA-256. Hash the Python files under `adamcontroller` and `tests` in relative path order, each as a UTF-8 slash-separated path, NUL, LF-normalized bytes and NUL.

```sh
python -m unittest tests.test_toolswindow tests.test_selectorwindow tests.test_accessibility tests.test_demo_session tests.test_viewports
```

The first combined run lost focus after switching models and expected an unconfirmed monitor change. The picker now returns focus to the button. The rear-panel test checks both the unchanged target while browsing and the new target after confirmation. All 11 tests in the two affected modules passed on retest.

At 100%, 125%, 150% and 200% scaling, repeated offscreen draws preserved pixels and keyboard focus in 480 controller, channel and model comparisons and 192 Tools comparisons. The checks included full and compact views, light and dark controller settings, larger text and long channel names. Opening and cancelling the windows sent zero commands. Visible desktop checks, packaged builds and physical equipment remain **NOT RUN** for this change. The installed v2.0.0 results below apply to the earlier interface.

### Python crash follow-up

Windows recorded two invalid reads in Python during early selector tests. A separate preview tried to send another keystroke after focus disappeared. No crash dump was available to establish the exact native cause. A later Windows resource warning was a separate observation. The earlier 989-test pass did not cover these early development failures.

For offscreen keyboard tests use [press_focused and dispose_window](../tests/qt_helpers.py). Stop if there is no usable focus target. Close the test window and flush its deferred deletion before the next case. Run each display scale in a new process. Check both the test summary and the process exit code. Preserve any Windows crash report even when the last line of the test log says `OK`.

```sh
python -X faulthandler -m unittest -v tests.test_selectorwindow tests.test_toolswindow
python -X faulthandler -m unittest discover -s tests -v
```

The [Windows Sandbox retest](https://github.com/fantuz/adamaudio-controller/issues/48#issuecomment-7827820993) on 18 December 2026 passed **991 tests** and exited normally. Across eight fresh processes, all 192 repeated selector and Tools checks passed. Opening and closing the windows 400 times left one main window, no surviving test dialogs and no commands. The final Windows checks found no Python errors or lingering Python processes in the guest. The results sheet records the failure, separate memory observations and retests.

## v2.0.0 Integrated stereo workflow

**25 checks passed, including [Windows x64 Demo validation](#windows-x64-demo-validation). Eight checks remain deferred.** The [original release record](https://github.com/fantuz/adamaudio-controller/blob/56c773c06fcd142201347c10ec74d3495d55cb43/docs/VALIDATION-v2.0.0.csv) covers the first 24 passes.

[Release v2.0.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.0.0) points to [f869834](https://github.com/fantuz/adamaudio-controller/commit/f86983472c8f1dd5587e2ed722682a1c6165f2f7). All [six x64 and ARM64 jobs](https://github.com/fantuz/adamaudio-controller/actions/runs/50188812618) passed 976 tests each without skips, along with startup and packaged command checks. Both Windows installers built. Clean installation, damage detection, repair and uninstall passed on Windows x64.

[Public download checks](https://github.com/fantuz/adamaudio-controller/issues/46#issuecomment-7825512061) matched GitHub metadata for all 30 assets, including 14 versioned packages, 14 aliases and two metadata files. All 29 checksum entries agreed. We independently downloaded and hashed the x64 Windows installer, desktop ZIP, CLI ZIP, manifest and checksum list.

[Windows Sandbox upgrade](https://github.com/fantuz/adamaudio-controller/issues/46#issuecomment-7825549164) from v1.9.0 preserved the Studio workspace and portable project byte for byte. The older project reopened without running its saved cue. The new matched project reopened with no cues. Both command-line builds agreed on both paths across all five A Series profiles. With synthetic response files they recommended a 1.5 dB cut on Right, predicted −0.16 dB and reported the separate +0.40 dB follow-up. They rejected missing reference confirmation and refused to overwrite an existing project.

The installed verifier detected one missing notice and one altered license. Reinstalling restored all 352 payload files. Demo startup passed before and after repair. In a separate Python and Qt process, 42 focused tests ran against 79 application modules loaded from the installed package. Four scales passed another 96 offscreen frame and focus comparisons.

The [v2.0.0 results sheet](VALIDATION-v2.0.0.csv) and [release tracker](https://github.com/fantuz/adamaudio-controller/issues/46) record qualification from source through public downloads. See the [coverage matrix](COVERAGE.md) for the separate simulation, installation, hardware, acoustics and integration scopes.

[Windows Sandbox source checks](https://github.com/fantuz/adamaudio-controller/issues/46#issuecomment-7825221026) passed on archive `7df997da8d5e`. All 976 tests passed in 125.356 seconds without skips, including 42 focused cases. Ruff, Demo startup, CLI version, Home Assistant templates and 80 scenario results passed. A local test initially used a room position outside the supported list. The reader correctly rejected it. Using the standard Seat fixture resolved the test setup.

Across 50 Demo sessions, 50,000 linked half-steps passed. Focus and pixels stayed stable for 60.2 seconds with 1,220 bytes of traced Python heap change. The 32-peer exercise completed 1,000 group commands in 22.47 seconds, all 4,000 writes reaching only the four intended monitors. Three Match states and six Studio tabs passed 288 offscreen comparisons at four scales, including 192 polls and 120 group adjustments.

Run `python -m unittest tests.test_matchplan tests.test_matchcycle tests.test_matchui tests.test_workflow` for the focused suite. Also run the full suite, lint, startup, file checks, saved and reopened fault scenarios, templates and both endurance tests below.

1. Follow the [Match walkthrough](MATCH.md) with A4V, A44H, A7V, A77H and A8H. Require +1.50 dB within 0.10 dB for the reference, a Left-only 1.5 dB cut and zero predicted residual. Confirm a supplied follow-up stays independent. Reject sparse or flagged inputs, boosts, floor violations, Dim, changed selection and stale plans.
2. On each model exercise both normal completion and interruption. Expire a queued command, verify a fresh change and require exact recovery with other pairs and their histories untouched. Do not overwrite unexpected changes. Confirm read-only subwoofer exclusion.
3. At 100%, 125%, 150% and 200% display scale compare settled frames and focus on Measurement and both rehearsal states. Export both formats, compare CLI results, confirm a change, reload the saved Studio, undo and reload again. Separately check all six Studio tabs with polling active.
4. Save a workspace and a stopped project with a pending cue in the verified v1.9.0 Windows x64 package. In Windows Sandbox upgrade, check registration, compare the payload with the public ZIP and run both CLIs in both modes on all five profiles. Exercise the same controlled damage and repair procedure as v1.9.0.
5. Verify the original file hashes. Reopen the old files with preserved IDs and no automatic change. Create a matched project from the upgraded pair, reload it, apply and undo on a separate copy. Repeat the focused suite and display checks with modules loaded from the installed archives.

### Windows x64 Demo validation

**Passed on 18 December 2026.** After upgrading from v1.8.0 to v2.0.0, the [user confirmed normal operation and no visible flicker](https://github.com/fantuz/adamaudio-controller/issues/46#issuecomment-7826819973) in the installed A7V Demo. This completes D3 in the [results sheet](VALIDATION-v2.0.0.csv).

- **Visible interaction.** [Linked level, mute and keyboard controls](https://github.com/fantuz/adamaudio-controller/issues/46#issuecomment-7826794843) responded. Interrupted and completed rehearsals both restored Left to −9.0 dB and Right to −8.5 dB. Cancelling the final transfer preserved the saved Studio and its history.
- **Display sampling.** A continuous capture lost its connection. After reconnecting, samples spanning more than a minute showed a stable control area. Differences were confined to the title bar and outer edge. Sampling can miss changes between frames.
- **Isolated tests.** The installed modules passed 42 focused tests and 1,417 offscreen frame and focus comparisons. Temporary workspaces covered export, apply, undo and reload for six Demo pairs across five models.

The original D3 also included screen reader speech. D3-SR records that check separately as **NOT RUN**. Windows ARM64 Setup execution, physical controls, independent Left and Right restoration, acoustics, physical MIDI and a deployed Home Assistant instance also remain deferred.

## v1.9.0 Offline checks and recovery

**[v1.9.0 on fc4e702](https://github.com/fantuz/adamaudio-controller/releases/tag/v1.9.0) passed all 25 required checks.** The [results sheet](VALIDATION-v1.9.0.csv) records eight deferred checks as **NOT RUN**. These cover visible interaction and screen reader speech, ARM64 Setup execution, physical monitors, restore readback on each speaker, acoustic measurements, physical MIDI and Home Assistant deployment.

All [six native jobs](https://github.com/fantuz/adamaudio-controller/issues/40#issuecomment-7822987835) passed 934 tests each without skips. GitHub cancelled the [initial Apple silicon job](https://github.com/fantuz/adamaudio-controller/actions/runs/50166738546/job/154703827242) in the queue. The [retry](https://github.com/fantuz/adamaudio-controller/actions/runs/50166738546/job/154714177391) passed on the same commit. Both Windows installers built. [Clean x64 installation, repair and removal](https://github.com/fantuz/adamaudio-controller/actions/runs/50166738546/job/154720168590) passed.

[Public verification](https://github.com/fantuz/adamaudio-controller/issues/40#issuecomment-7823061535) matched 30 asset records and 29 checksums. The Windows x64 installer, desktop ZIP, CLI ZIP, release manifest and checksum list were downloaded and hashed. In [Windows Sandbox](https://github.com/fantuz/adamaudio-controller/issues/40#issuecomment-7823094155), upgrading from v1.8.0 matched all 352 application files against the desktop ZIP. The checker identified one missing notice and one modified notice. Rerunning Setup restored all files and preserved the original workspace and project byte for byte. Both CLIs passed ten self-tests, eight scenarios and stereo review.

A separate process loaded 69 modules from the installed archives. All 30 focused tests passed. An additional 96 offscreen comparisons passed at four scales. The installation panel matched all 351 files listed in the inventory at each scale. The inventory itself is the 352nd application file.

The [Windows Sandbox source run](https://github.com/fantuz/adamaudio-controller/issues/40#issuecomment-7822308278) passed 934 tests in 125.666 seconds with no skips on archive `e06eaa917dfa`. Ruff, startup, CLI version, both template sets and 80 saved and reopened scenarios passed. Across 50 sessions, 50,000 linked steps passed. Focus and frames stayed stable for 60.2 seconds, with 5,498 bytes of traced heap growth. The 32-peer test completed 1,000 group commands in 21.80 seconds, with all 4,000 writes confined to the four targets. All 1,320 rejected HTTP requests returned the expected status.

The [keyboard tests](https://github.com/fantuz/adamaudio-controller/issues/36) initially found lost focus after closing the guide. The fix restored focus. A separate display probe tried Ctrl+L while the simulated pair was still loading at 250 ms. Waiting for the enabled slider resolved this setup issue. Across four scales, three new views and six Studio tabs preserved their pixels and focus in 288 comparisons. Studio also handled 192 local polls and 120 group adjustments. These were offscreen tests.

Follow the [keyboard and recovery guide](READINESS.md) in Demo. Run the focused checks with `python -m unittest tests.test_accessibility tests.test_performance tests.test_integrity tests.test_readiness tests.test_readinessui`. For full qualification also run the entire suite, Ruff, both endurance exercises and the saved and reopened fault scenarios below.

1. Check the guide and Esc focus return in full and compact views. Confirm channel labels, half-decibel steps, locked controls and the Tools menu. Compare idle frames and focus at 100%, 125%, 150% and 200% scaling. Record screen reader speech and visible interaction separately.
2. Exercise 1,000 pointer updates on a dense response. Expect a single static draw and the +14.25 dB reference at full resolution. Verify invalidation on changes and fallback above the cache limit. Run 128 cues over 1,270 elapsed seconds with no full table refresh. Compare status, selection, late ticks and stop behaviour.
3. Use the desktop and `adamctl self-test --json`. Expect ten passing simulations and four explicit untested categories. Reject a boost, a reference error greater than 0.10 dB, an unexpected target change or a false success. Verify the report contains no user paths.
4. Use an isolated Windows x64 guest with external networking and input redirection disabled. Start with a verified v1.8.0 installation. Save a Studio workspace and a project with a scene and cue. Upgrade, compare the installed files with the public ZIP and check the registered version. Run the focused tests against the installed modules. Reopen both files with no automatic recall.
5. In that disposable installation only, move one notice out of the program folder and change a second notice. Require the CLI to report the correct missing and changed paths and exit 1. Rerun verified Setup, compare the repaired files and original project hashes, repeat startup and require exit 0. Check clean installation and uninstall separately on the Windows x64 build runner.

The first candidate (source archive `afd4baf3`) had one error in 931 tests. Windows aborted a loopback reply to an invalid request. A separate 120-group exercise reproduced seven aborted reads for oversized requests and nine for incorrect content types. The server now finishes sending the error before discarding pending input for up to 50 ms and 4 KiB. The next run (`efb778fa`) exposed rounding in the new timeout check. Subtracting elapsed time from the budget now keeps the exact bound even when the clock returns the same value twice. [Issue #41](https://github.com/fantuz/adamaudio-controller/issues/41) tracks both observations.

The [first packaging run](https://github.com/fantuz/adamaudio-controller/actions/runs/50164933770) stopped after both Linux builds rejected a legitimate MIDI library directory ending in a period. The fix accepts such paths in Linux inventories on POSIX hosts. Windows still rejects them. The additional regression checks both platforms and preserves the rejection of parent and empty components. [Issue #38](https://github.com/fantuz/adamaudio-controller/issues/38) records the package retest.

The same workflow's [Intel macOS run](https://github.com/fantuz/adamaudio-controller/actions/runs/50164933770/job/154697506624) recorded no actions in the timed Tools navigation test. Space on the focused Tools button now opens its menu explicitly. The regression checks that the menu is visible, uses the arrow keys to reach every enabled action and checks dismissal with Esc. It no longer relies on a fixed timer.

## v1.8.0 Studio projects

**[Release qualification for 5a14306](https://github.com/fantuz/adamaudio-controller/issues/35#issuecomment-7818799736).** The [results sheet](VALIDATION-v1.8.0.csv) records 24 passed checks and eight deferrals. The [six native builds](https://github.com/fantuz/adamaudio-controller/issues/35#issuecomment-7818681407) each passed 902 tests without skips. The [Windows layout retests](https://github.com/fantuz/adamaudio-controller/issues/32#issuecomment-7818196040) passed on both architectures. GitHub cancelled one [Apple silicon job](https://github.com/fantuz/adamaudio-controller/issues/35#issuecomment-7818490576) before it obtained a runner. The retry passed on the same commit.

All 30 public asset records and 29 checksum entries matched. The three Windows x64 packages, manifest and checksum list were downloaded and hashed. A hosted Windows x64 runner verified clean installation and uninstall. Windows Sandbox upgraded from v1.7.0 and matched all 351 payload files. Both CLI distributions passed. All 49 focused tests passed with modules loaded from the installed archives. A Studio workspace made with v1.7.0 survived a portable project round trip in v1.8.0, including independent undo. The original file remained unchanged.

Visible Demo interaction, ARM64 installer execution, physical devices, individual Left and Right restores, microphone and playback, real MIDI and a running Home Assistant deployment remain **NOT RUN**.

**[Windows Sandbox x64 retest, 17 December 2026](https://github.com/fantuz/adamaudio-controller/issues/35#issuecomment-7818023544).** All 902 tests passed in 111.246 seconds, including 49 focused project checks. External networking, microphone, camera and clipboard sharing were disabled. All 80 scenario checks passed. The run completed 50,000 linked steps and 1,000 group commands with no unrelated writes or final drift. Idle pixels and focus held for 60.2 seconds. Traced heap growth was 5,406 bytes. At four scales, 96 settled project frames and 192 Studio frames during polling matched. These comparisons are offscreen.

The [initial 901-test run](https://github.com/fantuz/adamaudio-controller/issues/35#issuecomment-7817787652) passed locally but [both Windows builders](https://github.com/fantuz/adamaudio-controller/issues/35#issuecomment-7817912982) found horizontal scrolling at 960 × 585. With fallback font metrics, Scenes needed an extra 24 pixels and Timeline needed 218. The [corrected layout](https://github.com/fantuz/adamaudio-controller/issues/32#issuecomment-7817989084) wraps controls to match available space. Both pages now show zero extra width in the same local check. The suite retains the long-name assertion and adds an 18-point text test.

See the [practical walkthrough](PROJECTS.md), [results by scope](VALIDATION-v1.8.0.csv) and [release tracker](https://github.com/fantuz/adamaudio-controller/issues/35). Use a temporary Studio with its default rooms. The project tests exercise Demo copies and local services only.

```sh
python -m unittest tests.test_projects tests.test_scenes tests.test_timeline tests.test_projectui
```

| Tests | Required observations |
| --- | --- |
| [Portable files](../tests/test_projects.py) | Round-trip 32 pairs with independent undo histories, 64 scenes and 128 cues. Open stopped, including a cue at zero. Protect existing data on corrupted checksums, invalid targets or failed replacement. |
| [Scenes and A/B](../tests/test_scenes.py) | Apply by stable ID. Reject stale state, unintended pairs and ceiling violations including Dim restore points. Inject a failed second pair and verify rollback of settings and undo history. Switch 1,000 times and restore the baseline. |
| [Timeline](../tests/test_timeline.py) | Check offsets from zero through 86,400 seconds. Run delayed cues once and in order. Stop on drift, reject ties and verify restart. |
| [Desktop](../tests/test_projectui.py) | Check isolated editing, explicit transfer, cancelled confirmation, foreign target refusal, real timer, comparison history, stopping on close and starting with services off. |

Use the regression, loopback and endurance procedures below. Exercise all three project pages at 100%, 125%, 150% and 200% and compare eight settled frames per page and scale. Test the six Studio pages separately during polling. Verify both CLI packages and repeat the four focused suites against installed modules after upgrading a clean Windows Sandbox guest from v1.7.0. Keep visible and physical observations separate.

## v1.7.0 calibration workbench

**[Release qualification for 4dc8243](https://github.com/fantuz/adamaudio-controller/issues/30#issuecomment-7817407034).** The [results sheet](VALIDATION-v1.7.0.csv) records 27 passes and eight deferred checks. All [six native jobs](https://github.com/fantuz/adamaudio-controller/issues/30#issuecomment-7817142656) ran 853 tests without skips. Windows x64 passed a clean installation and uninstall on the hosted runner and an upgrade from v1.6.0 in Windows Sandbox. All 351 installed payload files matched the public desktop ZIP. All 60 focused tests passed against 71 modules loaded from installed archives. Both CLI distributions agreed on the simulated stereo report.

The [prior Windows Demo timeout](https://github.com/fantuz/adamaudio-controller/issues/30#issuecomment-7816760112) did not recur in ten additional guest runs. The first [publication attempt](https://github.com/fantuz/adamaudio-controller/issues/30#issuecomment-7817354088) timed out during upload. A retry using the same build artifacts succeeded. All 30 public asset records and 29 checksum entries matched. The three Windows x64 packages, checksum list and manifest were downloaded and hashed separately.

Visible Demo interaction, ARM64 installer execution, physical devices, individual Left and Right restores, microphone and playback, physical MIDI and a running Home Assistant deployment remain **NOT RUN**.

**[Windows Sandbox x64, 17 December 2026](https://github.com/fantuz/adamaudio-controller/issues/30#issuecomment-7816701193).** All 853 tests passed in 115.816 seconds, including 60 workbench tests. External networking, microphone, camera and clipboard sharing were disabled. All 80 fault cases passed. 50,000 linked steps and 1,000 group commands completed with no unrelated writes or final drift. Idle pixels and focus held for 60.7 seconds. Traced heap growth was 5,314 bytes. Across four scales, 128 settled workbench frames and 192 Studio frames during polling matched. These comparisons are offscreen.

See the [feature guide](CALIBRATION.md), [results by scope](VALIDATION-v1.7.0.csv) and [release tracker](https://github.com/fantuz/adamaudio-controller/issues/30). Keep the microphone disconnected. Use generated data and temporary files.

```sh
python -m unittest tests.test_miclab tests.test_subfit tests.test_rehearsal tests.test_stereoreview tests.test_workbench
python run_cli.py stereo-review --demo --json
```

| Tests | Expected observations |
| --- | --- |
| [Microphone](../tests/test_miclab.py) | Correct the clean trial within 0.1 dB. Verify sign, orientation, atomic library save and rejection of damaged files. Block review if either SNR falls below 20 dB. |
| [Stereo review](../tests/test_stereoreview.py) | Recover +1.50 dB within 0.1 dB. Locate peaks at 63, 112 and 197 Hz within 5%. Locate all six arrivals within 0.1 ms. Reject mismatched, sparse and flagged inputs. |
| [Subwoofer](../tests/test_subfit.py) | Verify independent filter math and timing within 0.25 ms. The example should give 80 Hz, inverted sub and 3.50 ms on Sub. Reject missing phase and unconfirmed timing. |
| [Recall](../tests/test_rehearsal.py) | Restore both sides after completion and interruption on five Demo profiles. Stop on corrupt backups, drift or stale preflight. Flag even a one-step mismatch. |
| [Workbench](../tests/test_workbench.py) | Check menu access, all four pages, band rollback, reference confirmation, baseline correction and redacted reports. |

For a full run, follow the regression and stress procedures below. Check the four workbench tabs at 100%, 125%, 150% and 200% with eight settled frames per tab and scale. Compare focus and pixels. Repeat the Studio polling check separately. After publication verify the installed modules against these same five suites and compare the installed and standalone CLI results. Visible interaction, live readback, microphone capture and playback require separate verification.

## v1.6.0 Studio

The [v1.6.0 results sheet](VALIDATION-v1.6.0.csv) records the [native workflow](https://github.com/fantuz/adamaudio-controller/actions/runs/50117273212), Windows Sandbox tests and [public package verification](https://github.com/fantuz/adamaudio-controller/issues/21#issuecomment-7815594859). It lists 19 passing checks and eight deferred checks. Each hosted architecture ran 793 tests. Windows x64 also passed an upgrade from v1.5.0, comparison of all 351 installed files with the desktop archive and 39 focused tests against installed modules. The Windows ARM64 installer was built. Its installation on ARM64 remains unverified.

**Windows Sandbox x64, 17 December 2026.** All 793 tests passed, including 39 focused Studio checks. External networking, microphone, camera and clipboard sharing were disabled. Ruff, CLI version, Demo startup, 80 saved and reopened fault cases and both variants of each Home Assistant package passed. A separate exercise ran 50,000 linked half-steps, with stable idle frames and focus over 60.2 seconds.

| Area | Tests | What to verify |
| --- | ---: | --- |
| [Room and group model](../tests/test_studio.py) | 10 | Identical A7V pairs, undo across restart, 1,000 operations, level limits, malformed files and atomic save failures |
| [Studio desktop](../tests/test_studiorooms.py) | 8 | Creation and duplication, groups, dashboard sync, evidence, isolated recovery, previews, modal ownership and steady frames during polling |
| [Network lab](../tests/test_studiolab.py) | 10 | UDP and TCP peers, lost acknowledgements, partial operations, identity changes, target switches, read-only subs and CLI limits |
| [Targeted automation](../tests/test_studioauto.py) | 11 | HTTP and OSC readback, old credentials, Home Assistant payloads, MIDI drafts and cancellation between same-model rooms |

The additional [32-device stress test](../tests/stress_studiolab.py) passed 1,000 group commands in 22.38 seconds inside Windows Sandbox. The four targeted monitors each accepted 1,000 writes. The other 28 devices received zero writes, no packets were dropped and every device finished at its original settings.

Run the extra checks separately from the full suite. The Home Assistant template check needs PyYAML and Jinja2.

```sh
python -m unittest discover -s tests -p "test_studio*.py" -v
python -m tests.stress_studiolab
python -m tests.check_homeassistant
```

The [Studio walkthrough](STUDIO.md) uses simulation and loopback only. Offscreen frame comparisons cannot exclude brief display effects between samples. Physical speakers, audio, hardware MIDI and a deployed Home Assistant instance remain deferred. See the [milestone](https://github.com/fantuz/adamaudio-controller/milestone/3) and [release tracker](https://github.com/fantuz/adamaudio-controller/issues/21) for build and download verification.

## v1.5.0 local automation

**Passed on 17 December 2026 in Windows Sandbox x64.** With networking, clipboard and microphone redirection disabled, the final run passed 754 tests, Ruff, Demo startup and the YAML/Jinja checks. All eight network scenarios passed across five simulated monitor models before and after plan reload (80 cases). The stress run completed 50,000 linked half-steps in 50 sessions. Idle frames and focus stayed stable over 60.2 seconds.

An earlier run exposed a timing issue when reading mute or Dim immediately after a Demo command. The desktop now publishes the verified status in the same result handler. The six-action sequence also passed 30 consecutive local repetitions after the fix. The rendering checks sampled offscreen Qt frames.

The [v1.5.0 milestone](https://github.com/fantuz/adamaudio-controller/milestone/2) tracks the implementation and [release verification](https://github.com/fantuz/adamaudio-controller/issues/13). The 97 new tests use synthetic readings, temporary settings and IPv4 loopback.

| Area | Tests | Coverage |
| --- | ---: | --- |
| [HTTP and access rules](../tests/test_automation.py) | 26 | Allowed fields, authentication, malformed input, single monitor assignment, expiry, command throttling and shutdown |
| [Desktop integration](../tests/test_automationui.py) | 12 | OSC to HTTP readback, six Home Assistant actions through the Demo worker, manual input priority, connection changes, busy ports, stale state and steady frames |
| [OSC](../tests/test_osc.py) | 24 | Datagram shapes, unavailable trim, real loopback exchanges, malformed packets, shared permissions and rate limits |
| [Home Assistant](../tests/test_homeassistant.py) | 12 | Eight entities, optional fixed actions, secret references and unavailable values |
| [MIDI mapping](../tests/test_midiprofiles.py) | 23 | Offline previews, relative dial formats, conflicts, invalid files, round trips, disconnection and explicit replacement |

Run the commands below from a clean checkout with the development dependencies. For Windows Sandbox, stage the checkout, Python environment and optional parser dependencies before launching. Disable networking and microphone redirection. Local loopback remains available for the protocol tests.

```sh
python -m ruff check .
python -m unittest discover -s tests -v
python run.py --smoke-test
python run_cli.py scenarios --model A7V --save demo-plan.json --json
python run_cli.py scenarios --open demo-plan.json --json
python -m tests.stress_demo
```

Use a fresh plan filename for each model. The optional `python -m tests.check_homeassistant` check needs PyYAML 6 and Jinja2 3. It parses both package variants and renders the availability and value templates offline. The application has no dependency on those two libraries.

**Scope.** No physical MIDI input, live monitor or subwoofer operations, acoustic playback, microphone capture or installed Home Assistant system are part of these checks.

## v1.4.0 offline checks

On 17 December 2026 the Windows x64 preflight passed **657 tests**, Ruff, the source startup check and the packaged desktop smoke check. The [v1.4.0 milestone](https://github.com/fantuz/adamaudio-controller/milestone/1) tracks the six features and publication. The [offline guide](OFFLINE.md) gives a reproducible example for each one.

| Feature | New tests | Observed result |
| --- | ---: | --- |
| [Repeated steps](../tests/test_stepcheck.py) | 30 | Checked both signs, baseline drift, spread, clipping, compressed steps, CSV round trips and meter resets. A repeatable step can still miss the target. |
| [Multi-position EQ](../tests/test_multieq.py) and [dialog](../tests/test_multiequi.py) | 26 | The conservative plan selected the shared peak around 80 Hz. The conflicting example warned about higher error at one seat. Recomputed each filter's contribution independently. |
| [Stereo health](../tests/test_stereohealth.py) | 27 | Checked expected offsets, two-sided drift, missing trim, firmware and capability evidence, duplicate identities, report privacy and invalid input. |
| [Subwoofer alignment](../tests/test_alignment.py) | 23 | Recomputed the ranked candidates with the room planner at every test position. Covered edge seats, unavailable locations, changing the search, cancellation and retaining the original plan. |
| [Fault scenarios](../tests/test_scenarios.py) and [dialog](../tests/test_scenarioui.py) | 30 | Ran eight scripted failures on loopback. Checked plan validation, cancellation, result export and the CLI. An endpoint move uses a new local port. |
| [Persistent recovery](../tests/test_recovery.py) and [dialog](../tests/test_recovery_ui.py) | 34 | Terminated a child process after Left was verified, detected the journal in a new session and recovered after confirmation. Also exercised stale locks, invalid packages, damaged files and a second interruption. |

The [stress test](../tests/stress_demo.py) completed **50,000 linked half-steps** across 50 Demo sessions on five A Series models. The idle check matched frames and focus every five seconds for 60 seconds. Separate offscreen checks at 768 × 552 and 905 × 610 found stable frames for the step, multi-position EQ, stereo health and alignment dialogs. Physical display flicker, live discovery, monitors, subwoofers, microphone input and acoustic playback remain unverified for this release.

Run from the repository root with the development dependencies installed.

```sh
python -m ruff check .
python -m unittest discover -s tests -v
python run.py --smoke-test
python run_cli.py scenarios --json
python -m tests.stress_demo
```

## v1.3.1 Windows Demo results

**Validated in Demo mode on 17 December 2026.** The user confirmed that the installed Windows x64 app worked normally with no visible flicker. The [results sheet](VALIDATION-v1.3.1.csv) records this observation separately from the automated checks.

The upgrade from v1.3.0 to [v1.3.1](https://github.com/fantuz/adamaudio-controller/releases/tag/v1.3.1) passed the startup check. All 351 installed payload files matched the verified release ZIP. All 89 focused tests passed against the installed modules.

| Installed app check | Result |
| --- | --- |
| EQ layout | All 15 Plan EQ controls and 11 Before / after controls were reachable by keyboard. The example fit at 800 × 600 and 768 × 552 without scrolling. |
| Analysis warnings | **Mixed mic correction** remained visible through project save, HTML and CSV export, and reopening. The printable report excluded the save confirmation. |
| Explorer | The Sub8 PRO Shape reply read **1 byte**. The byte-count checks passed for 88 simulated monitor entries and 33 entries each for Sub8 PRO and Sub10 PRO. |
| Rendering | Offscreen Qt checks found no unexpected changes in 174 idle samples, 238 samples of seven static controls during volume and mute actions, or 400 Explorer frames. |

Live LAN discovery, physical monitors and subwoofers, microphone capture and playback remain deferred. The evidence filenames in the sheet refer to the local run under `build/installed-131/`.

## v1.3.1 offline checks

The Windows x64 preflight on 16 December 2026 passed **487 automated tests**, Ruff, the source startup check and the packaged application smoke test. Checks used Demo, synthetic response curves, offscreen Qt and local loopback peers. Live discovery, physical monitors and subwoofers, microphone capture and playback remain deferred.

| Regression | How to check | Result |
| --- | --- | --- |
| [EQ layout](../tests/test_viewports.py) | Open **Analysis & calibration → EQ & compare → Example**. Switch between **Plan EQ** and **Before / after**. Resize from 800 × 600 to 768 × 552 and back to 1010 × 728. | The v1.3.0 plan needed 85 px of horizontal and 124 px of vertical scrolling at 800 × 600 on Windows. With v1.3.1 both scroll ranges stayed at zero for the example at all three sizes and 100%, 125%, 150% and 200% scale. Settings survived resizing. |
| [Analysis warnings](../tests/test_calibration_workflow.py) | Compare one corrected curve with an uncorrected curve. Save the project, then export HTML and CSV. Return to **Plan EQ**. | **Mixed mic correction** stayed visible beside each confirmation. The HTML kept the warning and omitted the private save name. Switching modes cleared the comparison warning. |
| [Explorer](../tests/test_diagnostics.py) and [sensor messages](../tests/test_sensors.py) | In Sub8 PRO Demo, inspect **Requests → 506 → Shape**. Exercise empty, unknown and multi-byte counts and malformed simulated sensor replies. | The Shape detail ended in `1 byte  ·  04`. Zero and larger counts used “bytes”. Unknown counts were omitted. |

The [stress test](../tests/stress_demo.py) completed 10,000 linked half-steps over 50 Demo sessions. Offscreen idle frames and focus stayed stable for 60 seconds. This check does not measure flicker on a physical display.

## v1.3.0 offline checks

On 16 December 2026 the Windows x64 preflight passed **483 automated tests**, Ruff, the source startup check and the packaged desktop smoke test. The checks used Demo, simulated measurements, offscreen Qt and peers bound to 127.0.0.1. Physical monitors and subwoofers, LAN discovery, microphones, playback and the official firmware updater were excluded.

| Feature | Exercise and evidence |
| --- | --- |
| [ADAM Control comparison](AUDIT.md) | Compared Flat and Manual delays with controller presets and single-panel backups. Checked missing positions, mismatched models and damaged files. Gain and Ext trim remain separate. |
| [Firmware audit](../tests/test_audit.py) | Compared two exports, checked dates, build IDs, component versions, settings, object changes, rejected serial mismatches and inspected the redacted output. [GUI tests](../tests/test_auditui.py) exercise the Tools menu and both examples. |
| [Timing](../tests/test_activity.py) | Confirmed nearest-rank P95 and P99, average absolute successive changes, threshold boundaries, filtering, failed actions, rollover, redaction and stable repeated plot frames. |
| [Calibration and EQ](../tests/test_calibration_workflow.py) | Repeated simulated Left sweeps, reviewed one limited cut and tested both microphone file conventions. Checked confidence labels, unstable repeats, double correction, mixed correction warnings and project reopening. |
| [Lab replay](LAB.md#record-and-replay) | Captured settings, panel and preset readings, a failure and recovery. Saved, reopened, stepped and replayed a pair. Checked invalid files, bounds, cleanup and refusal of a control write over loopback. |
| [Sub PRO](SUBWOOFERS.md) | Exercised both models in Demo and over TCP. Checked the read-only methods, unknown revisions, malformed replies, unsupported properties and an independent [TCP fixture](../tests/test_tcpreader.py). |

The extra [stress run](../tests/stress_demo.py) exercised 10,000 linked half-steps over 50 Demo sessions. The startup check now waits for worker readiness with a deadline. Offscreen frames and keyboard focus stayed stable for 60 seconds. These checks cannot establish physical display or monitor behaviour.

Run the following from the repository root with the development dependencies installed.

```sh
python -m ruff check .
python -m unittest discover -s tests -v
python run.py --smoke-test
python -m tests.stress_demo
```

## v1.2.1 offline checks

On 16 December 2026 the Windows x64 preflight passed **443 tests**, Ruff lint, offscreen startup and the packaged desktop smoke test. The [Demo stress test](../tests/stress_demo.py) completed 10,000 linked half-steps across 50 sessions. Offscreen idle frames and focus stayed stable for 60 seconds. Physical display, speaker, subwoofer, LAN discovery, microphone and playback checks were deferred.

### Dashboard timing

On this PC, quick commands could finish within one tick of the clock used by v1.2.0. We repeated the same 30 linked half-steps in the [loopback lab](LAB.md#try-a-stereo-pair) with each version. We compared each exported `last_ms` value with a separate high-resolution measurement around the start and completion callbacks. The table groups the samples by simulated delay. The on-screen tile combines up to 120 recent actions.

| Version | Left reply delay | Steps | False zeros | Median of reported times | Reference median |
| --- | --- | ---: | ---: | ---: | ---: |
| v1.2.0 | None | 24 | 13 | 0.00 ms | 6.53 ms |
| v1.2.1 | None | 24 | 0 | 6.29 ms | 6.29 ms |
| v1.2.0 | 4 ms per reply | 6 | 0 | 101.50 ms | 98.65 ms |
| v1.2.1 | 4 ms per reply | 6 | 0 | 103.16 ms | 103.16 ms |

Each step includes multiple requests and readback. The times depend on the PC and its workload. This comparison checks the accuracy of the timer and gives no estimate of audio latency.

To repeat the [regression tests](../tests/test_desktop.py), run `python -m unittest discover -s tests -p test_desktop.py -v`. They use a controlled clock to check quick and delayed replies, the 120-action window, exclusions, reset, the displayed median and numeric JSON values. A positive median smaller than 0.1 ms displays as `<0.1 ms`. An empty session displays a dash.

The Windows offscreen display check covered six labels from an empty session through 103.2 ms at 100%, 125%, 150% and 200% scaling. All 24 combinations fit. The median tile stayed identical across four refreshes per combination.

### Repeat the timing check without speakers

1. Start in Demo, open **Dashboard** and connect a [virtual pair](LAB.md#try-a-stereo-pair) with A7V on Left and A8H on Right. Verify **LAB · READ**, select **Enable control** and check for **LAB**.
2. Alternate **−** and **+** in 0.5 dB steps. Let each action finish. Export the Dashboard JSON immediately after a step and check `last_ms`. A later background poll can replace that value.
3. In the left lab card, set **Reply behaviour → Delay** to 4 ms and repeat. Expect the operations to take longer since several replies contribute to one step. The rolling median can still reflect the earlier, faster actions.
4. Choose **Clear faults**, then **Stop lab**. Check that the controller returns to **DEMO** and starts a fresh session.

## v1.2.0 offline checks

On 16 December 2026 the Windows x64 preflight passed 440 tests, Ruff lint, the offscreen startup check and a local Windows desktop package smoke test. These are software results. Live LAN discovery, monitor, subwoofer, microphone and playback tests remain deferred.

| Check | Evidence |
| --- | --- |
| [Controller](../tests/test_desktop.py) and [display scaling](../tests/test_viewports.py) | The direct model selector survives restart. The shortcut editor rejects duplicates. Offscreen checks covered 48 combinations of view, size and scale from 100% to 200% with stable idle frames. |
| [Presets](../tests/test_presets.py) and [preset interface](../tests/test_presetui.py) | Verified both channels on five simulated models, interrupted after Left and restored the previous pair. The worker blocks live recall. |
| [Room sessions](../tests/test_room_session.py) | Reopened derived graphs and repeats. Checked damaged files, recovery separation, repeatability, L/R analysis and the approximate A7V EQ ranking. |
| [Placement](../tests/test_placement.py) | Checked an axial mode, a pressure node, a reflected path, aligned and opposing crossover outputs, invalid geometry and file exchange. |
| [Virtual lab](LAB.md) | Tested all seven profiles with local UDP or TCP, including lost replies, delays, replacement identities, read-only subs and 100 gain changes across 25 fresh pairs. |
| [Dashboard](../tests/test_desktop.py) | Checked timing and error counters, stale readings, redaction and export without extra device requests. |

Run these commands from the repository root after installing the dependencies. The optional [stress test](../tests/stress_demo.py) exercised 10,000 linked half-steps across 50 fresh Demo sessions, then checked keyboard focus, rendered pixels and Python heap growth for 60 seconds. It does not measure native heap use or physical display flicker.

```sh
python -m unittest discover -s tests -v
python run.py --smoke-test
python -m tests.stress_demo
```

### Try the new tools in silence

1. In the main window, choose **Demo model → A4V**. Verify **A4V Controller** and **DEMO**. Restart and check that the same model opens. Try **Tools → Compact view → Full view**.
2. Follow the [stereo preset recovery exercise](PRESETS.md#recall-and-recover-in-demo). Open **Dashboard** and check the change log. Export a session and verify the file contains no serials or addresses.
3. [Simulate repeated room sweeps](MEASUREMENTS.md#try-it-in-silence) and [compare two seating positions](PLACEMENT.md#compare-a-seating-change). Keep the audio source on simulation.
4. Start the [loopback lab](LAB.md#try-a-stereo-pair), test a delayed reply and stop the lab. Check that the controller returns to Demo. Do not use LAN discovery for this exercise.

## v1.1.0 Windows Demo results

**Validated in Demo mode on 16 December 2026.** The user confirmed that the installed Windows app responded to clicks, switched between Demo profiles and showed no unexpected flicker. All seven offline and Demo cases passed. The [v1.1.0 results sheet](VALIDATION-v1.1.0.csv) separates the user's observations from the automated checks.

Offscreen tests of the installed app's modules switched through A4V, A44H, A7V, A77H and A8H. All 480 control checks passed. Each of the 15 clicks during delayed replies triggered exactly one request to open the rear panel. Another 87 offline tests passed, including the read-only Sub PRO examples.

Live monitor, subwoofer, microphone and playback tests remain deferred. Evidence filenames in the results sheet refer to the local run under `build/installed-110/`.

### Switch Demo profiles

In v1.2.0 the selector is also directly available at the bottom left of the main window. The steps below cover the original v1.1.0 dialog.

1. With **DEMO** visible, click **Connect monitors** near the bottom of the main window.
2. In **Monitor connection**, go to the bottom row. Skip the network search and address fields.
3. Open **Demo model**, select **A4V** and click **Use simulated monitors**. Changing the dropdown alone leaves the current pair active.
4. Check that the heading reads **A4V Controller** and the **DEMO** badge remains visible. Repeat for other models. Choose **A7V** to return to the default pair.

![Monitor connection dialog with A4V selected beside Use simulated monitors in the bottom row](../assets/demo-model.png)

Each new demo starts with fresh temporary history. To repeat the control checks, step down and back up by 0.5 dB, toggle Mute, change an LED value and restore the original from History before switching models.

## Earlier validation

The [Phase 1 report](VALIDATION-v1.0.0.md#phase-1-results) compares the [v1.0.0 baseline](VALIDATION-v1.0.0-baseline.csv) with the [patched Windows build](VALIDATION-v1.0.0.csv) that preceded v1.0.1. The sheets preserve the version and build identifiers actually tested. The release workflow reruns the offline suite on all six build targets.

See the [earlier hardware results](A7V-HARDWARE.md) for tested values, LED observations, voicing changes and independent restoration checks.

## Firmware inventory and replay

Run `python -m unittest tests.test_inventory_preview tests.test_inventory tests.test_inventory_ui tests.test_inventory_safety tests.test_deviceinfo tests.test_diagnostics tests.test_audit tests.test_auditui -v` with `QT_QPA_PLATFORM=offscreen`. [Issue #102](https://github.com/fantuz/adamaudio-controller/issues/102) tracks this development work separately from the v2.6 series.

1. In Demo, open **Tools → Device & firmware info…**. Read both positions and open **Inventory…**. Check that each column retains its own model, support, age and values. Reopen the inventory without refreshing. At 60 seconds the expired build, ID and bootloader must all be unknown.
2. Follow the [replay timeline](INVENTORY-PREVIEW.md#replay-faults-in-demo). Check each slot after every step. Expect zero additional session requests, zero writes and no change in the original pair. Verify the two simultaneous A7V slots independently. No reply may update a different slot or revive an expired ticket.
3. In Explorer, read the Sub PRO examples. Open **Firmware → Inventory…** and confirm read-only scope with unknown application firmware. Selecting a different target must clear the inventory. The automated fixtures also exercise all five A Series profiles, an unknown model and an unrecognized manufacturer.
4. Simulate a stalled worker in Device information and Explorer. Verify **No reply**, cancellation, rejection of a late response from the same device and no further operation until the worker drains. For a Device information timeout, verify the Session dashboard clears the old firmware, counts one failure and preserves transport counters. Retry with a fresh request.
5. Compare known local and dated packages with synthetic A7V application evidence. Verify all three outcomes. In Demo or with incomplete evidence the comparison must remain unknown. Open **Update guide** and check that it starts no external application.
6. Leave a synthetic report in the save chooser until a reading expires. Verify the saved slot omits expired versions and package details. Export to a new temporary JSON file. Confirm the source and replay flag, anonymized slots and absent private data. Repeat with the same path and verify the original bytes are intact. Keep hardware, LAN interoperability, acoustic tests and comparisons with the vendor utility **NOT RUN** unless separately authorized.

## Multi-model LAN tests

On 16 December 2026 the Windows x64 v1.1.0 preflight passed all 396 offline tests, Ruff and the offscreen GUI smoke test. The following tests use synthetic replies, loopback sockets, temporary files and the offscreen GUI. They need no monitors, subwoofer, microphone or sound output.

From the repository root, install the dependencies in `requirements.txt` and run the following commands in the project environment. The first two suites exercise the active profiles. The final command runs all offline checks, including TCP, firmware comparisons, backup compatibility and release assembly.

```sh
python -m unittest discover -s tests -p test_series_wire.py -v
python -m unittest discover -s tests -p test_demo_session.py -v
python -m unittest discover -s tests -v
```

| Case | Expected result |
| --- | --- |
| [Discovery](../tests/test_discovery.py) and [retry](../tests/test_searchretry.py) | Explorer finds UDP and TCP advertisements in one timed search. Distinct transports can share the same host and port. Connection sees UDP only. No discovery result triggers a connection. |
| [Active A Series UDP controls](../tests/test_series_wire.py) | An independent simulator receives real datagrams over loopback. Test A4V, A44H, A7V, A77H, A8H, A8H L and A8H R. Exercise gain in both directions, mute, wake, input, Identify, voicing, EQ, delay and LEDs. Restore the initial values and compare state. Verify A8H stereo offsets, Dim, per-channel mute and trim. |
| [Incompatible or changing devices](../tests/test_series_wire.py) | Reject wrong classes, versions, roles, ranges and stale readback. Refuse both writes when one partner fails preflight, including A7V paired with A4V. Stop on same-serial model replacement. Subwoofers and unrecognized devices receive no control writes. |
| [Model-specific Demo](../tests/test_demo_session.py) | [Switch Demo profiles](#switch-demo-profiles) for each of the five models. Verify the heading, 0.5 dB steps, mute, brightness and both history entries for each monitor with network sockets disabled. |
| [A Series and Sub PRO inspection](../tests/test_explorer_wire.py) | A7V over UDP retains its application and panel reads. Other recognized models get standard queries in Explorer, even when their editable name is A7V. Unrecognized hardware stops after identity. |
| [TCP framing](../tests/test_tcpreader.py) | A simulated Sub8 PRO replies with a mixture of fragmented and coalesced frames, a stale reply, a heartbeat and an unsupported method. An invalid size, disconnect or timeout ends the snapshot. |
| [Model checks and firmware](../tests/test_models.py) | Compare the two recorded A7V build IDs with a temporary package index. Verify older, matching, newer and unavailable results. Test damaged indexes and reject unrecognized classes, bad ranges and manufacturer mismatches. No component or Sub PRO package is taken as proof of installed firmware. |
| [Explorer](../tests/test_diagnostics.py) and [CLI](../tests/test_cli.py) | A demo subwoofer shows four illustrative settings. No links open automatically. TCP requires an explicit read. Redacted exports and offline comparison exclude roles and serials. |

### Optional hardware validation for a new model

1. Keep other controllers closed. Open **Explorer → Find devices** and choose one endpoint. For Sub PRO record whether discovery lists a TCP endpoint. Use the advertised port. Skip the test if the transport is unavailable.
2. Select **Read device**. Compare the reported manufacturer and model to the label on the device. Check the transport, firmware components, object roles, standard settings and sensor classes. Record unsupported getters separately. Leave physical settings unchanged.
3. Export a redacted snapshot and take a second reading. Use **Compare** to check repeatability. Review both files before sharing. Keep any full report with addresses, roles, serials and reply bytes private.
4. Close the controller. If you need to verify an official update offer, follow the [firmware guide](../README.md#check-for-a-firmware-update). Stop before installing any update. Record the utility version and any offer separately from the reported firmware.

To move an experimental control to hardware-verified status, collect per-model evidence for object IDs, roles, value widths, limits, units and mode restrictions. Test one reversible setting at a time with upstream audio muted, a fresh backup and explicit approval. Check readback and the physical result, then independently confirm restoration. Never apply an A7V backup to another model.

## Navigation and discovery

The v1.0.2 tests use virtual speakers, simulated policy changes and synthetic discovery replies. Run the two suites from the repository root without a LAN connection.

```sh
python -m unittest discover -s tests -p test_refresh.py -v
python -m unittest discover -s tests -p test_searchretry.py -v
```

| Case | Expected result |
| --- | --- |
| [Navigation during a command](../tests/test_refresh.py) | Rear panel opens once after a successful Mute. Connection, Rear panel, Explorer, Tools and Lock retain their enabled state. A pending mute or lock takes priority. A failed write discards the panel request. |
| [First search in either dialog](../tests/test_searchretry.py) | An empty result and a change from missing to matching allow trigger one retry. A status read in progress delays the retry within the original deadline. Discovery never connects a monitor or enables control. |
| Rule matching and fallback | Check executable, active profile, direction, enabled state, UDP and port 5353. Existing allow, matching block, unavailable policy, successful results, errors and non-Windows searches do not trigger an automatic retry. |
| Cancellation and typing | A stale response, a closed dialog or a timeout cannot start another search. Changing an address cancels the wait. A late result in Connection preserves the edited address. |

**Deferred Windows check.** On a trusted test LAN, use a copy that naturally gets a first-run prompt. Leave the search window open while deciding how to respond. If you grant access after the initial search finishes, look for one new search and verify its results. An existing rule can mean no prompt appears. Record that case separately. Do not remove rules to force a prompt. No speaker writes are needed.

## Start with Demo

Confirm the **DEMO** badge first. In v2.2.0, [enable Demo](../README.md#optional-demo) if needed. Press minus once and check that both readouts decrease by 0.5 dB. Open Rear panel, save a backup and change delay or an LED setting. Apply the simulated change. Load the file, check the preview, apply it and confirm the original values return. Select UNR in the main window to try the EQ controls. Select Ext to try delay. Compare the two channels independently.

## Check microphone and room tools in silence

Follow [Try it in silence](MEASUREMENTS.md#try-it-in-silence). The demo meter should report the half-decibel change. Confirm that three simulated sweeps produce three traces and that the report marks them as simulated. A fresh run with the same side, tag and position should replace its earlier trace. Change position and repeat to check the average.

The automated suite checks known gain, delay, clock drift, polarity, clipping, missing timing cues, spatial averages, file exports and input calibration. Fake audio endpoints exercise confirmation, interruption and cleanup without opening a microphone or playing a signal.

**Pending physical validation** can be combined in one session. Check a USB or built-in microphone with playback off first. Once routing and levels are independently confirmed, follow the [live sweep guide](MEASUREMENTS.md#run-a-live-sweep-when-ready). Compare repeated left and right takes, the combined response and a second position. Save the report before changing devices. Do not interpret a simulated graph as an A7V measurement.

## Check the EQ workspace

1. Open **Tools → Analysis & calibration → EQ & compare** and click **Example**. The default 40–500 Hz fit should lower predicted RMS deviation, with negative gains only. Change the target or cut limit and confirm a fresh fit. Set the low end above the high end and verify that the preview and filter export are cleared.
2. Choose **Before / after**. Toggle level matching. Save a project, clear the workspace and open it again. Check both selections, the displayed offset, the comparison CSV and the printable HTML report.
3. Import a v0.9 or later room report. A flagged take or Both should be available for comparison but blocked for planning. Check that a simulation cannot be presented as a real before/after result.
4. Load a valid target, then try the [combined target fixture](VALIDATION-v1.0.0.md#e4-regression-check) or a target starting at 80 Hz with the default 40–500 Hz range. Check that the previous target and prediction survive both failed imports. The CLI should reject each file with exit 2.
5. Follow the [file-only CLI examples](EQ.md#command-line). No command in that section needs a monitor. A separate live session is still needed to validate the microphone, physical acoustic results, external filter application and remeasurement.

## Check a layout and delay preview

1. In Demo choose **Tools → Speaker layout & calibration**. Change between Flat and Manual. Preview the Flat delay for Left. Only the delay should differ, at 1.2 ms. Revert without applying. Preview a Manual delay for Right, confirm it in Demo and check that Left did not change.
2. For a live test, close ADAM Control, keep the source level low and connect one A7V read-only. Compare the serial with the selected system. The other speaker should remain offline. Verify the firmware date and ID in **Tools → Device & firmware info** against the manufacturer's saved build if available.
3. Open the layout. Check the number of accepted subscriptions. If none are available, confirm the normal polling refresh still works. Preview only the matching delay. The preview must leave the current reading unchanged. Close without applying.
4. With a verified pair, enter the addresses in reverse order with matching enabled. Check both serials before enabling control. When a serial is missing or different, the controller must preserve the entered order. Test a manual assignment and reconnect read-only to verify persistence. Clearing assignments restores automatic matching.

## Try a controller in Demo

1. Select **Tools → MIDI & controllers**, scan, connect and learn one button and a relative dial. Check that learning changes only the mapping. Use the encoder's matching direction codes with acceleration disabled.
2. Choose **Done**, wait a moment, then turn the dial one tick down and one tick up. Check for two separate 0.5 dB updates. Hold a mute button and check it toggles only once. Release and press to undo.
3. Alternatively, enable global shortcuts in Settings. Map the four displayed key chords to a programmable USB device or Stream Deck. Test down, up, mute and Dim in Demo. Undo mute and Dim before continuing. Turn off shortcuts if your system reserves those keys.
4. Change the monitor connection. MIDI should disconnect. Confirm read-only operation before reconnecting MIDI and enabling any physical controls.

## Read a physical A7V

1. Close other controllers. Keep a physical source level control available. Mute the audio source upstream before selecting voicings or testing the rear knob. Ext ignores the rear level knob.
2. Use **Connect monitors**, select one monitor or a pair and connect read-only. Check the serials against the physical speakers. Open **Rear panel**. Save a backup of each monitor before editing. Files contain four EQ indices, delay, three LED settings and source voicing for reference.
3. Turn the level knob down and back to its mark, then cycle voicings, pausing five seconds per mode. Return to the initial mode. A constant digital gain value does not establish potentiometer position.
4. Close the panel before enabling writes. Make one change at a time. Confirm the monitor, old value and intended new value. Check readback and the physical control indication. If the monitor rejects an operation, check all settings before retrying. Multiple UDP commands cannot be atomic.
5. To restore, load the appropriate profile, inspect changes and explicitly apply. Reopen the profile in the other mode if any inactive controls were skipped. Profiles never switch voicing, change gain, mute, power or input, or replace proprietary DSP filters. Compare final settings and check the physical level knob before gradually bringing up the source.

## Check the LEDs without changing audio

1. Select one verified monitor and save its original settings. Record its voicing, input, sleep state, mute and reported gain separately. Leave the voicing and audio controls alone during LED checks.
2. With a clear view of the back, toggle **Rear LEDs** once and apply. Check the physical indicators and the **Reported** column. After about ten seconds, restore the original value and check both again.
3. Move to the front before toggling **Alternate colours**. Observe the status LED in the same operating state. Restore the original setting and confirm the colour returns. Record the physical observation separately from the reported switch value.
4. Reconnect read-only, save a second profile under a different filename and compare all eight settings and the voicing with the original. Verify the remaining monitor state separately. If a request times out, read the current state before attempting another change.

## Restore three LED settings together

Try this in Demo first. The example uses brightness 128, rear LEDs on and alternate colours off as the starting values. Always restore your own saved settings.

1. In **Rear panel**, select one monitor. Use **Back up…** to save the reported settings under a new filename. Keep this file unchanged. On a physical monitor, verify the serial and original voicing before enabling control.
2. Set brightness to a different, nonzero value and toggle both LED switches. Check that **Apply 3…** lists only the three LED settings. Cancel if any other control appears. Confirm and wait for readback and another refresh.
3. Save the temporary settings to a different file. Choose **Restore…** and select the **first** backup. The **Reported** column should still show the temporary values. **Restore preview** should show the originals, with exactly three differences.

![Demo restore preview with the original brightness and both LED switches ready to apply](../assets/restore-preview.png)

4. Confirm **Apply 3…** once. Wait for verified readback and another refresh. Save a third file and compare it with the first. The temporary file should differ only in those three settings and the checksum.
5. Close the panel and lock controls. For independent verification, reconnect read-only and compare a fresh backup with the original. Check voicing, input, mute, sleep and reported gain separately. If any operation times out, read the current values before sending another command.

The screenshot shows Demo. The [physical GUI test](A7V-HARDWARE.md#multi-setting-restore-through-the-gui) used a single A7V in UNR.

## Demo brightness and history timing

Run `python -m unittest -v tests.test_demo_session` in the isolated test
environment. Keep the real temporary history store. For each of the five
Demo models, check 128 → 32 → 128 on both simulated channels. Each edit
must deliver a queued result within five seconds and commit four history
entries. Test output includes elapsed milliseconds for dispatch, worker,
history and GUI delivery. A missed deadline fails even if teardown drains
the worker. Do not retry the write.

The recovery case blocks the first backup past a deliberate 20 ms deadline.
It must remain busy with no commit until released, then complete once,
restore both channels, preserve focus and remove the temporary database.

| 2026-12-19 software check | Result |
| --- | --- |
| [Original Windows ARM64 failure](https://github.com/fantuz/adamaudio-controller/issues/118#issuecomment-7868183720) | A77H timed out. The original run lacks phase timings. |
| [Windows x64 comparison](https://github.com/fantuz/adamaudio-controller/issues/118#issuecomment-7868549204) | Median wait across ten edits fell from 1,072 to 21 ms using completion signals. Slow commits exposed a polling timeout and two follow-on errors. This isolates test contention without establishing the historical runner's exact cause. |
| Revised test, Windows Sandbox x64 | All eight tests passed. 50 further edits had a median wait of 24.7 ms and p95 of 39.4 ms. All ten delayed edits completed within 856 ms. Hardware **NOT RUN**. |

## Verify history and one-click restore

Start in Demo. For a physical run, use a single verified A7V and leave its current voicing unchanged. Keep an independent JSON backup.

1. Open **Tools → Device & firmware info…**. Compare the controller build and hardware fields. Check that **Copy redacted summary** omits the serial, address and any personal note. A live read leaves control locked. Record the voicing, input, mute, power and trim.
2. Open **Rear panel → History…**. Save a snapshot of the last reading and export it. With a read-only connection you can review the list but cannot restore. Close both panels before enabling control.
3. Repeat steps 1 and 2 of [the three-LED check](#restore-three-led-settings-together). Open **History…** and select **Before edit**. Confirm that only the three LEDs differ. Check that **Verified edit** contains the temporary values.
4. **Restore selected** sends the changes immediately. Click once, wait for verified readback and another refresh. Confirm the original eight readings. Check that **Before restore** contains the temporary values and **Verified restore** matches the original.
5. Lock controls, reconnect read-only and compare a fresh export with the original. Check the other state fields separately. Reopen History on the same physical monitor after restarting the app to verify persistence. Demo history resets on reconnection.

For a brightness-only check, record the initial appearance of both indicators under the same lighting, angle and distance. Keep the source muted upstream, verify the target and edit only its front brightness. Compare each monitor with its own backup on reconnect. Record visible changes separately from the numeric setting. Equal values do not establish equal light output.

If a reading changed while History was open, refresh and review again. On a timeout check all eight values before deciding what remains to be restored. [Results on one A7V in Ext](A7V-HARDWARE.md#one-click-restore-after-the-firmware-update).

## Read-only command line

Run the executable from its extracted directory, using `./adamctl` or `.\adamctl.exe` as appropriate. Replace the sample IP with the discovered address.

```sh
adamctl discover
adamctl inspect 192.0.2.10 --json > before.json
adamctl panel 192.0.2.10 --seconds 60
adamctl inspect 192.0.2.10 --json > after.json
adamctl diff before.json after.json
```

## Preferences rendering fallback

[Issue #74](https://github.com/fantuz/adamaudio-controller/issues/74) recurred on the first v2.4.0 [publication run](https://github.com/fantuz/adamaudio-controller/actions/runs/50394878504/job/155482147211) after successful PR checks. The x64 Windows job failed one of 1,183 tests. No release was published by that run. Both first and settled samples had lightness 239 at (500, 42), and a 495 px body in a 486 px viewport required 9 px of horizontal scroll.

Repeat `python -m unittest -v tests.test_demo_optin tests.test_workbench tests.test_libraryui tests.test_midiprofiles` in the isolated guest. At 540 × 520 check first and settled frames with normal styling, light fill and light fill without a stylesheet. Check text lightness above 180, background below 64, reachable final control and zero horizontal scroll. Repeat with Windows fonts and offscreen fallback metrics. Empty font directories cannot establish text legibility.

The [controlled comparison](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7854405168) reproduced the failing background and overflow without styling. Native step buttons requested 80 px each. Preferences now sizes them to 48 px and supplies its own background and foreground palette. The corrected build passed 52 focused checks and 100 repetitions across both font configurations. All 120 background samples measured 20. This establishes a fallback for the observed rendering state. The events that originally led to the missing styling and delayed A8H journal remain uncertain.

The [next Windows ARM64 jobs](https://github.com/fantuz/adamaudio-controller/issues/74#issuecomment-7854538124) passed the original checks but reported text lightness 0 on a control with its own palette. Forcing black checkbox text reproduced that separate failure on Windows x64 in 0.196 seconds. On show, Preferences now checks the label and checkbox palettes after Qt applies styles, including inactive and disabled states. The test supplies black native text in the unstyled case and keeps both foreground and background thresholds.

## Coverage

The right A7V confirmed discovery, identity, the Identify flash, physical selector and EQ reporting, and remote switching between UNR and Ext. All eight panel settings passed individual write and restore checks. Separate read-only sessions reproduced the original backup byte for byte. The UNR knob sweep produced no change in raw gain. The left A7V confirmed [application build, speaker matching and event registration](A7V-HARDWARE.md#application-firmware-and-speaker-positions).

The regular test suite uses synthetic monitors, local UDP fixtures and offline Qt dialogs. Separate GUI tests verified three-setting LED restores from a JSON file in UNR and automatic history in Ext. Stereo writes and MIDI mappings have been exercised in simulation. An acoustic test is still needed to measure the EQ response, delay or SPL. See [version and update checks](A7V-HARDWARE.md#version-and-update-checks) for the limits of firmware reporting.
