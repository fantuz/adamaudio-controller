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

Keep all seven values in the protected `apple-signing` GitHub environment, not
as repository secrets: `APPLE_CERTIFICATE_P12`,
`APPLE_CERTIFICATE_PASSWORD`, `APPLE_SIGN_ID`, `APPLE_TEAM_ID`,
`APPLE_API_ISSUER`, `APPLE_API_KEY_ID` and `APPLE_API_KEY_P8`. The P12 must be
password protected and stored as Base64. Store the P8 as its original PEM text,
including the BEGIN/END lines; do not Base64-wrap it a second time. The workflow
exposes these secrets only to the signing step, may create only a temporary
keychain and must delete it on success or failure. A ZIP is not stapled directly:
staple and verify the enclosed app before producing the final ZIP.

`APPLE_SIGN_ID` remains the certificate's 40-hex SHA-1 fingerprint. The tag
entry point ignores conventional whitespace, Unicode whitespace, invisible
Unicode format marks, colons and hyphens copied with that fingerprint. It
ignores only whitespace and invisible Unicode format marks copied with
`APPLE_TEAM_ID`. Printable labels, non-hex text and other controls fail before
import with a field-specific diagnostic that does not print the value. The
normalized fingerprint, Developer ID Application subject and ten-character
team must still match the imported identity exactly.

The tag-only entry point is `packaging/apple_keychain_native.sh`. It checks the
repository, tag, source revision, version, architecture, Developer ID
fingerprint and team before importing anything. The script uses the pinned Apple
Developer ID G2 intermediate, an App Store Connect API key and a temporary
keychain. `packaging/notarize_macos_native.py` verifies the qualified input and
receipt, signs the helper and app explicitly, rejects unsafe archive members,
records Apple's submission UUID and reopens the final stapled ZIP for checks.
The separate **Sign and notarize native macOS preview** workflow can be
dispatched only with a release tag selected. It rebuilds the one-file helper
with PyInstaller's Developer ID option after the temporary keychain is ready,
then creates and notarizes both native architectures. The resulting artifacts
first enter a private draft release. Receipt validation, the exact draft
inventory and the required Intel macOS 15 hands-on pass must complete before
those unchanged bytes can be published as separate preview downloads.

The maintainer has authorized a qualified SwiftUI **Preview** in the v4.1.3
release, alongside the existing PySide macOS download. This does not authorize
replacement of the PySide fallback. Live A7V control, calibration, phone,
microphone and playback belong to later native milestones and retain the
existing Python safety engine.
