# Coverage by model, platform and feature

## v4.2.6 · Windows cleanup and native cold start

[Procedure](TESTING.md#v426-windows-upgrade-cleanup-and-native-cold-start) ·
[Results](VALIDATION-v4.2.6.csv) ·
[Cleanup #246](https://github.com/fantuz/adamaudio-controller/issues/246) ·
[Native cold start #249](https://github.com/fantuz/adamaudio-controller/issues/249) ·
[Windows ARM64 acceptance #250](https://github.com/fantuz/adamaudio-controller/issues/250) ·
[Release tracker #247](https://github.com/fantuz/adamaudio-controller/issues/247)

This patch changes the Windows installer boundary for an exact public v3.9.1
predecessor and the native Preview's helper-session timeout state. It does not
add a model, control, calibration, transport or external-DSP capability. The
x64 and ARM64 allowlists contain 27 and 26
reviewed installer-owned `_internal/` paths respectively. The architecture
difference is the old runtime payload: each has its own OpenBLAS file and x64
alone has `api-ms-win-crt-private-l1-1-0.dll`.

Synthetic and packaged negative tests can establish exact version and
architecture gating, hash and identity checking, reparse refusal and
fail-before-delete behavior. Exact software parent `e0a821a` passed those boundaries,
including damaged-predecessor and junction-linked packaged refusals with every
target byte unchanged. Fresh hash-bound Windows Sandbox x64 clean,
public-v3.9.1 and private-v4.2.5 cases then passed installation, upgrade,
preservation, repair and uninstall. The native Windows ARM64 job consumed the
exact installer artifact already produced and uploaded by the x64 build job,
removed its 26 reviewed predecessor paths and uploaded no duplicate release
input. A clean install and a v4.2.5 upgrade remained controls and did not enter
the cleanup path.

User-created `adam_controller.yaml` and `recorder.html` exports are not
installer payload. The upgrade must preserve them byte-for-byte, along with
Demo and unrelated preferences, while removing every reviewed obsolete runtime
target. Export preservation and exact product payload comparison are recorded
as different assertions.

The native Preview allows 15 seconds only until a helper session returns its
first matched, validated response. Established requests retain five seconds,
explicit shorter deadlines still win and a stopped or failed session resets
without replay. Deterministic delayed-response tests and real Intel and
Apple-silicon packaged integrations are required separately from the Windows
upgrade checks. Both hosted integrations passed at the exact head. The first
Intel attempt was blocked before product tests by the runner image's TLS
library and remains separate from its failed-job-only retry.

The exact software parent also passed the isolated offline source gate. Its
1,800-test inventory had 1,759 executed cases with no failure, error or
unexpected success and 41 independently reviewed tool-dependent skips; hosted
Windows ran all 1,800 with no skip. Demo and CLI smoke, Home Assistant
templates, 32-peer Studio stress and 250,000 linked Demo steps also passed. Its
60.2-second idle/focus observation grew traced
heap by 5,912 B. Separate offscreen gates passed 500 pointer selections at five
scales and four short scale/focus runs. The 7,200.3-second 100% run completed
240 keyboard cycles, 7,085 stable frame/focus samples and 72,003 heartbeat
ticks with no gap over 500 ms; the longest was 157 ms and p50/p95/p99 were
94/110/110 ms. Traced heap grew 183,799 B and peaked at 249,319 B. A
reference-only guest independently established the exact 41-item
Windows-Sandbox skip inventory. These automated results do
not establish visible PySide behavior or deployed external automation; those
remain **NOT RUN**.

The v4.2.5 clean Windows Sandbox result remains a PASS; its separate public
v3.9.1 upgrade remains a FAIL. The immutable v4.2.5 tag and verified private
draft stay unpublished. Reviewed v4.2.6 final head `e8d98a0` and exact release
commit `0756008` passed their six-platform matrices, both installer builds and
native ARM64 acceptance. Exact-main also staged the independently verified
30-asset standard draft. Immutable tag `v4.2.6` and protected run 53268139207
produced the independently verified complete 34-asset draft; both native
records are Accepted and stapled. Both bounded receipt-report steps passed, but
the exact Summary text is unavailable through supported GitHub metadata. Human
inspection of the authenticated Summary also showed no job-summary cards, so
the designed display channel remains **INCONCLUSIVE**. Physical Intel macOS 15
visible acceptance and public verification remain **NOT RUN**. Visible PySide,
deployed external automation, physical speakers, LAN, phone, microphone,
playback and acoustics also remain **NOT RUN**.

## v4.2.5 · Reviewed native-input verification

[Procedure](TESTING.md#v425-reviewed-native-input) ·
[Results](VALIDATION-v4.2.5.csv) ·
[Repair #241](https://github.com/fantuz/adamaudio-controller/issues/241) ·
[Release tracker #242](https://github.com/fantuz/adamaudio-controller/issues/242)

This patch changes only the macOS native-preview package and release boundary.
Synthetic tests can establish that the exact explicit app-root directory is
accepted while a file, link, duplicate, traversal or unexpected member remains
rejected. They can also prove that ad-hoc signing mutations are reflected in
the receipt and that mismatched inner hashes fail before Developer ID signing.
Ordinary hosted Mac checks must reopen the actual `ditto` archive with the same
no-secret validator used by the protected path before uploading it.

Those results do not establish that the protected Developer ID identity signs,
that Apple accepts or staples either architecture, or that the downloaded app
launches visibly. Publication still requires both protected architectures to
complete at count 33, a verified 34-asset private draft, Windows Sandbox and
Intel macOS 15 acceptance. No model, control, calibration, external-DSP or
transport capability changes. Physical speakers, LAN, phone, microphone,
playback and acoustics remain **NOT RUN**.

## v4.2.4 · Fresh-inode signing probe

[Procedure](TESTING.md#v424-fresh-inode-signing-probe) ·
[Results](VALIDATION-v4.2.4.csv) ·
[Tracker #239](https://github.com/fantuz/adamaudio-controller/issues/239)

This patch changes only the macOS release-signing probe and its ordinary-CI
native smoke coverage. Synthetic tests can establish phase isolation,
fresh-inode materialization, exact search-list readback, ad-hoc verification,
bounded private-key access arguments and cleanup. Secret-free hosted smoke can
establish that those native keychain and signing operations work with an
ephemeral self-signed identity on each runner architecture. Neither result
proves the protected Developer ID identity, Apple notarization, stapling or a
visible installed launch.

No model, control, calibration, external-DSP or transport capability changes.
Physical speakers, LAN, phone, microphone, playback and acoustics remain
**NOT RUN**. Publication still requires both protected architectures, complete
private inventory, Windows Sandbox and Intel macOS 15 acceptance.

## v4.2.3 · Temporary keychain activation

[Procedure](TESTING.md#v423-temporary-keychain-activation) ·
[Results](VALIDATION-v4.2.3.csv) ·
[Tracker #237](https://github.com/fantuz/adamaudio-controller/issues/237)

This patch changes only the protected macOS temporary-keychain search-list
lifecycle and safe probe phase granularity. Synthetic tests can establish
argument-safe snapshot, activation, exact restoration, retention on failure,
operation ordering and bounded diagnostics. They cannot establish that the
protected identity satisfies the source-controlled certificate pin or that
Apple accepts, notarizes, staples or launches the preview. Those claims require
both protected architectures, complete private inventory, Windows Sandbox and
Intel macOS 15 acceptance for the exact candidate.

No model, control, calibration, external-DSP or transport capability changes.
Physical speakers, LAN, phone, microphone, playback and acoustics remain
**NOT RUN**.

## v4.2.2 · Explicit PKCS#12 identity import

[Procedure](TESTING.md#v422-explicit-pkcs12-identity-import) ·
[Results](VALIDATION-v4.2.2.csv) ·
[Tracker #235](https://github.com/fantuz/adamaudio-controller/issues/235)

This patch changes only the protected macOS identity-import format selection.
The synthetic harness can establish the exact `security import` arguments,
failure isolation, bounded output and cleanup behavior. It cannot establish
that the real protected P12 imports, contains a matching private key, reaches
Apple, notarizes, staples or launches visibly. Those claims require the exact
candidate's dual-architecture protected run, complete private inventory,
Windows Sandbox and Intel macOS 15 acceptance.

No model, control, calibration, external-DSP or transport capability changes.
Physical speakers, LAN, phone, microphone, playback and acoustics remain
**NOT RUN**.

## v4.2.1 · Protected-signing diagnostics

[Procedure](TESTING.md#v421-protected-signing-diagnostics) ·
[Results](VALIDATION-v4.2.1.csv) ·
[Tracker #231](https://github.com/fantuz/adamaudio-controller/issues/231)

This patch changes only the protected macOS release evidence boundary. It adds
no model, control, calibration or transport capability. Synthetic tests cover a
closed current-phase receipt, bounded output and independent cleanup state.
Those results do not establish Developer ID validity, Apple acceptance,
stapling, a visible Mac launch or any hardware behavior. The exact candidate's
protected dual-architecture run, Windows Sandbox and Intel macOS 15 acceptance
remain separate required evidence. Physical speakers, LAN, phone, microphone,
playback and acoustics remain **NOT RUN**.

## v4.2.0 · External DSP semantic interchange

[Guide](EXTERNAL-DSP.md) · [Procedure](TESTING.md#v420-external-dsp-interchange) ·
[Tracker #215](https://github.com/fantuz/adamaudio-controller/issues/215)

The desktop and CLI produce the same anonymous offline document. Synthetic
tests cover fixed routing, linked pairs, identity inputs, legacy Sub8 manual
stages, strict numeric/file limits, checksums and protected exports. The format
can describe a conflict; it cannot authorize an apply operation.

The Python and TypeScript boundaries share one byte-stable transparent fixture.
The separate adapter preview reproduces both digests, returns `apply: false`
and has static guards against device, session, command, network and browser
hardware APIs. It rejects raw text and bytes and is not a general file importer.
This is fixture-level software interoperability evidence only.

A7V remains the only physically evidenced control profile in this topology.
Legacy Sub8 is an offline/manual equipment capability and is not added to the
ADAM/AES70 registry. Sub8 PRO remains a distinct read-only LAN profile. DSP204
USB/Ethernet management is owned by a separate adapter and shares no protocol
or session with ADAM Controller.

Device application, real crossover response, advanced A7V filter clearance,
microphone, playback and listening are **NOT RUN**. A physical read-only DSP204
snapshot in the adapter project does not establish any of those results.

## v4.0.0 · Studio workflow and evidence handoff

[Candidate checks](VALIDATION-v4.0.0.csv) · [Procedure](TESTING.md#v400-verification) · [Tracker #208](https://github.com/fantuz/adamaudio-controller/issues/208)

The Studio Review workspace operates on the existing Demo model only. It stores anonymous review marks and redacted Explorer summaries separately from Studio and portable project files. A01–A22 field rows and H01–H26 bench cases are cross-referenced but never share outcomes. Software recovery means only that an independent Studio document round-tripped while services were stopped.

No v4 software result establishes a physical model, firmware, acoustic response, microphone, playback path or phone. The [22 A7V field checks](VALIDATION-v4.0.0-A7V.csv), hardware qualification, acoustic checks and deployed integrations remain **NOT RUN**.

## v3.9.1 · Desktop feedback

[Checks](TESTING.md#v391-verification) · [Results](VALIDATION-v3.9.1.csv) · [Release verification](https://github.com/fantuz/adamaudio-controller/issues/205)

The [installed Windows x64 A7V Demo](TESTING.md#v391-windows-demo-validation)
passed the visible interaction check (D3) after upgrading from v3.9.0.
The user reported normal operation with no flicker or Python crashes.

The changes use the same survey, Tools and Virtual phone controls across
models. The recovery exercise uses simulated readings. The Workbench test
uses an interrupted A8H rehearsal. All [22 A7V checks](VALIDATION-v3.9.1-A7V.csv)
are deferred. Model permissions and real-device coverage are unchanged.

## v3.9.0 · Guided calibration and Studio rehearsal

[Results](VALIDATION-v3.9.0.csv) · [Procedure](TESTING.md#v390-verification) · [Release and installed checks](https://github.com/fantuz/adamaudio-controller/issues/200)

Guided EQ and decay review use saved sessions or generated responses.
Placement uses the rectangular room model. Browser fixtures simulate a
microphone stream and HTTPS timing. Routes operate on a detached Studio
copy. Network history reads anonymous reports. None of these results
certifies a speaker, microphone, physical phone or room.

The [22 A7V checks](VALIDATION-v3.9.0-A7V.csv), physical integration
and audio tests are **NOT RUN**. Keep human Demo sign-off and Windows
ARM64 Setup execution separate from automated desktop and build checks.

## v3.4.0 · Offline calibration and connection recovery

[Software checks](VALIDATION-v3.4.0.csv) · [Procedures](TESTING.md#v340-verification) · [Qualification history](https://github.com/fantuz/adamaudio-controller/issues/191)

EQ advice and listening-area comparisons use saved or simulated data. Numerical checks cover predictions, relative levels and interpolation. The network review reads anonymous reports. Virtual phone cases exercise the recorder in memory. Separate loopback checks cover local services. A successful simulation does not establish microphone accuracy, physical phone recovery or actual LAN behavior.

**[A7V Demo on Windows x64 validated](TESTING.md#v340-demo-sign-off)** on 25 December 2026. The user reported normal operation with no visible flicker or Python crashes. Automated checks sampled the running desktop. Separate offscreen tests exercised the installed modules at five display scales.

Windows ARM64 installer execution, [all 22 physical A7V checks](VALIDATION-v3.4.0-A7V.csv), microphone, playback, physical phone and other live integrations remain **NOT RUN**.

## v3.3.1 · Multi-position EQ menus

[Software checks](VALIDATION-v3.3.1.csv) · [Procedure](TESTING.md#v331-verification) · [Release tracker](https://github.com/fantuz/adamaudio-controller/issues/182)

**[A7V Demo on Windows x64 validated](TESTING.md#v331-demo-sign-off)** on 21 December 2026. The user confirmed that both menus rendered correctly in the installed release. Separate automated checks for [#181](https://github.com/fantuz/adamaudio-controller/issues/181) covered offscreen layout and native Windows interaction at 100%, 125%, 150%, 175% and 200%. Visible menu results apply to Windows x64 only.

Windows ARM64 installer execution, physical controls, microphones, playback and live integrations remain **NOT RUN**. The patch adds no device support or hardware permissions.

## v3.3.0 · Offline calibration, recovery and diagnostics

[Software checks](VALIDATION-v3.3.0.csv) · [Procedure](TESTING.md#v330-verification) · [Release tracker](https://github.com/fantuz/adamaudio-controller/issues/179)

EQ validation predicts performance on omitted response curves. Retake selection preserves earlier evidence. Diagnostic comparisons use saved files. Studio recovery and automation rehearsal exercise simulated workspaces and pairs. None of these operations writes to physical monitors.

**NOT RUN** for this build unless separately recorded on the tracker — human Demo sign-off, Windows ARM64 installer execution, [22 physical A7V checks](VALIDATION-v3.3.0-A7V.csv), Left and Right restoration, a real phone, microphone, playback, physical MIDI and live Home Assistant. Prior validations apply to their named builds.

## v3.2.0 · Offline diagnostics and survey analysis

[Software checks](VALIDATION-v3.2.0.csv) · [Procedure](TESTING.md#v320-verification) · [Release tracker](https://github.com/fantuz/adamaudio-controller/issues/170)

**[Windows x64 A7V Demo validated](TESTING.md#v320-demo-sign-off)** on 21 December 2026. The [user confirmation](https://github.com/fantuz/adamaudio-controller/issues/170#issuecomment-7899976953) adds D3 to the 38 release passes. The [results sheet](VALIDATION-v3.2.0.csv) now records **39 passed and 8 deferred**.

Discovery lab and Virtual phone use invented targets. Services & Security tests temporary loopback endpoints and locally generated configuration formats. Listening area reports relative levels within a matched survey setup. No feature expands the set of supported hardware writes.

The [22 physical A7V checks](VALIDATION-v3.2.0-A7V.csv), real phones, live Home Assistant, physical MIDI, microphone capture, playback and Windows ARM64 installer execution remain **NOT RUN**. Earlier sign-offs apply only to their recorded builds.

## v3.1.0 · Connections and calibration readiness

[Procedure](TESTING.md#v310-verification) · [Software results](VALIDATION-v3.1.0.csv) · [A7V checklist](VALIDATION-v3.1.0-A7V.csv) · [Release tracker](https://github.com/fantuz/adamaudio-controller/issues/161)

**Windows x64 A7V Demo validated on 20 December 2026.** The [user confirmation](https://github.com/fantuz/adamaudio-controller/issues/161#issuecomment-7890862852) adds D3 to the 32 release passes. The [updated record](TESTING.md#v310-demo-sign-off) covers 33 passes and 8 deferred cases. The installed app also passed 94 automated checks and 26 additional web checks.

Software checks use Demo, generated samples, mocked discovery and loopback connections. A confirmed phone display receipt records a browser action. A calibration comparison covers stored readings at two times. Neither establishes microphone accuracy, acoustic delay, sound pressure or physical monitor support.

All 22 A7V checks, physical phones, MIDI, live Home Assistant, Windows ARM64 installer execution, listening, playback and microphone capture remain **NOT RUN** for this version. Keep previous physical results attached to their original builds.

## v3.0.1 · Dialog rendering

[Regression procedure](TESTING.md#v301-dialogs) · [Results](VALIDATION-v3.0.1.csv) · [Release and upgrade record](https://github.com/fantuz/adamaudio-controller/issues/151)

**Windows x64 A7V Demo validated on 20 December 2026.** The [user confirmation](https://github.com/fantuz/adamaudio-controller/issues/151#issuecomment-7880011978) covers the qualification menus, Connection checks contrast and Operation history header. D3 brings the total to 27 passes across 34 cases.

Seven cases remain **NOT RUN**. They cover Windows ARM64 installer execution, physical monitors, separate Left and Right restoration, microphone and playback, physical MIDI and live Home Assistant.

## v3.0.0 · A7V qualification and recovery

[Candidate results](VALIDATION-v3.0.0.csv) · [Windows and platform checks](https://github.com/fantuz/adamaudio-controller/issues/144) · [A7V observations](https://github.com/fantuz/adamaudio-controller/issues/143)

The software adds a guided record, identity checks, comparisons, interruption history, LAN timing and integration status. Only physical readback can qualify an individual device. No expanded hardware permissions or acoustic claims. Physical interoperability with the phone recorder is tracked in [#108](https://github.com/fantuz/adamaudio-controller/issues/108).

## v2.9.0 · Verification plans

**22 passes and nine deferrals.** The [release workflow](https://github.com/fantuz/adamaudio-controller/actions/runs/50523409143) passed 1,341 tests per native target. The [Windows x64 upgrade](https://github.com/fantuz/adamaudio-controller/issues/127#issuecomment-7872665267) verified 378 files and passed 459 tests across 120 installed modules. Physical testing, human observations and Windows ARM64 installation were **NOT RUN** at release. The [post-release A7V checks](A7V-HARDWARE.md) covered firmware readback, Identify, single and linked trim, and a Right-only brightness restore. Both profiles matched their backups. The [separate results sheet](VALIDATION-v2.9.0-A7V.csv) records the retests and the unresolved visual comparison at 128.

The [release sheet](VALIDATION-v2.9.0.csv) separates plan generation and CLI parity (I1), desktop planning and review (T1) and installed package tests (I2). Source fixtures cover all A Series and Sub PRO profiles, unknown models, absent and stale evidence, source changes and simulated pairs. Review labels cannot qualify a device. [Verification procedure](TESTING.md#v290-verification-plans)

## v2.8.0 · Offline firmware comparison

**22 passes and nine deferrals.** The [release workflow](https://github.com/fantuz/adamaudio-controller/actions/runs/50516584095) passed 1,320 tests per native target. The [Windows x64 upgrade](https://github.com/fantuz/adamaudio-controller/issues/124#issuecomment-7871725147) verified 378 files and passed 438 tests across 118 installed modules. Physical testing, human observations and Windows ARM64 installation remain **NOT RUN**.

The [release sheet](VALIDATION-v2.8.0.csv) separates reader and CLI checks (I1), scripted Windows interaction (T1) and installed comparison checks (I2). Fixtures cover the five A Series models, both Sub PRO profiles, unknown devices, single slots, pairs and Demo replay. A7V application results require independently valid evidence on both sides. Sub PRO remains read-only. [Verification procedure](TESTING.md#v280-firmware-comparison)

## v2.7.0 · Firmware inventory and fault replay

**22 passes and nine deferred checks.** The [release build](https://github.com/fantuz/adamaudio-controller/actions/runs/50504793036) passed all 1,295 tests per target across six platforms. The [isolated Windows x64 upgrade](https://github.com/fantuz/adamaudio-controller/issues/119#issuecomment-7869983106) verified 378 payload files and passed 413 tests against 115 installed modules. Human observation, ARM64 Setup execution and physical integrations remain **NOT RUN**.

The [release sheet](VALIDATION-v2.7.0.csv) separates source checks (I1, T1) from the installed inventory workflow (I2). The [inventory results](VALIDATION-inventory.csv) retain earlier failures and retests. Two simulated A7V slots exercise the replay timeline. Fixtures cover all five A Series models, Sub8 PRO, Sub10 PRO and unknown devices. The package comparison requires consistent A7V application evidence and a known package source. A bootloader alone leaves the application unknown.

[Brightness timing](TESTING.md#demo-brightness-and-history-timing) covers five Demo profiles. No additional live capabilities are claimed. Hardware, acoustic measurements and comparison with a running vendor utility remain **NOT RUN**.

## v2.6.2 · Shared Qt dialogs

The [release build](https://github.com/fantuz/adamaudio-controller/actions/runs/50490786312) passed 1,275 tests on each of six platforms. The [Windows x64 upgrade](https://github.com/fantuz/adamaudio-controller/issues/114#issuecomment-7867833493) passed 391 tests against 110 installed modules. The final release has 21 passing checks and ten deferrals. The sheet also retains the superseded archive failure. System file pickers, human observation, ARM64 installation and physical testing remain **NOT RUN**.

The [patch results](VALIDATION-v2.6.2.csv) cover file and input dialogs shared across models. F1 checks contrast, keyboard focus and selection on the source build. F2 repeats the picker tests against installed Windows modules. [Original failure and fix](VALIDATION-file-dialogs.csv) · [Release tracking](https://github.com/fantuz/adamaudio-controller/issues/114). No model capability or live control changed.

## v2.6.1 · Listener startup and phone pairing

**58 passes and ten deferred checks.** The [published build](https://github.com/fantuz/adamaudio-controller/actions/runs/50439101300) passed 1,271 tests per target. The [x64 upgrade](https://github.com/fantuz/adamaudio-controller/issues/107#issuecomment-7860514544) passed 387 tests against 110 installed modules. Physical phones and Wi-Fi, human Demo observation, Windows ARM64 installation, audio, monitors and external integrations remain **NOT RUN**.

The [results sheet](VALIDATION-v2.6.1.csv) adds NET1 for port conflicts and NET2 for recorder pairing. Use [the verification guide](TESTING.md#v261-listener-and-recorder-checks) to repeat them. A successful HTTPS exchange on loopback covers the desktop server and browser code. Certificate trust on the phone, the wireless network and microphone behavior require separate checks. No changes to monitor write support.

## v2.6.0 · Browser remote

**55 passes and ten deferred checks.** The [published release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.6.0) passed the [six-platform build](https://github.com/fantuz/adamaudio-controller/actions/runs/50431176081) and the [Windows x64 upgrade](https://github.com/fantuz/adamaudio-controller/issues/101#issuecomment-7859388191). See [verification details](TESTING.md#published-v260-software-checks) for the physical and human checks still outstanding.

[Results](VALIDATION-v2.6.0.csv) · [Procedure](TESTING.md#browser-remote-verification) · [Tracker](https://github.com/fantuz/adamaudio-controller/issues/101)

WEB1–WEB6 cover responsive layouts, one-use pairing, simulated stereo readback, interrupted connections, Studio selection and permissions. Desktop and Studio use separate in-memory targets. D6 exercises A8H backup timing and recovery. [#74](https://github.com/fantuz/adamaudio-controller/issues/74) remains open for the intermittent pre-save delay.

Automated Edge and Qt results cover emulated viewports and loopback. D3 and WEB7 require separate human and physical mobile checks. Existing device support is unchanged.

## v2.5.0 · Local automation

**49 passes and eight deferred checks.** D3 covers the [user’s confirmation of the installed A7V Demo](TESTING.md#installed-v250-demo-validation) on Windows x64. The user reported normal operation without visible flicker or Python crashes.

Use the [results](VALIDATION-v2.5.0.csv), [procedure](TESTING.md#local-automation-verification) and [tracker](https://github.com/fantuz/adamaudio-controller/issues/88) together. AT1 covers simulated input, bank persistence and preview. AT2 covers the session-only Demo rules. AT3 exercises loopback status updates and target isolation. AT4 checks generated packages and the dashboard using synthetic responses. AT5 covers automated display checks. These results do not establish compatibility with a physical MIDI controller, a deployed Home Assistant instance or a monitor.

## v2.4.0 · Project library

The [results](VALIDATION-v2.4.0.csv) and [tracker](https://github.com/fantuz/adamaudio-controller/issues/83) cover the [library](LIBRARY.md) separately from the controller. LIB1–3 cover indexed files, versions and comparisons. LIB4 covers calibration evidence and setup changes. LIB5–6 cover copy recovery, damaged inputs, private reports and complete archive imports. LIB7 covers interface checks. Read [the test procedure](TESTING.md#project-library-verification) for the limits of the generated inputs.

A file restore creates an offline copy. It cannot establish either speaker's settings. No model gains new live controls. Physical checks and listening remain deferred.

## v2.3.0 · Bass management

The [results sheet](VALIDATION-v2.3.0.csv) for [v2.3.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.3.0) records **35 passes and eight deferred checks**. The user confirmed the [installed A7V Demo](TESTING.md#installed-v230-demo-validation) after all 34 software and package checks passed. Six native jobs passed 1,137 tests each. The [public Windows x64 upgrade](TESTING.md#published-v230-windows-x64-upgrade) passed 144 installed tests including all 61 bass tests. See the [release tracker](https://github.com/fantuz/adamaudio-controller/issues/73), [verification guide](TESTING.md#bass-management-verification) and [intermittent test follow-up](https://github.com/fantuz/adamaudio-controller/issues/74).

| Evidence | What the test establishes | Boundary |
| --- | --- | --- |
| BASS1–2 | A stereo pair with zero, one or two virtual subs, shared controls, filter maths and previous room layouts | Ideal filters and point sources only |
| BASS3 | Known delay, inversion, cancellation and phase-referenced REW input | A shared acoustic reference requires user confirmation |
| BASS4–5 | Repeatable ranking, local sensitivity, five positions, map sampling and separate Guided offsets | Predictions do not establish in-room accuracy |
| BASS6–7 | Draft recovery, named alternatives, interchange, desktop input, rendering and focus | Automatic rendering checks cannot establish human perception |
| D3 | The user confirmed responsive controls, no visible flicker and no Python crashes | Installed v2.3.0 on Windows x64 with the A7V Demo profile |

[Bass management](BASS.md) runs offline. A7V, Sub8 PRO and Sub10 PRO labels do not imply measured loudspeaker responses. [Subwoofer exploration](SUBWOOFERS.md) remains read-only. Device writes, playback, microphone capture and radio performance have no additional qualification.

## v2.2.1 · Room survey dropdowns

**28 required checks passed and eight remain deferred** for [v2.2.1](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.2.1) at `8d2d327` on 18 December 2026. The [installed Windows x64 A7V Demo check](TESTING.md#installed-v221-demo-validation) passed after the user confirmed that the dropdowns rendered correctly and reported no flicker or Python crashes.

The six [platform builds](https://github.com/fantuz/adamaudio-controller/actions/runs/50332848177) passed 1,076 tests each. Both Windows installers built. The [published Windows x64 upgrade](TESTING.md#published-v221-windows-x64-upgrade) and 83 tests against installed modules passed. ARM64 Setup execution, physical equipment, live integrations and acoustic checks remain **NOT RUN**. See [release evidence](https://github.com/fantuz/adamaudio-controller/issues/66).

Case [S8](VALIDATION-v2.2.1.csv) covers the open Capture menus in [Room survey](SURVEY.md). It checks all four selectors and both sets of positions at 100%, 125%, 150% and 200%. [Verification](TESTING.md#survey-dropdown-verification) separates row bounds, focus, cancellation and target selection from static frame checks and human observations. Device and acoustic coverage is unchanged.

## v2.2.0 · Room surveys and optional Demo

**26 required checks passed and nine remain deferred** for [v2.2.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.2.0) at `3377c78` on 18 December 2026. Each of the six [native builds](https://github.com/fantuz/adamaudio-controller/actions/runs/50317443950) passed all 1,073 tests. Both Windows installers built. Windows x64 passed the [published upgrade from v2.1.0](TESTING.md#published-v220-windows-x64-upgrade) and 81 installed-module tests. Windows ARM64 installer execution remains **NOT RUN**. See the [validation record](VALIDATION-v2.2.0.csv) and [release tracker](https://github.com/fantuz/adamaudio-controller/issues/64).

| Area | Software checks | Deferred evidence |
| --- | --- | --- |
| Phone capture | Browser simulation, loopback HTTPS, timing, retry and WAV transfer | Real iOS and Android browsers, certificate trust on the device, Wi-Fi, microphone processing |
| Survey | Stationary and moving signal fixtures, drift and dropout, maps, exports and review | Physical placement, room response, calibrated accuracy and audible playback |
| Desktop | Offscreen Demo, scale, focus, stress and startup preferences | Visible interaction and perceived flicker |
| Monitor control | A4V, A44H, A7V, A77H and A8H synthetic profiles and fault plans | Physical control and restoration. Sub PRO remains read-only |

The [survey](SURVEY.md) accepts independent measurements without identifying or writing a physical monitor. It adds no new speaker compatibility claims. The v2.1.0 user observation below applies only to that earlier release.

## v2.1.0 · Qualification scope

**33 cases passed and eight remain deferred** for [v2.1.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.1.0) at `df1b92e` on 18 December 2026, including the [visible A7V Demo check](TESTING.md#installed-v210-demo-validation). Each of the six native builds passed 1,022 tests. Windows x64 also passed the [isolated upgrade and repair](TESTING.md#published-windows-x64-upgrade), 187 installed-module tests and 960 packaged frame and focus comparisons. Use the [results sheet](VALIDATION-v2.1.0.csv) for individual decisions and the [release tracker](https://github.com/fantuz/adamaudio-controller/issues/55) for evidence. Earlier results apply only to the versions originally tested.

| Scope | Required evidence | Limits |
| --- | --- | --- |
| A4V, A44H, A7V, A77H and A8H | Synthetic measurements, selected-pair checks, stale data and recovery. Include both A7V pairs. | No physical response or calibrated SPL claim. |
| Sub8 PRO and Sub10 PRO | Reject selection as a correction target. | Read-only inspection. No physical tests. |
| Listening positions and bands | Compare signed Left minus Right gaps per seat and band. Check the largest absolute residual before and after the proposed cut. | A single trim cannot correct conflicting bands or positions. |
| Measurement confidence | Exercise repeatability, noise, clipping, drift and microphone correction. Flag unavailable metadata. | File-based and simulated evidence only. |
| [Studio projects](PROJECTS.md) | Migrate v2.0.0 projects with scenes, stopped cues and undo. Reopen history without applying settings. | Project changes stay in the selected Demo workspace. |
| Comparisons and exports | Compare interactive views and exported HTML, CSV and JSON. Separate predictions from independent follow-ups. | Local reports only. |
| [Controller windows](READINESS.md#controller-windows) | Exercise keyboard focus, per-channel edits, selector confirmation, four scales, widget cleanup and process exits. | Offscreen rendering cannot establish flicker on a physical display. |
| Windows x64 | Offline Windows Sandbox, clean installer tests, v2.0.0 upgrade, installed files, repair, CLI and packaged checks. Main PC upgrade and visible A7V Demo passed. | Screen reader speech deferred. |
| Native packages | Windows, macOS and Linux on x64 and ARM64. Check both Windows installer builds. | Windows ARM64 Setup execution deferred. |

Physical monitors, microphone and playback, external MIDI hardware and a deployed Home Assistant instance remain **NOT RUN** for v2.1.0.

## v2.0.0 · Historical evidence

**[v2.0.0 at f869834](https://github.com/fantuz/adamaudio-controller/commit/f86983472c8f1dd5587e2ed722682a1c6165f2f7) passed 25 checks.** The 24 release checks and the [Windows x64 Demo follow-up](TESTING.md#windows-x64-demo-validation) are recorded in the [results sheet](VALIDATION-v2.0.0.csv). The user confirmed normal operation without visible flicker on the A7V profile. Eight checks remain **NOT RUN**, including screen reader speech, now tracked separately from visible interaction. Simulation cannot establish physical compatibility.

### Models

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

### Platforms

The native jobs use packaged entry points. Only Windows x64 has a dedicated Setup execution and saved-data upgrade exercise. A package build alone cannot confirm visible desktop behaviour, assistive speech or physical compatibility.

| Platform | Simulation | Installed or packaged software | Physical control | Acoustics | External integration |
| --- | --- | --- | --- | --- | --- |
| Windows x64 | Full suite, four display scales, endurance, 32 peers | Clean setup and uninstall, v1.8.0 upgrade and visible Demo, v1.9.0 upgrade in Windows Sandbox, repair, installed modules and both CLIs | Deferred | Deferred | Local HTTP, OSC, synthetic MIDI and Home Assistant templates |
| Windows ARM64 | Native suite | Desktop startup, file inventory, bundled and standalone CLI, Setup build only | Deferred | Deferred | Simulations and loopback |
| Linux x64 | Native suite | Desktop startup, file inventory, bundled and standalone CLI | Deferred | Deferred | Simulations and loopback |
| Linux ARM64 | Native suite | Desktop startup, file inventory, bundled and standalone CLI | Deferred | Deferred | Simulations and loopback |
| macOS Intel | Native suite | Packaged startup and standalone CLI | Deferred | Deferred | Simulations and loopback |
| macOS Apple silicon | Native suite | Packaged startup and standalone CLI | Deferred | Deferred | Simulations and loopback |

### Features and limits

| Feature | Simulation | Installed software | Physical control | Acoustics | External integration |
| --- | --- | --- | --- | --- | --- |
| [Stereo matching](MATCH.md) | Reference, exported traces, saved sessions, follow-up and three bands | Desktop and CLI reports, two scenes | Demo transfer only | Predicted residual and supplied follow-up kept separate | Local files |
| [Studio](STUDIO.md) and [projects](PROJECTS.md) | Single-pair identity, group guards, undo, stopped reopen | v1.9.0 workspace and project, match export and reload | Live group writes disabled | Deferred | Services stop on Match entry |
| [Automation](AUTOMATION.md) | Queue expiry, mute readback, rollback, stale and wrong target | Complete and interrupted CLI workflows | Live services read-only | No playback | No external Home Assistant deployment or physical MIDI input |
| [Recovery](READINESS.md) | Missing, changed and unreadable file cases | Same-version Setup repair on Windows x64 | Live stereo preset recall disabled | Deferred | Local files only |
| [Controller and measurements](CALIBRATION.md) | Protocol and calibration fixtures | Demo startup and offline analysis | Both A7V restore checks deferred | Mic, playback and calibrated SPL untested | No device discovery during tests |

This is the project’s [internal quality record](QUALITY.md). It carries no manufacturer endorsement or independent certification. Retain separate baselines and obtain authorization before any [hardware checks](VALIDATION-v1.0.0.md).
