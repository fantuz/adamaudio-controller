# Native macOS preview

[Tracker #210](https://github.com/fantuz/adamaudio-controller/issues/210) ·
[Bridge and SwiftUI #211](https://github.com/fantuz/adamaudio-controller/issues/211) ·
[Signing and notarization #212](https://github.com/fantuz/adamaudio-controller/issues/212) ·
[Qualification #213](https://github.com/fantuz/adamaudio-controller/issues/213)

The first native macOS 15 interface is a separate **preview**. It does not
replace the PySide desktop application, connect to a monitor or claim feature
parity. It starts offline with Demo data disabled.

## Architecture

```text
SwiftUI preview
    ↕ bounded JSON Lines over private stdin/stdout
bundled adamctl helper
    └── Python control, recovery and analysis engine
```

The app launches its architecture-matched helper with `Process`. It does not
use a shell, a localhost port, TLS or embedded Python. Standard output carries
protocol JSON only. The first bridge allowlist contains offline readiness and
in-memory Demo controls. Discovery, LAN control, files, microphone and playback
are absent from the bridge.

Release builds resolve only the signed helper inside `Contents/Helpers` and use
a single native window. Command-line or environment helper overrides exist only
in debug/test builds, so closing the window cannot strand another visible
session and an installed app cannot substitute an external executable.

Every request has protocol 1, a unique identifier and, for a mutation, the
expected state revision. Frames are limited to 64 KiB. Duplicate identifiers,
stale revisions, unknown methods, malformed messages and unavailable controls
fail closed. A lost or timed-out helper response is never replayed. Restarting
creates a fresh offline session.

The first valid response in each helper session has a bounded 15-second cold-
start deadline so an architecture-matched packaged helper can initialize on a
slower Intel Mac. After that response, every request returns to the five-second
deadline. Explicit shorter test deadlines remain authoritative, and stop,
timeout or retry resets the session to the cold-start state without replaying a
request.

The preview can opt into A4V, A44H, A7V, A77H or A8H simulation and rehearse a
linked ±0.5 dB step, Mute, Dim and reset. Sub8 PRO and Sub10 PRO appear as
read-only profiles. These changes exist only in the helper's memory and do not
establish hardware behavior.

## Build and test

On macOS 15 or later:

```sh
swift test --package-path native/macos
swift build --package-path native/macos -c release
ADAMCTL_PATH="$PWD/build/portable-cli/bin/adamctl" \
  swift test --package-path native/macos
python packaging/macos_native.py
```

The ordinary Python suite pins the same protocol fixture and proves the helper's
self-test opens no network, audio or file resource. GitHub builds both Intel and
Apple-silicon targets. Hosted success is source/package evidence, not a visible
or physical result.

The only available hands-on Mac is an Intel MacBook Pro running macOS 15. Its
eventual acceptance covers Gatekeeper launch from the downloaded artifact,
keyboard and VoiceOver labels, resizing, light/dark appearance, Demo behavior,
idle stability and helper failure recovery. Apple-silicon installation and
visible behavior remain **NOT RUN**.

## Trust and release boundary

The immutable v4.2.0 tag passed protected preflight, then both hosted Mac jobs
failed inside the one combined protected step. Because that step covered every
operation from credential validation through cleanup, the status did not prove
a phase or root cause. Assembly was skipped, the private draft stayed
unpublished and no protected log or secret value was opened.

v4.2.1 keeps that single secret-bearing process and adds a separate bounded
phase receipt. A no-secret step initializes an owner-only regular file in
`RUNNER_TEMP`; the process updates an exact closed schema atomically; and a
no-secret `if: always()` step reports only fixed phase, predicate, ordinal and
cleanup tokens. The ordinal names the current attempted phase, not successful
work. Primary and cleanup states are independent. Duplicate, malformed,
non-monotonic or inconsistent state fails closed, and the receipt is never
uploaded.

The immutable v4.2.1 tag then passed protected preflight. Its Intel job reached
the bounded `identity_import` phase, failed with cleanup completed and uploaded
no signed preview. Apple-silicon was cancelled with zero steps and final
assembly was skipped. v4.2.2 supplied macOS `security import` with the explicit
`pkcs12` format for the decoded identity. The exact v4.2.2 release commit then
passed all six hosted builds, both Windows installers, private 30-asset draft
staging, independent standard-draft verification and protected preflight. Both
protected Mac jobs progressed past import before reporting
`phase=identity_probe predicate=failed count=18 cleanup=completed`; neither
uploaded a signed preview and final assembly was skipped.

That evidence proves that the explicit PKCS#12 import crossed the earlier
boundary, but it does not prove why the strict probe failed. Source comparison
with the working Recordbox and Prolink patterns found the strongest concrete
code defect: ADAM named the temporary keychain explicitly for `codesign` but
never activated it in the user keychain search list, so strict Apple chain
policy could not reliably resolve the imported Developer ID G2 intermediate.
A mismatched imported leaf remains a secondary, unproven possibility. The
credentials were not changed.

v4.2.3 snapshots the exact user keychain search list, prepends the isolated
temporary keychain for the protected lifecycle, and restores the exact snapshot
before deletion. Its exact-main six-platform build, both Windows installers,
private 30-asset draft and independent draft verification passed. Protected
preflight also passed. Intel then reported
`phase=identity_probe_sign predicate=failed count=18 cleanup=completed`;
Apple silicon acquired no runner and executed zero steps. No signed preview was
uploaded and final assembly was skipped.

That v4.2.3 phase was still wider than its name: it began before search-list
snapshot, activation, probe creation and `codesign`. The result therefore does
not prove that signing was attempted. v4.2.4 separates each of those boundaries
into a fixed receipt phase, checks the activated and restored search lists by
exact readback, and builds the disposable probe as a fresh data-only inode rather than copying
metadata from a SIP-owned system executable. It ad-hoc signs and strictly
verifies that fresh target before the imported-identity access probe. Only the
disposable access probe disables timestamping; product signing remains
hardened and timestamped.

The exact v4.2.4 release commit then passed all six hosted builds, both Windows
installers, private 30-asset draft staging and independent standard-draft
verification. Protected preflight passed. Both Mac architectures progressed
through the identity probe and notary-profile setup before reporting the same
bounded result:

```text
phase=input_receipt predicate=failed count=28 cleanup=completed
```

No protected artifact was uploaded and final assembly was skipped. No protected
log, artifact, credential or private-key material was opened or downloaded.
The immutable tag, failed run and private unpublished draft remain unchanged.

The `input_receipt` phase also covered archive extraction and layout checking.
Replaying both ordinary reviewed inputs found two deterministic defects. The
production `ditto --keepParent` archive contains an explicit app-root directory,
while the synthetic extractor fixture began at its children and the allowlist
rejected the real root. The producer also calculated executable and helper
digests before ad-hoc signing changed those files, then placed the stale hashes
beside an archive of the post-sign bytes. This is not evidence of a certificate
or App Store Connect key problem; those credentials remain unchanged.

v4.2.5 accepts the exact app-root member only as a directory, without weakening
the link, traversal, duplicate, type, size or layout checks. It validates the
unsigned staged layout, performs ad-hoc signing, recalculates the inner hashes
from those signed bytes and records them before archiving. The ordinary Mac
build reopens the actual `ditto` archive and adjacent receipt with the same
no-secret exact-input validator used before the protected secret-bearing step.
The protected process validates that input again and never repairs provenance
after credentials become available.

Ordinary macOS CI now runs a secret-free native smoke with a short-lived
self-signed identity and isolated temporary keychain before the full suite. It
uses no repository signing secret or Apple service, but exercises native
PKCS#12 import, partition-list access, temporary-first activation/readback,
fresh-inode ad-hoc and identity signing, certificate extraction, exact search
restoration and deletion on both hosted architectures. This closes the earlier
mock-only gap without claiming protected credential validity. The public leaf
pin, Team ID, certificate OIDs, G2 intermediate and six-secret boundary remain
unchanged.

The immutable v4.2.5 tag points to
`7ebdac4dd2fa2a5dea9b6104b3f92583859e526a`. Exact-main run 53080100962
attempt 2 passed all six hosted platforms, both Windows installers and private
standard-draft staging. Protected run 53085430266 completed on Intel and Apple
silicon with the exact bounded receipt
`phase=complete predicate=passed count=33 cleanup=completed`. Independent
verification matched the complete private 34-asset draft, 16 manifest records
and 33 checksum lines; both native records were Accepted and stapled for Team
`Z5RR42UDV5` and the source-controlled leaf SHA-256
`86EAC0EE821EE3508FA38CC2CB1B5AD21C18186673B848718BCEEE9DB5C266F6`.

That success does not make v4.2.5 public. A separate Windows Sandbox upgrade
from the public v3.9.1 release failed exact payload comparison, and physical
Intel macOS 15 visible acceptance was not completed. The v4.2.5 tag and private
draft therefore remain immutable and unpublished. v4.2.6 carries a narrowly
version-gated Windows installer cleanup and the bounded native bridge cold-start
deadline described above. It does not change the bundle identifier, pinned
Developer ID identity, App Store Connect key, protected workflow or notarized
v4.2.5 bytes. Any v4.2.6 release must create a
new immutable tag, repeat protected count-33 completion for both architectures,
verify a new complete private draft and pass the physical Intel macOS 15
Gatekeeper, visible Preview and stapling checks before publication.

Protected credential, identity, Apple tool, submission and temporary-path
output stays captured behind fixed diagnostics. Apple's submission UUID remains
process-local. Only its SHA-256 digest enters transient Actions evidence used by
final assembly; neither value enters logs, the phase summary or public release
assets. Credential-file removal,
keychain deletion or retained lock and private-workspace deletion are checked;
a cleanup-only failure keeps
the primary result intact and fails the job.

The preview will use a separate bundle identifier until a cutover is approved.
Pull requests receive no Apple credentials. A reviewed release tag will import
a Developer ID Application identity into a temporary keychain, sign nested code
before the outer app with hardened runtime and timestamping, submit through
`notarytool`, staple the accepted ticket and create the final ZIP afterwards.
Freshly extracted bytes must pass strict `codesign`, Gatekeeper, stapler and
helper-integration checks.

The signing design follows the tested pattern in `fantuz/entropy-service`, but
its scripts and failure cases are independently adapted and tested here. Private
certificate and API-key material must never enter the repository, artifact or
logs. If credentials or Apple acceptance are unavailable, notarization is
**BLOCKED/NOT RUN**, not passed.

A Developer ID Application certificate is a **team-wide signing identity**, not
an app-specific certificate. The same valid identity can sign more than one
bundle identifier. A separate certificate and private key for this preview is
an isolation and rotation choice, not an Apple requirement; it must not be
described as an application registration. Code signing uses that certificate
and private key, while `notarytool` uses a separate App Store Connect API key.

Keep all six values in the protected `apple-signing` GitHub environment, not
as repository secrets: `APPLE_CERTIFICATE_P12`,
`APPLE_CERTIFICATE_PASSWORD`, `APPLE_TEAM_ID`,
`APPLE_API_ISSUER`, `APPLE_API_KEY_ID` and `APPLE_API_KEY_P8`. The P12 must be
password protected and stored as one Base64 layer. The P8 may be its original
PKCS#8 PEM text, including the BEGIN/END lines, or one Base64 layer containing
that complete PEM. A bounded decoder canonicalizes the PEM and OpenSSL parses
the resulting key before `notarytool` can use it. Double encoding, trailing
text, malformed DER, a noncanonical key identifier or malformed issuer UUID and an
existing or linked output path are rejected with fixed diagnostics.

The workflow exposes these secrets only to the signing step and creates only a
temporary keychain. It records the exact pre-existing user keychain search
list, prepends only that temporary keychain and, from v4.2.4, reads the list
back before private-key use. It restores the exact snapshot, reads that state
back, and only then deletes the
temporary keychain. If restoration or deletion fails, the job fails closed,
attempts to lock the retained keychain and leaves it only for ephemeral-runner
teardown. A ZIP is not stapled directly: staple and verify the enclosed app
before producing the final ZIP.

No fingerprint is supplied as a secret or configuration value. The tag entry
point ignores only Unicode whitespace and invisible Unicode format marks copied
with `APPLE_TEAM_ID`, then imports the P12 explicitly as PKCS#12 into an
otherwise isolated temporary keychain. It requires exactly one valid
private-key-backed code-signing identity
and derives the 40-hex SHA-1 fingerprint from that identity without printing its
inventory.

Derivation is not sufficient by itself. v4.2.4 validates the selected public
certificate and pin before private-key use, materializes a fresh data-only
Mach-O probe, ad-hoc signs and verifies it, then signs it with the derived
identity and active temporary keychain. Its strict requirement checks Apple's
generic anchor, the exact Team OU, the Developer ID G2 issuer OID and Developer
ID Application leaf OID. Snapshot, activation, materialization, ad-hoc signing,
identity signing, strict policy, leaf extraction and public-pin comparison are
separate bounded phases; a successful protected process ends at the exact
closed ordinal `count=33`. The extracted public leaf must match the
source-controlled Team ID and DER SHA-256 in
`packaging/apple_developer_id.json`. The hash is public metadata, not a private
key or password. It prevents a valid but wrong, stale or newly substituted
same-Team certificate from silently signing the preview. Certificate renewal
therefore requires a reviewed public-pin change; there is no automatic
fallback.

The protected process no longer runs PyInstaller, resolves Python packages or
builds Swift code while the signing identity is available. The ordinary
six-platform workflow builds and tests an ad-hoc preview on the exact release
commit and uploads a ZIP plus receipt as a separate, attempt-qualified native
input artifact. Preflight selects the exact successful `main` run and the exact
unexpired artifact for each architecture. Immediately before the six-secret
step, it rechecks the remote branch head and tag. Preflight and final assembly
check the private draft with their narrowly scoped `contents: write` tokens;
the signing matrix retains `contents: read` because a read token cannot inspect
the draft. The protected process validates the archive digest, exact receipt
schema and the extracted bundle, helper and executable digests before the first
Developer ID signature.
Direct `codesign` calls name the temporary keychain explicitly. Raw identity,
import and signing-tool output remains captured behind bounded diagnostics.

The tag-only entry point is `packaging/apple_keychain_native.sh`. It checks the
repository, tag, source revision, version, architecture and team before
importing anything. It derives and rechecks the sole usable identity, signs a
probe against the pinned public leaf and uses the pinned Apple
Developer ID G2 intermediate, an App Store Connect API key and a temporary
keychain. `packaging/notarize_macos_native.py` verifies the qualified input,
receipt and extracted inner digests, signs and separately verifies the helper,
main executable and app, rejects unsafe archive members,
records a one-way digest of Apple's submission UUID and reopens the final
stapled ZIP for checks.
The separate **Sign and notarize native macOS preview** workflow can be
dispatched only with a release tag selected. It builds the one-file helper with
PyInstaller during the ordinary reviewed build, then signs and notarizes those
exact inputs for both native architectures without rebuilding them in the
protected job. The resulting artifacts first enter a private draft release.
Receipt validation, the exact draft
inventory and the required Intel macOS 15 hands-on pass must complete before
those unchanged bytes can be published as separate preview downloads.

The producer workflow's official GitHub actions are pinned to reviewed commit
SHAs. Its cross-platform Python requirements are still version-ranged rather
than a fully hashed multi-platform lock, so the exact run and receipts preserve
what was tested but do not claim bit-reproducible dependency resolution. A
dependency lock, SBOM or build attestation remains separate supply-chain
hardening.

The v4.2.6 candidate continues the qualified SwiftUI **Preview** plan alongside
the existing PySide macOS download. Exact-head Intel CI exposed a packaged
helper cold start that exceeded the former universal five-second deadline. The
candidate gives only a not-yet-established helper session 15 seconds; normal
requests remain bounded at five seconds, no request is replayed and a stop or
retry resets the deadline state. Retained v4.2.5 protected success is historical
evidence only; v4.2.6 publication still requires both protected architectures
to report
`phase=complete predicate=passed count=33 cleanup=completed`, complete private
draft assembly, Windows Sandbox acceptance and the Intel macOS 15 hands-on pass.
This does not replace the PySide fallback. Live A7V control, calibration,
phone, microphone and playback belong to later native milestones and retain
the existing Python safety engine. The fresh tag, draft and physical acceptance
decision is tracked in
[v4.2.6 release issue #247](https://github.com/fantuz/adamaudio-controller/issues/247);
the Windows cleanup implementation remains separately gated by
[#246](https://github.com/fantuz/adamaudio-controller/issues/246).
