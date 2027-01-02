# ADAM Controller roadmap

## v4.2.6 · Exact Windows cleanup and bounded native cold start

[Milestone 36](https://github.com/fantuz/adamaudio-controller/milestone/36) ·
[Cleanup #246](https://github.com/fantuz/adamaudio-controller/issues/246) ·
[Native cold start #249](https://github.com/fantuz/adamaudio-controller/issues/249) ·
[Windows ARM64 acceptance #250](https://github.com/fantuz/adamaudio-controller/issues/250) ·
[Release tracker #247](https://github.com/fantuz/adamaudio-controller/issues/247) ·
[Retained v4.2.5 tracker #242](https://github.com/fantuz/adamaudio-controller/issues/242) ·
[Procedure](TESTING.md#v426-windows-upgrade-cleanup-and-native-cold-start) ·
[Qualification results](VALIDATION-v4.2.6.csv)

The immutable v4.2.5 tag points to exact release commit
`7ebdac4dd2fa2a5dea9b6104b3f92583859e526a`. Exact-main run 53080100962
attempt 2 passed all six hosted platforms, both Windows installers and private
standard-draft staging. Protected run 53085430266 passed on Intel and Apple
silicon with
`phase=complete predicate=passed count=33 cleanup=completed`. Independent
verification matched the complete private 34-asset draft, 16 manifest records,
33 checksum lines and both Accepted, stapled native records. The tag and private
draft remain unchanged and unpublished.

A fresh, network-disabled Windows Sandbox v4.2.5 install passed 28 of 28 local
checks. All six staged asset hashes agreed, all 375 portable files matched
byte-for-byte, uninstall completed in 528 ms and an unrelated setting remained.
A separate fresh Sandbox upgrade from the public v3.9.1 x64 installer passed 19
checks through registration, Demo preservation, startup, both CLI entry points,
self-test and `verify-install` (`checked=374`), then correctly failed release
qualification: exact payload comparison found 27 obsolete v3.9.1-only runtime
files still under `_internal/`. Cleanup after the failed test completed. These
are separate retained **PASS** and **FAIL** results; the clean result does not
override the upgrade failure.

v4.2.6 adds a reviewed predecessor manifest for each Windows architecture: 27
x64 paths and 26 ARM64 paths. The manifests cover only installer-owned
v3.9.1-only runtime files: NumPy 2.5.5 metadata and licences, the old
architecture-specific OpenBLAS payload and, on x64 only,
`api-ms-win-crt-private-l1-1-0.dll`. Cleanup runs only when Windows registration
reports exactly v3.9.1 and the canonical install root, architecture,
uninstaller identity, predecessor manifest and every target hash all agree.
All validation completes before the first deletion. A missing, changed,
damaged or reparse-linked target fails without deleting anything. No wildcard,
recursive directory or best-effort cleanup is permitted.

User-created `adam_controller.yaml` and `recorder.html` exports are outside
both installer inventories and must remain byte-for-byte unchanged. Demo mode
and unrelated preferences must also survive. A clean install and an upgrade
from v4.2.5 do not enter the public-v3.9.1 cleanup path.

Exact-head run 53184419755 attempt 4 then exposed a separate production-relevant
native Preview defect after every earlier Intel gate passed: the packaged
helper's first valid response exceeded the former universal five-second
deadline. Issue #249 gives only a not-yet-established helper session a bounded
15 seconds. After the first matched, validated response, normal requests retain
five seconds. Explicit shorter deadlines remain authoritative; timeout,
cancellation, stop and retry reset the session without replay. The original
failure and corrected exact-head retest remain separate evidence.

Issue #250 adds a native `windows-11-arm` acceptance gate. It downloads the
same-run installer artifact produced by the existing x64 build job, executes
the ARM64 Setup without rebuilding it, and pins the public v3.9.1 ARM64 Setup
to SHA-256
`b43803f13a49f8d3a7460a5ce6828edcf2b0c25cdf36110cacb7bd0cec57e713`.
Publication depends on both native Windows acceptance jobs. The ARM job uploads
no duplicate installer assets.

Exact software parent `e0a821a1ce47ca24029c6ee6273963fa67860fbf` passed exact-head
run 53200132102 attempt 2 on all six hosted platforms. Both Windows installers
were built once; hosted x64 and native ARM64 consumed the same artifact and
passed public-v3.9.1 upgrade, preservation, repair and uninstall. The first
Intel attempt remains a separate runner-image TLS **BLOCKED** result; its
failed-job-only retry passed without a product change.

Fresh hash-bound Windows Sandbox cases passed clean installation, public
v3.9.1 and private v4.2.5 upgrades, exact payload and export preservation,
repair, uninstall and damaged/junction fail-before-delete refusals. The
qualifying source gates separately passed Ruff and ran a 1,800-test inventory:
1,759 executed with no failure, error or unexpected success and 41 independently
reviewed tool-dependent skips; hosted Windows ran all 1,800 with no skip. Demo
and CLI smoke, Home Assistant templates, 32-peer Studio stress, 250,000 linked
Demo steps, 500 popup selections at five scales, four scale/focus runs and an
uninterrupted 7,200-second interface endurance run also passed. Original
unbound attempts, initialization failures, a null
exit-code harness failure and the first skip-inventory mismatch remain separate
retained evidence rather than being relabelled as passes.

The source and packaged negative cases, both architecture manifests,
fail-before-delete behavior, deterministic native deadlines and both packaged
Mac integrations have now passed. Reviewed final head `e8d98a0` passed
exact-head run 53256416190 attempt 2. PR #248 landed as exact release commit
`0756008`; exact-main run 53262461434 attempt 2 repeated the six-platform
matrix, installers, native ARM64 acceptance and standard-draft staging. The
30-asset standard draft, immutable tag, protected run 53268139207 and complete
34-asset draft passed independent server-bound verification; both native
records are Accepted and stapled. The protected receipt-report steps passed,
while their exact Summary text remains **INCONCLUSIVE**: supported GitHub
metadata fields are null, and human inspection of the authenticated run Summary
showed no job-summary cards. Issue #247 must record how that unavailable
evidence channel is handled and still requires physical Intel macOS 15
Gatekeeper, visible Swift Preview, accessibility, recovery, appearance/idle and
stapling acceptance before publication. Public download verification is
necessarily **NOT RUN**. Visible PySide, deployed external automation, hardware,
LAN, phone, microphone, playback and acoustics also remain **NOT RUN**.

## v4.2.5 · Reviewed native-input receipt and archive verification

[Milestone 35](https://github.com/fantuz/adamaudio-controller/milestone/35) ·
[Repair #241](https://github.com/fantuz/adamaudio-controller/issues/241) ·
[Release tracker #242](https://github.com/fantuz/adamaudio-controller/issues/242) ·
[Retained v4.2.4 tracker #239](https://github.com/fantuz/adamaudio-controller/issues/239) ·
[Procedure](TESTING.md#v425-reviewed-native-input) ·
[Candidate results](VALIDATION-v4.2.5.csv)

The immutable v4.2.4 tag points to exact release commit
`6119e7c7a7443200db331eb007167f549f452ef8`. Exact-main run 53012918714
passed all six hosted platforms, both Windows installers and private
standard-draft staging. Independent verification matched the private 30-asset
draft, aliases, 14 manifest records, 29 checksum lines, source revision and
reviewed public signing-leaf pin.

Protected run 53021064766 passed exact-tag and private-draft preflight. Intel
and Apple silicon then reported the same designed secret-free result:

```text
phase=input_receipt predicate=failed count=28 cleanup=completed
```

Neither job uploaded a signed preview and final assembly was skipped. No
protected log, artifact, credential or private-key material was opened or
downloaded. The tag, failed run and private unpublished draft remain unchanged;
v4.2.4 will not be retried, rewritten, retagged or published.

Both ordinary reviewed inputs reproduced two deterministic defects before
product signing. Their legitimate explicit
`ADAM Controller Swift Preview.app/` directory from `ditto --keepParent` was
missing from the extractor allowlist. The producer also captured executable
and helper hashes before ad-hoc signing, then archived the changed post-sign
bytes with those stale hashes. This is not an Apple credential failure.

v4.2.5 permits only the exact app-root directory member, retains every existing
traversal, type, link, duplicate, size and layout rejection, and records inner
hashes after ad-hoc signing. The ordinary no-secret Mac build reopens and
validates the real archive and receipt with the shared protected-input
validator before upload. The protected verifier remains fail-closed and the
current dedicated certificate and notarization key remain unchanged.

The later exact v4.2.5 release revision completed exact-main six-platform CI,
both Windows installers, private standard-draft verification, protected
dual-architecture signing at count 33 and complete private 34-asset draft
verification. Its fresh Windows Sandbox install passed, while the separate
public-v3.9.1 upgrade failed exact payload comparison because obsolete
installer-owned runtime files remained. Physical Intel macOS 15 acceptance was
not completed. The immutable tag and private drafts remain unpublished; they
will not be rewritten or relabelled. v4.2.6 carries the Windows repair and new
release gates. Monitor, LAN, phone, microphone, playback and acoustic checks
remain **NOT RUN**.

## v4.2.4 · Fresh-inode signing probe and native keychain smoke

[Milestone 34](https://github.com/fantuz/adamaudio-controller/milestone/34) ·
[Release/repair tracker #239](https://github.com/fantuz/adamaudio-controller/issues/239) ·
[Retained v4.2.3 tracker #237](https://github.com/fantuz/adamaudio-controller/issues/237) ·
[Procedure](TESTING.md#v424-fresh-inode-signing-probe) ·
[Candidate results](VALIDATION-v4.2.4.csv)

The immutable v4.2.3 release commit
`63cfa40ecd482556d6d29632c738d00aba696878`, lightweight tag and unpublished
private draft remain unchanged. Exact-main run 52966847623 attempt 2 passed all
six hosted platforms, both Windows installers and private standard-draft
staging. Independent download verification matched all 30 assets, 14 manifest
records and 29 checksum lines, including aliases, source revision and the
reviewed public signing-leaf pin.

Protected run 52975585302 passed exact-tag and private-draft preflight. The
Intel job safely reported
`phase=identity_probe_sign predicate=failed count=18 cleanup=completed`; the
Apple-silicon job acquired no runner and executed zero steps, so it is **NOT
RUN**. No signed preview was uploaded and final assembly was skipped. The
bounded phase began before search-list snapshot, activation, probe creation and
`codesign`, so that result does not prove that `codesign` ran.

v4.2.4 separates those boundaries, verifies the activated and restored search
lists by exact readback, validates the public leaf in its own phase and
materializes the disposable signing target as a new data-only
file instead of copying metadata from a SIP-owned system executable. It first
proves that target can be ad-hoc signed and strictly verified, then performs
the private-key access probe without a timestamp request. Product signatures
retain hardened runtime and timestamping. Ordinary Intel and Apple-silicon CI
also exercise the native temporary-keychain lifecycle with an ephemeral
self-signed identity and no project secrets or Apple service request.

The source-controlled public leaf pin, Team ID, Apple anchor and certificate
OIDs remain unchanged. Credentials are not rotated, the default keychain is not
changed and key access is not broadened. Protected success is exactly
`phase=complete predicate=passed count=33 cleanup=completed`. Exact-head
six-platform CI, both installers, a new verified private draft, immutable tag, protected dual-arch
completion, complete draft assembly, Windows Sandbox and physical Intel macOS
15 visible acceptance remain publication gates. Monitor, LAN, phone,
microphone, playback and acoustic checks remain **NOT RUN**.

## v4.2.3 · Temporary keychain activation and exact restoration

[Milestone 33](https://github.com/fantuz/adamaudio-controller/milestone/33) ·
[Release/repair tracker #237](https://github.com/fantuz/adamaudio-controller/issues/237) ·
[Retained v4.2.2 tracker #235](https://github.com/fantuz/adamaudio-controller/issues/235) ·
[Procedure](TESTING.md#v423-temporary-keychain-activation) ·
[Candidate results](VALIDATION-v4.2.3.csv)

The immutable v4.2.2 release commit, tag and unpublished 30-asset draft remain
unchanged. Exact-main run 52938952242 attempt 2 passed all six platforms,
Windows installers and private standard-draft staging after attempt 1 retained
an Intel runner-library failure and an Apple-silicon zero-step allocation
cancellation. Independent download verification matched all 30 files, 14
manifest records, 29 checksum lines, aliases, commit and public leaf pin.

Protected run 52947921860 passed preflight. Intel and Apple-silicon both
imported and selected exactly one code-signing identity, then safely reported
`phase=identity_probe predicate=failed count=18 cleanup=completed`. Neither
uploaded a signed preview and final assembly was skipped. No protected log,
credential or artifact was opened. The matching results establish a
deterministic flow failure, not an architecture-specific outcome.

v4.2.3 activates the isolated temporary keychain in an argument-safe snapshot
of the user search list before the identity probe. It keeps that list active
through signing, notarization, stapling and reopen verification, then restores
the exact original list before deletion. A restore failure fails closed and
locks and retains the temporary keychain for local cleanup evidence. The
single probe boundary becomes bounded sign, policy, certificate-extraction and
leaf-pin subphases so another protected failure identifies its safe boundary.
The public leaf pin, Team ID, Apple anchor and certificate OIDs are not
weakened. Credentials remain unchanged.

The executable lifecycle harness proved snapshot, temp-first activation,
operation ordering, exact restoration, empty-list handling, activation and
restore failures, delete/lock fallback and canary non-disclosure. The exact
release revision passed all six hosted platforms, both installers, private
30-asset draft staging and independent verification. Protected preflight then
passed, but Intel reported
`phase=identity_probe_sign predicate=failed count=18 cleanup=completed` and
Apple silicon executed zero steps. No signed preview was uploaded and final
assembly was skipped. v4.2.4 carries the narrower phase and fresh-inode repair.
Physical monitor, LAN, phone, microphone, playback and acoustic checks remain
**NOT RUN**.

## v4.2.2 · Explicit PKCS#12 identity import

[Milestone 32](https://github.com/fantuz/adamaudio-controller/milestone/32) ·
[Release/repair tracker #235](https://github.com/fantuz/adamaudio-controller/issues/235) ·
[Retained v4.2.1 tracker #231](https://github.com/fantuz/adamaudio-controller/issues/231) ·
[Procedure](TESTING.md#v422-explicit-pkcs12-identity-import) ·
[Candidate results](VALIDATION-v4.2.2.csv)

The immutable v4.2.1 release commit and tag passed the complete ordinary build,
packaging and private standard-draft gates. Its protected run stopped at
`identity_import` on Intel while Apple-silicon made no attempt. v4.2.2 then
passed exact-main six-platform CI, both Windows installers, private standard
draft staging and independent 30-asset verification. Its first main attempt
retains an Intel runner-library failure and Apple-silicon zero-step allocation
cancellation beside the successful same-head retry.

v4.2.2 changes only the identity-import command: the owner-only decoded
identity is passed to macOS `security import` with the explicit `pkcs12` format.
The exact password, temporary keychain and codesign trust target remain the
same. Issuer import, secret count and scope, keychain cleanup, identity
inventory and selection, public leaf pin, Team/OID policy, hardened-runtime
signing, notarization, stapling and reopen checks are unchanged. The retained
v4.2.1 phase narrows the failure boundary but does not by itself prove that the
format hint is the root cause or that the protected path is repaired.

Protected v4.2.2 preflight passed. Both architectures advanced beyond import,
ACL setup, inventory and identity selection, then failed at `identity_probe`
with ordinal 18 and cleanup completed. No signed preview was uploaded and
assembly was skipped. The tag and 30-asset draft remain immutable, private and
unpublished. The format selection repaired the prior import boundary but did
not qualify the release. v4.2.3 tracks the search-list lifecycle repair.
Physical monitor, LAN, phone, microphone, playback and acoustic checks remain
**NOT RUN**.

## v4.2.1 · Protected-signing diagnostics and release repair

[Milestone 31](https://github.com/fantuz/adamaudio-controller/milestone/31) ·
[Release/repair tracker #231](https://github.com/fantuz/adamaudio-controller/issues/231) ·
[Retained v4.2.0 tracker #228](https://github.com/fantuz/adamaudio-controller/issues/228) ·
[Procedure](TESTING.md#v421-protected-signing-diagnostics) ·
[Candidate results](VALIDATION-v4.2.1.csv)

The immutable v4.2.0 tag passed private-draft preflight, then Intel and
Apple-silicon failed inside the same combined protected step before either
could upload a signed preview. Final assembly was skipped. The single step
status did not establish whether the failure occurred during credentials,
keychain work, identity policy, a build, Apple submission, stapling, reopening
or cleanup. The private draft remains unpublished; no protected log or secret
was opened and the tag is not retried or rewritten.

v4.2.1 adds a local runner-temp phase receipt with an exact closed schema,
atomic owner-only writes and no artifact upload. The protected process remains
one process with exactly six secrets. It records the current attempted phase
and a closed ordinal—not a success count—while primary and cleanup outcomes
remain independent. A no-secret `always()` step emits only fixed phase,
predicate, count and cleanup tokens; malformed state emits the same four-field
grammar with invalid sentinels.

Raw P8, notary-profile, Apple tool and private-path output is captured behind
generic failures. A bounded decoder accepts either the original PKCS#8 PEM or
one Base64 layer while rejecting malformed, doubled or trailing input. P12,
key/issuer identifiers, credential removal, keychain deletion/lock and
private-workspace cleanup fail closed. The raw submission UUID remains
process-local; only its SHA-256 digest enters transient Actions evidence and is
omitted from public release assets.

The protected job no longer resolves dependencies or rebuilds the preview. It
consumes attempt-qualified ZIP/receipt artifacts from the exact successful
`main` build, independently handles failed-job reruns, rechecks the remote
branch and tag immediately before secrets, keeps private-draft inspection in
the preflight/assembly permission boundary and compares extracted helper/executable
digests before signing. Official producer and protected actions are commit
pinned. The strict Developer ID Team/leaf/OID pin, hardened runtime,
notarization, stapling, reopen and final-inventory gates remain. A hashed
multi-platform dependency lock or attestation is tracked as later
supply-chain hardening, not claimed by this repair.

The complete six-platform matrix, installers, new private draft, protected
dual-architecture run, Windows Sandbox acceptance and Intel macOS 15 hands-on
acceptance remain required before publication. Physical monitor, LAN, phone,
microphone, playback and acoustic checks remain **NOT RUN**.

## v4.2.0 · External DSP interchange and native macOS preview

[Release tracker #228](https://github.com/fantuz/adamaudio-controller/issues/228) ·
[External-DSP tracker #215](https://github.com/fantuz/adamaudio-controller/issues/215) ·
[Design and usage](EXTERNAL-DSP.md) ·
[Native design](NATIVE-MACOS.md) ·
[Candidate results](VALIDATION-v4.2.0.csv)

### External DSP semantic interchange

The first v4.2 workstream adds an offline, checksummed interchange contract for
an A7V pair, a legacy analogue Sub8 and a 2×4 external DSP. It defines fixed
transparent-front-end and active-2×4 rehearsals, explicit processing ownership,
identity DSP input stages, linked output pairs and the Sub8's unavoidable
manual analogue stages. The desktop and CLI preview the same document.

This does not add DSP204 to the ADAM/AES70 registry or claim a common device
protocol. Schema 1 cannot apply settings. The active template deliberately
reports the non-bypassable legacy Sub8 low-pass as a conflict. Vendor profile
files, live DSP control, ADAM LAN, microphone and playback remain outside this
work and **NOT RUN**. A separately reviewed, read-only adapter was merged in
[t.racks Studio PR #6](https://github.com/fantuz/t.racks-studio/pull/6). The
repositories share a byte-stable transparent fixture; the adapter preview
reproduces its digests and is statically isolated from transport APIs without
enabling apply.

### Native macOS SwiftUI bridge and qualification

[Milestone 30](https://github.com/fantuz/adamaudio-controller/milestone/30) ·
[Tracker #210](https://github.com/fantuz/adamaudio-controller/issues/210) ·
[Native design](NATIVE-MACOS.md) · [Procedure](TESTING.md#v420-native-macos-preview) ·
[Candidate results](VALIDATION-v4.2.0.csv) ·
[Identity derivation #224](https://github.com/fantuz/adamaudio-controller/issues/224)

The first workstream is a separate macOS 15 SwiftUI preview over a versioned,
bounded Python helper. It begins offline, enables Demo only by choice and opens
no LAN, microphone or playback resource. The current PySide app remains the
supported fallback. Intel and Apple-silicon hosted builds cover source and
package behavior; visible and Gatekeeper acceptance is limited to the available
Intel MacBook Pro on macOS 15.

Developer ID signing, hardened runtime, `notarytool` acceptance, stapling and
the Intel macOS 15 hands-on pass are release gates, not inferred from an unsigned
build. The immutable v4.2.0 tag did not pass the protected signing gate and
remains private. v4.2.1 carries the diagnostic repair toward a separate
SwiftUI **Preview** asset alongside the existing Mac download. Replacement of
the PySide fallback remains a later cutover. Live monitor control, calibration,
phone, microphone and playback stay outside this preview and **NOT RUN**.

The retained v4.1.0 protected run stopped in preflight because its read-only
token could not inspect the private draft. v4.1.1 repaired that boundary and
passed the complete hosted build, installers and private-draft staging. Its
protected run then stopped symmetrically on both Mac architectures at the
silent exact-text fingerprint/Team-ID format guard, before importing or parsing
credentials and before any build, signing or Apple request. v4.1.2 accepted
conventional ASCII separators and whitespace, passed its full hosted build,
installers, private draft and tag preflight, then both protected architectures
rejected an additional fingerprint copy artifact before key import. v4.1.3
passed the complete hosted matrix, installers, private draft and protected
preflight; its Intel signing job retained the same configuration failure after
Unicode copy-format normalization, before keychain creation or Apple access.
Its Apple-silicon job was later cancelled without running any steps and remains
**NOT RUN**, not a pass.

The untagged v4.1.4 candidate was superseded before protected signing because
its source already contained the completed v4.2 external-DSP milestone. It is
retained as private pre-release evidence and is not published under a lower
version. The integrated v4.2.0 candidate removes the external fingerprint
contract. After protected P12 import,
the tag job requires exactly one valid private-key-backed code-signing identity
in an otherwise isolated keychain, derives its fingerprint and proves it with a
disposable Mach-O signature. The strict policy requires Apple's generic anchor,
the exact Team OU, Developer ID intermediate and application leaf OIDs, plus a
source-pinned SHA-256 of the public leaf. The user keychain search list is
snapshotted without shell evaluation, narrowed only around PyInstaller signing
and restored before normal keychain deletion. A cleanup failure attempts to
lock and retains the keychain plus snapshot for ephemeral-runner teardown. Every nested and
reopened Mach-O is checked against the exact derived policy. Earlier tags,
drafts and failed or pending runs remain immutable qualification evidence.

## v4.0.0 · Studio workflow and evidence handoff

[Milestone 29](https://github.com/fantuz/adamaudio-controller/milestone/29) · [Release tracker #208](https://github.com/fantuz/adamaudio-controller/issues/208) · [Procedure](TESTING.md#v400-verification) · [Candidate results](VALIDATION-v4.0.0.csv)

One Studio **Review** page now coordinates the existing target, topology, backup, calibration, project, route and verification tools. Progress stays separate from Studio and portable projects. Target digests stop stale handoffs; a stopped independent copy must verify before export. Explorer attachments can be summarized into a persistent redacted ledger without serials, addresses, names, paths, notes or tokens.

The A01–A22 field plan and H01–H26 bench notebook gain a visible crosswalk, but never share results. Hardware, acoustics, microphone, playback, phone and deployed integrations remain **NOT RUN**. The [single v4 pull request](https://github.com/fantuz/adamaudio-controller/pull/209) also removes duplicate feature-branch CI runs while retaining the six native platforms, Windows installers and the main-only release gate.

## v3.9.1 · Survey feedback and Tools search

[Milestone 28](https://github.com/fantuz/adamaudio-controller/milestone/28) · [Release checks #205](https://github.com/fantuz/adamaudio-controller/issues/205) · [Procedure](TESTING.md#v391-verification) · [Results](VALIDATION-v3.9.1.csv)

| Issue | Change |
| --- | --- |
| [#202](https://github.com/fantuz/adamaudio-controller/issues/202) | Show the saved take count and actual recovery draft status after Undo. Avoid negative zero in Latest take. |
| [#203](https://github.com/fantuz/adamaudio-controller/issues/203) | Move from a Tools search to the first available action with Enter. Require a separate press to choose. |
| [#204](https://github.com/fantuz/adamaudio-controller/issues/204) | Explain the result of a manual retry, a clock jump and a single slow reply in Virtual phone. |

The [Windows x64 A7V Demo check](TESTING.md#v391-windows-demo-validation)
passed on 25 December 2026 after the v3.9.0 upgrade.
The Workbench review retains the current timeout and recovery checks.
The [physical A7V checklist](VALIDATION-v3.9.1-A7V.csv) remains **NOT RUN**.

## v3.9.0 · Guided calibration and Studio rehearsal

[Milestone 27](https://github.com/fantuz/adamaudio-controller/milestone/27) · [Release verification #200](https://github.com/fantuz/adamaudio-controller/issues/200) · [Test procedure](TESTING.md#v390-verification) · [Results](VALIDATION-v3.9.0.csv)

The v3.5 to v3.9 work is delivered as one upgrade from v3.4.0. These
are development stages within a single release.

| Stage | Work and acceptance |
| --- | --- |
| 3.5 · Calibration confidence | [Guided EQ, mic identity and follow-up #194](https://github.com/fantuz/adamaudio-controller/issues/194) compare independent evidence per position. [Survey recovery #195](https://github.com/fantuz/adamaudio-controller/issues/195) checkpoints completed takes. [Network history #196](https://github.com/fantuz/adamaudio-controller/issues/196) charts up to 24 periods with gaps for incompatible readings. |
| 3.6 · Room acoustics | [Room review #197](https://github.com/fantuz/adamaudio-controller/issues/197) screens broadband decay and ranks nearby main speaker layouts across three seats. |
| 3.7 · Phone companion | [Browser guidance and timing #195](https://github.com/fantuz/adamaudio-controller/issues/195) add local level comparisons, clock agreement and explicit retry. |
| 3.8 · Studio automation | [Room routes #198](https://github.com/fantuz/adamaudio-controller/issues/198) rehearse simultaneous requests from three integrations across selected rooms, pairs and groups. |
| 3.9 · Accessibility and performance | [Desktop verification #199](https://github.com/fantuz/adamaudio-controller/issues/199) covers keyboard navigation, smaller Studio windows, repeated selections, timing traces and endurance. |

These stages do not extend physical model qualification. The last human
Windows Demo sign-off before this release was for v3.4.0.

## v3.4.0 · Offline calibration and connection recovery

[Milestone 26](https://github.com/fantuz/adamaudio-controller/milestone/26) · [Release checks #191](https://github.com/fantuz/adamaudio-controller/issues/191) · [Verification](TESTING.md#v340-verification)

**[Validated in A7V Demo on Windows x64](TESTING.md#v340-demo-sign-off)** on 25 December 2026 after upgrading from v3.3.1. The [results sheet](VALIDATION-v3.4.0.csv) records the six improvements and the user's confirmation separately.

| Issue | What changed |
| --- | --- |
| [#185](https://github.com/fantuz/adamaudio-controller/issues/185) | Share [dropdown behavior](DESKTOP.md) across the desktop and check row visibility at five display scales. |
| [#186](https://github.com/fantuz/adamaudio-controller/issues/186) | Explain an [EQ recommendation](EQ.md#understand-the-eq-recommendation) using every position, independent evidence and predicted losses. |
| [#187](https://github.com/fantuz/adamaudio-controller/issues/187) | Inspect the [24-band listening area](SURVEY-MAP.md#explore-the-frequency-heatmap), switch references and compare matched channels. |
| [#188](https://github.com/fantuz/adamaudio-controller/issues/188) | Interpret discovery, response time and reconnect evidence in [saved diagnostics](DIAGNOSTIC-COMPARISON.md#next-steps). |
| [#189](https://github.com/fantuz/adamaudio-controller/issues/189) | Rehearse [phone sleep, delayed delivery and recovery](VIRTUAL-PHONE.md). Retire old upload tickets when refreshing a selection. |
| [#190](https://github.com/fantuz/adamaudio-controller/issues/190) | Monitor [Demo navigation, memory and exit status](DESKTOP.md) through shutdown. |

The [22 silent A7V checks](VALIDATION-v3.4.0-A7V.csv) remain **NOT RUN**. Simulated reports cannot resolve the open hardware cases.

## v3.3.1 · Multi-position EQ menus

[Milestone 25](https://github.com/fantuz/adamaudio-controller/milestone/25) · [Release checks #182](https://github.com/fantuz/adamaudio-controller/issues/182) · [Verification](TESTING.md#v331-verification)

**[Validated in A7V Demo on Windows x64](TESTING.md#v331-demo-sign-off)** on 21 December 2026. The user confirmed that the last **Source** and **Profile** choices in [Multi-position EQ](EQ.md#multi-position-eq) are fully visible after the [#181 fix](https://github.com/fantuz/adamaudio-controller/issues/181). Automated checks covered mouse and keyboard selection, cancellation and scrolling at five display scales. Physical tests remain deferred.

## v3.3.0 · Offline calibration, recovery and diagnostics

[Milestone 24](https://github.com/fantuz/adamaudio-controller/milestone/24) · [Release checks #179](https://github.com/fantuz/adamaudio-controller/issues/179) · [Verification](TESTING.md#v330-verification)

| Area | Scope |
| --- | --- |
| [EQ validation](EQ.md#validate-eq-at-held-out-positions) | Fit without each position in turn and compare predicted error there for both strategies. |
| [Take history](SURVEY.md#keep-and-replace-attempts) | Review replacements, retain warnings and resume a selected task without recording. |
| [Diagnostic comparisons](DIAGNOSTIC-COMPARISON.md) | Compare local report groups and export only anonymous observations. |
| [Studio recovery](STUDIO.md#studio-backups) | Keep verified versions, inspect room and group differences and recover a separate copy. |
| [Automation rehearsal](AUTOMATION.md#automation-rehearsal) | Replay competing MIDI, OSC and Home Assistant events on a temporary Demo pair. |
| [Desktop](DESKTOP.md) | Improve keyboard movement, dropdowns, accessible names and feedback during background work. |

The [22 physical A7V checks](VALIDATION-v3.3.0-A7V.csv) remain **NOT RUN**. The [Windows timing investigation](https://github.com/fantuz/adamaudio-controller/issues/74) captured a slow history write on Windows x64. The Demo rehearsal now saves both baseline rows in one transaction before any change.

## v3.2.0 · Offline diagnostics and listening area analysis

[Milestone 23](https://github.com/fantuz/adamaudio-controller/milestone/23) · [Release checks #170](https://github.com/fantuz/adamaudio-controller/issues/170) · [Verification](TESTING.md#v320-verification)

**[Windows x64 A7V Demo validated](TESTING.md#v320-demo-sign-off)** on 21 December 2026. All six areas below were exercised with simulated data or local connections.

| Area | What you can do |
| --- | --- |
| [Discovery lab](DISCOVERY-LAB.md) | Rehearse 11 discovery and recovery scenarios on three adapter choices with adjustable delay, jitter and loss. |
| [Services & Security](SERVICE-CHECKS.md) | Check port conflicts, authenticated loopback access, certificate changes and Home Assistant files. Save a redacted report. |
| [Virtual phone](VIRTUAL-PHONE.md) | Rehearse invitation, display receipt and upload recovery without a phone, microphone or network connection. |
| [Retakes](SURVEY.md) | Inspect why a take needs attention and select the corresponding task without starting it. |
| [Listening area](SURVEY-MAP.md) | Compare matched five-position ranges at 24 frequencies separately by side and export printable HTML or CSV. |
| [Desktop reliability](TESTING.md#v320-verification) | Use paging and boundary keys in Tools. Rehearse a long session and verify cleanup after a late Workbench result. |

The [22 A7V checks](VALIDATION-v3.2.0-A7V.csv) require new device evidence. Simulations cannot confirm a physical phone display, a specific firewall policy, microphone accuracy or sound quality.

## v3.1.0 · Silent qualification and automatic HTTPS

[Milestone 22](https://github.com/fantuz/adamaudio-controller/milestone/22) · [Release checks #161](https://github.com/fantuz/adamaudio-controller/issues/161) · [Verification](TESTING.md#v310-verification)

**[Validated in A7V Demo on Windows x64](TESTING.md#v310-demo-sign-off)** on 20 December 2026. The user confirmed normal operation with no visible flicker or Python crashes.

| Area | New behavior |
| --- | --- |
| [Discovery](LAN-DIAGNOSTICS.md) | Select an adapter. Separate advertisements, address resolution and verified identity. |
| [Connection recovery](LAN-DIAGNOSTICS.md#recover-a-verified-connection) | Retry a verified read-only session with bounded waits and explicit cancellation. |
| [Qualification](QUALIFICATION.md) | Find unfinished cases. Time visual observations and compare restored readings separately on each side. |
| [Network health](NETWORK-HEALTH.md) | Inspect per-field changes, availability and timing without writing settings. |
| [Phone pairing](CONNECTION-CHECKS.md) | Distinguish sending the selection from receiving a display acknowledgment. |
| [Calibration](SURVEY.md) | Compare monitor settings between stages and rehearse measurement faults in memory. |

[Automatic HTTPS](HTTPS.md) applies to all web listeners. All [22 physical checks](VALIDATION-v3.1.0-A7V.csv) were deferred before device contact. No change to hardware permissions.

## v3.0.1 · Dialog readability

[Milestone 21](https://github.com/fantuz/adamaudio-controller/milestone/21) · [Display defects #150](https://github.com/fantuz/adamaudio-controller/issues/150) · [Release checks #151](https://github.com/fantuz/adamaudio-controller/issues/151) · [Verification](TESTING.md#v301-dialogs)

**Validated in A7V Demo on Windows x64.** All six Hardware qualification menus show complete choices. Service and phone status text is readable on both desktop palettes, and the dark Operation history header extends through unused space. Monitor and audio permissions are unchanged.

## v3.0.0 · A7V qualification and recovery

[Milestone 20](https://github.com/fantuz/adamaudio-controller/milestone/20) · [Release #144](https://github.com/fantuz/adamaudio-controller/issues/144) · [Bench #143](https://github.com/fantuz/adamaudio-controller/issues/143) · [Verification](TESTING.md#v300-monitor-qualification)

| In Tools | Where to start |
| --- | --- |
| Diagnostics | [Hardware qualification](QUALIFICATION.md) records each side separately and preserves earlier attempts. |
| Studio | [Snapshot & recovery](PAIR-RECOVERY.md) saves private baselines, compares current values and reviews interrupted commands. |
| Diagnostics | [Network health](NETWORK-HEALTH.md) tracks request timing and distinguishes notifications from polling. Check the rear panel before accepting changed readings. |
| Automation | [Connection checks](CONNECTION-CHECKS.md) compares local service status and supports phone pairing with audio disabled. |

Hardware support follows the tested combination. Live stereo preset recall, live group writes and remote control of real devices stay disabled.

## v2.9.0 · Offline verification plans

The [published release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.9.0) passed [automated checks](TESTING.md#v290-verification-plans), including a Windows x64 upgrade and independent slot reviews using reports from v2.8.0.

[Milestone 19](https://github.com/fantuz/adamaudio-controller/milestone/19) · [Implementation #126](https://github.com/fantuz/adamaudio-controller/issues/126) · [Release checks #127](https://github.com/fantuz/adamaudio-controller/issues/127) · [Results](VALIDATION-v2.9.0.csv)

The [planner](VERIFICATION-PLAN.md) builds a checklist from one or two anonymous inventories. Review each position independently, rehearse with a generated Demo pair and save a text or JSON copy. The CLI produces the same initial plan. Reviewing every item leaves physical testing marked **NOT RUN**. The v3.0 milestone still requires independently authorized hardware qualification.

## v2.8.0 · Offline firmware comparison

The [published release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.8.0) passed [automated checks](TESTING.md#v280-firmware-comparison), including a Windows x64 upgrade and comparison of reports from v2.7.0.

[Milestone 18](https://github.com/fantuz/adamaudio-controller/milestone/18) · [Implementation #123](https://github.com/fantuz/adamaudio-controller/issues/123) · [Release checks #124](https://github.com/fantuz/adamaudio-controller/issues/124) · [Results](VALIDATION-v2.8.0.csv)

Compare [before and after reports](INVENTORY-PREVIEW.md#compare-firmware-reports) in a dedicated window or the CLI. Preserve the v2.7.0 format, show uncertainty for each component and keep archived data separate from current observations. Physical identity checks, monitor control and firmware installation remain outside this comparison.

## v2.7.0 · Firmware inventory and fault replay

The [published release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.7.0) passed [automated software verification](TESTING.md#v270-inventory-verification), including the Windows x64 upgrade from v2.6.2. Physical firmware checks and acoustic testing remain deferred.

[Milestone 15](https://github.com/fantuz/adamaudio-controller/milestone/15) · [Release checks](https://github.com/fantuz/adamaudio-controller/issues/119) · [Results](VALIDATION-v2.7.0.csv)

The [inventory](INVENTORY-PREVIEW.md) shows separate application and bootloader evidence, profile scope and the age of each observation. A late reply cannot update a new request. Demo replay and anonymous export use local data. Package comparisons apply only to supported A7V evidence. Firmware installation stays in ADAM Control. [Scope and regression history](https://github.com/fantuz/adamaudio-controller/issues/102).

The [brightness test](TESTING.md#demo-brightness-and-history-timing) records time spent in the worker, history and GUI. Its timeout recovery check preserves both channel histories. [Original Windows ARM64 timeout](https://github.com/fantuz/adamaudio-controller/issues/118).

## v2.6.2 · Readable file and input dialogs

The [published patch](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.6.2) passed [software verification](TESTING.md#v262-dialog-verification), including the Windows x64 upgrade from v2.6.1. Hardware and acoustic tests remain deferred.

[Milestone 17](https://github.com/fantuz/adamaudio-controller/milestone/17) · [Tracker #114](https://github.com/fantuz/adamaudio-controller/issues/114) · [Results](VALIDATION-v2.6.2.csv)

The [dialog fix](https://github.com/fantuz/adamaudio-controller/pull/113) covers Open, Save and folder selection across the desktop. [Repeat the contrast and keyboard checks](TESTING.md#file-and-input-dialog-contrast) with a light desktop. The inventory followed in v2.7.0.

## v2.6.1 · Listener startup and phone pairing

The [published patch](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.6.1) passed [automated software verification](TESTING.md#published-v261-software-checks). Device, phone and acoustic checks remain separate from the [v2.7.0 preparation](INVENTORY-PREVIEW.md).

[Milestone 16](https://github.com/fantuz/adamaudio-controller/milestone/16) · [Tracker #107](https://github.com/fantuz/adamaudio-controller/issues/107) · [Results](VALIDATION-v2.6.1.csv)

- [#105](https://github.com/fantuz/adamaudio-controller/issues/105) identifies which service and port failed to start and allows a retry. See the [connection guide](AUTOMATION.md#check-the-status-address).
- [#106](https://github.com/fantuz/adamaudio-controller/issues/106) separates page load, pairing, measurement retrieval and microphone permission. See [phone troubleshooting](MOBILE.md#if-pairing-fails). [Physical iPhone confirmation](https://github.com/fantuz/adamaudio-controller/issues/108) remains deferred.

## v2.6.0 · Browser remote

The [v2.6.0 release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.6.0) passed the [automated software checks](TESTING.md#published-v260-software-checks), including a Windows x64 upgrade from v2.5.0. That release included the first offline inventory examples.

[Milestone 14](https://github.com/fantuz/adamaudio-controller/milestone/14) · [Tracker #101](https://github.com/fantuz/adamaudio-controller/issues/101) · [Guide](REMOTE.md) · [Results](VALIDATION-v2.6.0.csv)

| Workflow | Acceptance |
| --- | --- |
| [Browser layout #95](https://github.com/fantuz/adamaudio-controller/issues/95) | Read trims, difference and limit on narrow and wide screens. Preserve focus across updates. |
| [Pairing #96](https://github.com/fantuz/adamaudio-controller/issues/96) | Require an invitation and desktop approval. Start on loopback and require HTTPS on a private LAN. |
| [Controls #97](https://github.com/fantuz/adamaudio-controller/issues/97) | Confirm each half-step, mute or Dim against the simulated channels. |
| [Interruptions #98](https://github.com/fantuz/adamaudio-controller/issues/98) | Reject out-of-date clicks, expire queued requests and prevent replay. |
| [Studio #99](https://github.com/fantuz/adamaudio-controller/issues/99) | Keep one pair, room or group selected. Stop on reassignment. |
| [Sessions #100](https://github.com/fantuz/adamaudio-controller/issues/100) | Approve or revoke up to four browsers. Export a redacted activity record. |

Physical browsers, Wi-Fi, live monitor control and acoustic measurements are outside the synthetic qualification.

## v2.5.0 · Local automation

[Milestone 13](https://github.com/fantuz/adamaudio-controller/milestone/13) · [Release tracker](https://github.com/fantuz/adamaudio-controller/issues/88) · [Verification](TESTING.md#local-automation-verification) · [Results](VALIDATION-v2.5.0.csv)

The [installed A7V Demo check](TESTING.md#installed-v250-demo-validation) passed on Windows x64 on 19 December 2026. The v2.5.0 record now has 49 passes and eight deferred checks.

| Workflow | Scope |
| --- | --- |
| [MIDI #84](https://github.com/fantuz/adamaudio-controller/issues/84) | Switch between four [mapping banks](MIDI.md) and preview a sequence offline |
| [Rules #85](https://github.com/fantuz/adamaudio-controller/issues/85) | Preview and arm [threshold actions](AUTOMATION.md) on a simulated pair |
| [OSC #86](https://github.com/fantuz/adamaudio-controller/issues/86) | Follow [status changes](OSC.md#watch-for-changes) with expiring local subscriptions |
| [Home Assistant #87](https://github.com/fantuz/adamaudio-controller/issues/87) | Export a [read-only dashboard](HOME_ASSISTANT.md), trim difference and status indicators |

HTTP and OSC stay on loopback. Live network commands remain disabled. Test physical MIDI and deployed Home Assistant separately.

## v2.4.0 · Project library

The [library](LIBRARY.md) brings six workflows together in [milestone 12](https://github.com/fantuz/adamaudio-controller/milestone/12). See [verification](TESTING.md#project-library-verification), the [results](VALIDATION-v2.4.0.csv) and the [release tracker](https://github.com/fantuz/adamaudio-controller/issues/83).

| Feature | Scope |
| --- | --- |
| [Library](https://github.com/fantuz/adamaudio-controller/issues/77) | Bring Studio, EQ, bass, surveys, presets and backups into a local project library |
| [Versions](https://github.com/fantuz/adamaudio-controller/issues/78) | Add named checkpoints and independent project versions |
| [Compare](https://github.com/fantuz/adamaudio-controller/issues/79) | Compare saved configurations and export the changes |
| [Calibration](https://github.com/fantuz/adamaudio-controller/issues/80) | Link calibration history to project revisions |
| [Recovery](https://github.com/fantuz/adamaudio-controller/issues/81) | Recover library versions without overwriting originals |
| [Archives](https://github.com/fantuz/adamaudio-controller/issues/82) | Export and verify portable .adamproject archives |

Physical and acoustic validation remain deferred. [Issue #74](https://github.com/fantuz/adamaudio-controller/issues/74) tracks the intermittent Windows observations independently.

## v2.3.0 · Bass management

The [v2.3.0 release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.3.0) includes the [bass planner](BASS.md). The [milestone](https://github.com/fantuz/adamaudio-controller/milestone/11) covers six offline features. All 34 [release checks](https://github.com/fantuz/adamaudio-controller/issues/73) passed. The [installed A7V Demo check](TESTING.md#installed-v230-demo-validation) on Windows x64 brings the [results](VALIDATION-v2.3.0.csv) to 35 passes and eight deferred checks. [Issue #74](https://github.com/fantuz/adamaudio-controller/issues/74) tracks two intermittent Windows test results that passed on retest.

| Feature | Scope |
| --- | --- |
| [Layouts](https://github.com/fantuz/adamaudio-controller/issues/67) | Stereo, one sub, two independent subs or one shared sub signal |
| [Crossover](https://github.com/fantuz/adamaudio-controller/issues/68) | Independent high-pass and low-pass filters, summation and relative levels |
| [Phase and timing](https://github.com/fantuz/adamaudio-controller/issues/69) | Cancellation, group delay and a separate preview of time-referenced REW responses |
| [Optimisation](https://github.com/fantuz/adamaudio-controller/issues/70) | Five listening points, three priorities and sensitivity to small changes |
| [Room map](https://github.com/fantuz/adamaudio-controller/issues/71) | Predicted bass at ear height and optional Guided readings, shown separately |
| [Comparisons](https://github.com/fantuz/adamaudio-controller/issues/72) | Named layouts, undo, recovery, offline reports and CLI |

Real subwoofer behaviour, measured improvement and live control remain outside this milestone.

## v2.2.1 · Room survey dropdowns

The [v2.2.1 release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.2.1) fixed [clipped choices](https://github.com/fantuz/adamaudio-controller/issues/65) in all four Capture selectors. The [patch milestone](https://github.com/fantuz/adamaudio-controller/milestone/10) includes the [four-scale menu tests and Windows upgrade](TESTING.md#survey-dropdown-verification). With the [installed A7V Demo validation](TESTING.md#installed-v221-demo-validation) on Windows x64, the [results](VALIDATION-v2.2.1.csv) now show 28 passes and eight deferred checks. Hardware and acoustic testing remain deferred. See the [release tracker](https://github.com/fantuz/adamaudio-controller/issues/66).

## v2.2.0 · Room surveys

The [v2.2.0 release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.2.0) adds a [room survey](SURVEY.md) alongside existing calibration tools. The [milestone](https://github.com/fantuz/adamaudio-controller/milestone/9) covered six features and the published upgrade. All 26 required software and packaging checks passed. See the [release tracker](https://github.com/fantuz/adamaudio-controller/issues/64) and [validation sheet](VALIDATION-v2.2.0.csv) for results and nine deferred checks.

| Feature | Scope |
| --- | --- |
| [Phone recorder](https://github.com/fantuz/adamaudio-controller/issues/58) | One QR invitation, capture-only HTTPS, TCP timing probes, protected retries and separate WAV transfer |
| [Guided](https://github.com/fantuz/adamaudio-controller/issues/59) | Five listening positions, two sides, independent repeats, acoustic alignment |
| [Roaming](https://github.com/fantuz/adamaudio-controller/issues/60) | Pink noise, white-noise timing markers, route average and spread |
| [Mic checks](https://github.com/fantuz/adamaudio-controller/issues/61) | Level step, clipping, drift, signal quality and processing flags |
| [Room map](https://github.com/fantuz/adamaudio-controller/issues/62) | Position offsets and matched Before/After comparisons with evidence limits |
| [Signals and reports](https://github.com/fantuz/adamaudio-controller/issues/63) | Explicit desktop playback, bounded WAV files, offline CLI, JSON, CSV and HTML |

[Optional Demo](https://github.com/fantuz/adamaudio-controller/issues/56) ships with this release. Windows Setup and [desktop settings](../README.md#optional-demo) share a preference. Fresh profiles start disconnected. Future field checks should compare real phones and Wi-Fi against a stationary reference before extending the measurement claims.

## v2.1.0 · Advanced stereo calibration

The [v2.1.0 release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.1.0) extends the one-pair Demo workflow to multiple listening positions. The [milestone](https://github.com/fantuz/adamaudio-controller/milestone/8), [release tracker](https://github.com/fantuz/adamaudio-controller/issues/55), [validation sheet](VALIDATION-v2.1.0.csv) and [coverage matrix](COVERAGE.md) distinguish source tests, packaged checks and deferred physical observations.

| Work | What to verify |
| --- | --- |
| [Multiple listening positions](https://github.com/fantuz/adamaudio-controller/issues/49) | Minimize the largest seat and band imbalance with one half-dB stepped cut on one side. Keep identical pairs independent. |
| [Three-band review](https://github.com/fantuz/adamaudio-controller/issues/50) | Compare bass, midrange and treble together. Withhold a common trim when bands or seats conflict. |
| [Confidence](https://github.com/fantuz/adamaudio-controller/issues/51) | Explain the effects of repeats, correction, noise, clipping, clock drift and missing data. |
| [Existing projects](https://github.com/fantuz/adamaudio-controller/issues/52) | Preserve previous scenes, cue times, settings and undo when attaching a review. Reopen stopped. |
| [Calibration history](https://github.com/fantuz/adamaudio-controller/issues/53) | Distinguish review, applied Demo correction and subsequent observations in the [project history](PROJECTS.md#calibrate-a-pair-in-an-existing-project). |
| [Interactive reports](https://github.com/fantuz/adamaudio-controller/issues/54) | Select seats and compare predictions with observed results. Export portable HTML, CSV and JSON. |

The [controller window work](https://github.com/fantuz/adamaudio-controller/issues/48) accompanies this milestone. It covers searchable Tools, separate channel controls, explicit selector confirmation, keyboard focus and Python test cleanup. Keep live group control and physical recall disabled. Subwoofer access stays read-only.

## Earlier milestones

[v2.0.0](https://github.com/fantuz/adamaudio-controller/milestone/7) connects [stereo measurement and planning](MATCH.md), guarded one-pair Demo control, automation, interruption recovery and export through Studio and the CLI. The [coverage matrix](COVERAGE.md) and [release tracker](https://github.com/fantuz/adamaudio-controller/issues/46) record the scope of the integrated tests and the upgrade from v1.9.0.

[v1.9.0](https://github.com/fantuz/adamaudio-controller/milestone/6) adds [keyboard navigation and guidance, plot and timeline optimizations, local installation recovery checks and an offline self-test](READINESS.md). The [release tracker](https://github.com/fantuz/adamaudio-controller/issues/40) separates native builds, Windows x64 repair, simulated controls and deferred hardware. Use the [coverage matrix](READINESS.md#evidence-for-v200) to plan the remaining observations.

[v1.8.0](https://github.com/fantuz/adamaudio-controller/milestone/5) adds [portable Studio projects](PROJECTS.md), guarded scene previews, one-shot Demo timelines and reversible A/B comparisons. [Verification](https://github.com/fantuz/adamaudio-controller/issues/35) covers disarmed reopen, target identity, exact differences, failure rollback and an isolated upgrade. Scheduling, scene transfer and comparison stay in Demo.

[v1.7.0](https://github.com/fantuz/adamaudio-controller/milestone/4) adds the [offline calibration workbench](CALIBRATION.md) and rehearses interrupted stereo recall. [Verification](https://github.com/fantuz/adamaudio-controller/issues/30) covers the simulated references and isolated recovery. Physical paired backup, readback and acoustic tests remain deferred. Live recall stays disabled.

[v1.6.0](https://github.com/fantuz/adamaudio-controller/milestone/3) introduces [Studio](STUDIO.md) for multiple simulated rooms, speaker groups, device status, a 32-device lab, capability profiles and scoped automation. [Release verification](https://github.com/fantuz/adamaudio-controller/issues/21) includes identical-model isolation, fault handling and unselected write counts.

The [v1.5.0 milestone](https://github.com/fantuz/adamaudio-controller/milestone/2) covers [local automation](AUTOMATION.md), [OSC](OSC.md), [Home Assistant](HOME_ASSISTANT.md), [MIDI mappings](MIDI.md) and [release checks](https://github.com/fantuz/adamaudio-controller/issues/13). Live HTTP and OSC access stays read-only. The [previous milestone](https://github.com/fantuz/adamaudio-controller/milestone/1) covered six [offline workflows](OFFLINE.md).

## Proposed next milestones

| Version | Focus |
| --- | --- |
| 4.0.0 | [Consolidate Studio workflow review](https://github.com/fantuz/adamaudio-controller/issues/208) in one stopped workspace. Add redacted evidence, stale-safe handoffs, field/bench cross-reference and one-PR CI. Preserve every legacy route and keep physical results independent. |
| After 4.0 | Review the installed release in Demo. Schedule the [22 A7V checks](https://github.com/fantuz/adamaudio-controller/issues/160) when authorized. Keep microphone, acoustic and repeatability checks separate. Extend device qualification only with independent evidence. |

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
