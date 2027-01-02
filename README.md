# ADAM Controller

**v4.2.6 candidate for a maintenance release** preserves the completed, private v4.2.5 release candidate,
repairs one Windows upgrade boundary and bounds a native Preview cold start
found during release qualification.
The immutable `v4.2.5` tag points to
`7ebdac4dd2fa2a5dea9b6104b3f92583859e526a`; its verified private drafts and
signed, notarized and stapled Mac previews stay unchanged and unpublished. A
fresh Windows Sandbox install passed, but a separate upgrade from the public
v3.9.1 release failed exact payload comparison because old installer-owned
runtime files remained under `_internal/`. Those outcomes are retained as a
distinct **PASS** and **FAIL** rather than being averaged into one result.

v4.2.6 adds an exact, architecture-specific cleanup only when the registered
predecessor is public v3.9.1. The reviewed manifests contain 27 x64 paths and
26 ARM64 paths: obsolete NumPy 2.5.5 metadata and licences, the old
architecture-specific OpenBLAS payload and, on x64 only,
`api-ms-win-crt-private-l1-1-0.dll`. Registration, install root, uninstaller,
architecture, predecessor manifest and every target hash must all agree before
anything is removed. A linked, damaged, missing or altered target fails before
the first deletion. There is no wildcard cleanup. User-created
`adam_controller.yaml` and `recorder.html` exports, Demo choice and unrelated
preferences are outside the removal manifest and must remain byte-for-byte
unchanged.

Exact software parent `e0a821a1ce47ca24029c6ee6273963fa67860fbf` passed its
six-platform matrix, both Windows installer acceptance jobs and
fresh hash-bound Windows Sandbox checks for clean install, public v3.9.1 and
private v4.2.5 upgrades, repair, preservation, uninstall and fail-before-delete
rejection. Its isolated source qualification ran a 1,800-test inventory: 1,759
executed with no failure, error or unexpected success and 41 independently
reviewed tool-dependent skips; exact-head hosted Windows ran all 1,800 with no
skip. It also passed 500 popup selections across five scales, 250,000 Demo
steps, 32-peer Studio stress and an uninterrupted 7,200-second interface run.
Earlier harness failures,
an Intel runner-image TLS block and non-qualifying Sandbox attempts remain
recorded separately in the qualification sheet. Reviewed final head `e8d98a0`
then passed exact-head run 53256416190 attempt 2. PR #248 landed as exact release
commit `0756008`; exact-main run 53262461434 attempt 2 repeated all six
platforms, both installer builds, native ARM64 acceptance and standard-draft
staging. Immutable tag `v4.2.6`, protected run 53268139207 and independent
server-bound verification establish the complete 34-asset private draft and
both Accepted, stapled native records. The two bounded receipt-report steps
passed, but GitHub's supported metadata does not expose their exact Summary
text. Human inspection of the authenticated run Summary likewise showed no
job-summary cards, so that evidence channel remains **INCONCLUSIVE**. Physical
Intel macOS 15 acceptance and public download verification remain **NOT RUN**.

The [external-DSP semantic interchange](docs/EXTERNAL-DSP.md) is unchanged. In
the macOS 15 [SwiftUI preview](docs/NATIVE-MACOS.md), only a helper session that
has not returned a valid response receives a bounded 15-second startup
deadline; established requests retain five seconds. The existing PySide
application remains the supported fallback. Physical monitors, LAN, phone,
microphone, playback and acoustics remain **NOT RUN** for v4.2.6.

[Release notes](docs/releases/v4.2.6.md) ·
[External-DSP test plan](docs/TESTING.md#v420-external-dsp-interchange) ·
[Native test plan](docs/TESTING.md#v420-native-macos-preview) ·
[v4.2.6 procedure](docs/TESTING.md#v426-windows-upgrade-cleanup-and-native-cold-start) ·
[Qualification results](docs/VALIDATION-v4.2.6.csv) ·
[cleanup issue #246](https://github.com/fantuz/adamaudio-controller/issues/246) ·
[native cold-start issue #249](https://github.com/fantuz/adamaudio-controller/issues/249) ·
[native Windows ARM64 acceptance #250](https://github.com/fantuz/adamaudio-controller/issues/250) ·
[v4.2.6 release tracker #247](https://github.com/fantuz/adamaudio-controller/issues/247) ·
[retained v4.2.5 results](docs/VALIDATION-v4.2.5.csv) ·
[v4.2.5 release tracker #242](https://github.com/fantuz/adamaudio-controller/issues/242) ·
[v4.2.5 repair #241](https://github.com/fantuz/adamaudio-controller/issues/241) ·
[v4.2.4 release/repair tracker #239](https://github.com/fantuz/adamaudio-controller/issues/239) ·
[retained v4.2.3 tracker #237](https://github.com/fantuz/adamaudio-controller/issues/237) ·
[retained v4.2.2 tracker #235](https://github.com/fantuz/adamaudio-controller/issues/235) ·
[retained v4.2.1 tracker #231](https://github.com/fantuz/adamaudio-controller/issues/231) ·
[retained v4.2.0 tracker #228](https://github.com/fantuz/adamaudio-controller/issues/228)

The untagged v4.1.4 pre-release candidate was superseded when the completed
v4.2 work entered `main`; it was never published. Its runs and private draft
remain qualification evidence rather than being relabelled.

**[Validated in Windows x64 A7V Demo](docs/TESTING.md#v391-windows-demo-validation)** on 25 December 2026. The user confirmed normal operation with no visible flicker or Python crashes. [Physical A7V checks](docs/VALIDATION-v3.9.1-A7V.csv) remain **NOT RUN**.

### Try v4.2.6 without equipment

Enable **Demo mode** in Settings, save and check for the **DEMO** badge. Open Tools and use **F6** to move between search, categories and results. Type a search and press **Enter** to focus the first available match. Press **Enter** again to choose the highlighted action.

| Question | Try this |
| --- | --- |
| Is a Studio ready for a controlled test? | Open **Studio → Review**. Work through the anonymous target, topology, backup, calibration, project, route and qualification stages. Verify the stopped recovery copy, then export a redacted bundle. Hardware remains **NOT RUN**. |
| Did a proposed EQ help every seat? | In **Analysis & calibration → EQ & compare → Project**, choose [Guided EQ…](docs/EQ.md#guided-eq-from-a-saved-room-session), then **Example → Preview EQ…**. Use [Follow-up…](docs/EQ.md#check-an-independent-follow-up) to find a seat that got worse despite a better average. |
| Could moving my monitors help? | In [Room planner → Room review…](docs/PLACEMENT.md#review-the-main-speakers-and-decay), compare the starting layout with nearby positions at three seats. Switch to **Decay estimates → Example** for a simulated 420 ms decay. |
| How do I save an unfinished survey? | Under **Room survey → Capture**, choose [Keep draft…](docs/SURVEY.md#recover-a-survey-draft) before adding takes. **Recover draft…** restores the readings with sharing off. |
| What happens if phone timing jumps? | Run [Virtual phone → Clock jump](docs/VIRTUAL-PHONE.md). See how the controller withholds an inconsistent clock offset. |
| Is a network problem recurring? | Open **Diagnostics → Compare diagnostics → [History…](docs/DIAGNOSTIC-COMPARISON.md#chart-a-history-of-sessions) → Example**. Select Slot 2's median to chart its recovery. |
| Which room gets a command? | Try [Studio → Automation → Routes…](docs/STUDIO.md#rehearse-multi-room-routes) and choose **Example**. Compare the overlapping requests and inspect each pair's final state. |

The examples are synthetic. A prediction cannot establish the response of your speakers. Physical and acoustic validation remain separate.

### Earlier releases

**[v3.4.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v3.4.0)** added offline EQ recommendations, a frequency heatmap, network troubleshooting and phone recovery rehearsals. [A7V Demo validation on Windows x64](docs/TESTING.md#v340-demo-sign-off) · [Release notes](docs/releases/v3.4.0.md) · [Results](docs/VALIDATION-v3.4.0.csv)

<details><summary>Try the v3.4.0 examples</summary>

| Question | Try this |
| --- | --- |
| Would EQ help every seat? | In [Multi-position EQ](docs/EQ.md#understand-the-eq-recommendation), choose **Five positions · Conflict → Validate EQ…**. See why the decision is **No correction**. |
| Where does bass vary? | Open **Room survey → Listening area → Heatmap example…** with an empty survey. Select **100 Hz** and compare [the five positions](docs/SURVEY-MAP.md#explore-the-frequency-heatmap). |
| Why could a search miss a reachable monitor? | In **Tools → Diagnostics → Compare diagnostics**, choose **Example → Next steps**. [Review the evidence](docs/DIAGNOSTIC-COMPARISON.md#next-steps). |
| What happens if Wi-Fi drops? | In **Tools → Diagnostics → Virtual phone**, run [Retake after Wi-Fi outage](docs/VIRTUAL-PHONE.md). The expired attempt is rejected. One fresh take is delivered. |

These examples use generated data. No microphone, sound output or monitor connection is needed.

</details>

**[v3.3.1](https://github.com/fantuz/adamaudio-controller/releases/tag/v3.3.1)** fixes the clipped last option in the **Source** and **Profile** menus in [Multi-position EQ](docs/EQ.md#multi-position-eq) on Windows. Click either menu or focus it and press **F4**. [Release notes](docs/releases/v3.3.1.md) · [Verification](docs/TESTING.md#v331-verification)

[Validated in A7V Demo on Windows x64](docs/TESTING.md#v331-demo-sign-off) on 21 December 2026. The user confirmed that both menus displayed every option in full, with no visible flicker or Python crashes.

**[v3.3.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v3.3.0)** lets you test an EQ plan at a position it has never seen, replace a survey attempt without losing its history and compare saved diagnostics. Studio keeps verified backups and offers recovery to a separate file. You can also rehearse automation in Demo and navigate more dialogs by keyboard. [Release notes](docs/releases/v3.3.0.md) · [Verification](docs/TESTING.md#v330-verification)

To try all six examples, disconnect any live session, open **Settings**, select **Enable Demo mode** and choose **Save**. Check for the **DEMO** badge before you begin.

| Try it without equipment | Where to start |
| --- | --- |
| Compare two EQ strategies on omitted positions | [Multi-position EQ → Validate EQ](docs/EQ.md#validate-eq-at-held-out-positions) |
| Recover a clipped take and resume a task | [Room survey → Retakes → Take history](docs/SURVEY.md#keep-and-replace-attempts) |
| See why a direct read and discovery can disagree | [Diagnostics → Compare diagnostics](docs/DIAGNOSTIC-COMPARISON.md) |
| Inspect a previous workspace before opening a copy | [Studio → Studio backups…](docs/STUDIO.md#studio-backups) |
| Replay MIDI, OSC and Home Assistant events | [Automation → Automation rehearsal](docs/AUTOMATION.md#automation-rehearsal) |
| Jump to controls and inspect Workbench timing | [Desktop navigation and timing](docs/DESKTOP.md) |

**[v3.2.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v3.2.0)** adds [Discovery lab](docs/DISCOVERY-LAB.md), [Services & Security](docs/SERVICE-CHECKS.md), [Virtual phone](docs/VIRTUAL-PHONE.md) and [guided retakes and listening area comparisons](docs/SURVEY.md). In Tools, Page Up and Page Down move through results. Home and End jump to the first or last available result. [Release notes](docs/releases/v3.2.0.md) · [Verification](docs/TESTING.md#v320-verification)

**[Validated in A7V Demo on Windows x64](docs/TESTING.md#v320-demo-sign-off)** on 21 December 2026. The user reported normal operation with no visible flicker or Python crashes. [Test results](docs/VALIDATION-v3.2.0.csv) · [Deferred hardware checks](docs/VALIDATION-v3.2.0-A7V.csv)

To rehearse without equipment, enable Demo, disconnect any live session and open **Tools → Diagnostics**. For local HTTPS checks, open **Tools → Automation → Services & Security**. That tool also works with Demo off. **Room survey** accepts existing files. Reviewing them never starts a recording or applies EQ.

**[v3.1.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v3.1.0)** adds [LAN diagnostics and locked recovery](docs/LAN-DIAGNOSTICS.md), [timed visual checks](docs/QUALIFICATION.md), [rear-panel history](docs/NETWORK-HEALTH.md), [phone display confirmation](docs/CONNECTION-CHECKS.md) and [survey readiness](docs/SURVEY.md). [Release notes](docs/releases/v3.1.0.md) · [Results](docs/VALIDATION-v3.1.0.csv)

**Web clients now require [HTTPS](docs/HTTPS.md)**, including on loopback. Start a service to generate its own identity. Check trust under **TLS…** before connecting. Update automation URLs and regenerate Home Assistant packages.

**[v3.0.1](https://github.com/fantuz/adamaudio-controller/releases/tag/v3.0.1)** fixes clipped menus in Hardware qualification, low contrast in Connection checks and the white strip in Operation history. [Release notes](docs/releases/v3.0.1.md) · [Verification](docs/TESTING.md#v301-dialogs)

**[v3.0.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v3.0.0)** adds a [26-step hardware checklist](docs/QUALIFICATION.md), [private baselines and interrupted-operation review](docs/PAIR-RECOVERY.md), [network timing and panel changes](docs/NETWORK-HEALTH.md) and [connection checks without audio](docs/CONNECTION-CHECKS.md). [Release notes](docs/releases/v3.0.0.md) · [Bench record](https://github.com/fantuz/adamaudio-controller/issues/143)

An independent, open-source desktop remote for **one ADAM Audio A Series monitor or a stereo pair**. Ethernet carries control and diagnostics. Your audio interface supplies the sound over XLR or RCA.

**[v2.9.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.9.0)** adds [offline verification plans](docs/VERIFICATION-PLAN.md). Prepare a separate checklist for each slot, flag items for attention and export a text or JSON copy. Reviewing a plan never marks hardware as tested. [Release notes](docs/releases/v2.9.0.md) · [Verification record](docs/VALIDATION-v2.9.0.csv)

**[v2.8.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.8.0)** adds [offline firmware comparison](docs/INVENTORY-PREVIEW.md#compare-firmware-reports). Compare reports exported before and after an update, or check a saved report against your current readings. Each slot shows application and bootloader changes separately. [Release notes](docs/releases/v2.8.0.md) · [Verification record](docs/VALIDATION-v2.8.0.csv)

**Using A7Vs with Demo off?** Open **Tools → Calibration** for microphone measurements, phone surveys and REW comparison. See [A7V calibration with Demo off](docs/CALIBRATION.md#calibrate-an-a7v-with-demo-off) for prerequisites and the difference between analysis and applying speaker settings.

**[v2.7.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.7.0)** adds [firmware inventory and fault replay](docs/INVENTORY-PREVIEW.md). Compare two readings, see when they expire and save an anonymous JSON report. The inventory is read-only. [Release notes](docs/releases/v2.7.0.md) · [Verification record](docs/VALIDATION-v2.7.0.csv) · [Roadmap](docs/ROADMAP.md)

**[v2.6.2](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.6.2)** makes file names, folder lists and selected items readable on light desktops. It also fixes the text fields in **Rename response** and **Front LED brightness**. [Release notes](docs/releases/v2.6.2.md) · [Verification record](docs/VALIDATION-v2.6.2.csv) · [Roadmap](docs/ROADMAP.md)

The [v2.6.2 checks](docs/TESTING.md#v262-dialog-verification) passed on all six build targets. The Windows x64 upgrade from v2.6.1 preserved the project, survey and preferences and passed 391 tests against installed modules.

If a service shows **NOT STARTED**, [check the address and port](docs/AUTOMATION.md#check-the-status-address). The [phone recorder](docs/MOBILE.md#if-pairing-fails) pairs before microphone access and shows where a connection stopped. [Physical iPhone confirmation](https://github.com/fantuz/adamaudio-controller/issues/108) remains open.

**[v2.6.0](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.6.0)** added a [browser remote](docs/REMOTE.md) for Demo. Approve up to four browsers on the desktop, share a simulated stereo pair or Studio selection and check linked level, mute and Dim changes.

**v2.5.0** introduced four [MIDI banks](docs/MIDI.md), [Demo rules](docs/AUTOMATION.md#try-a-level-rule-in-demo), [OSC status updates](docs/OSC.md#watch-for-changes) and a [Home Assistant dashboard](docs/HOME_ASSISTANT.md).

The [v2.4.0 project library](docs/LIBRARY.md) keeps local versions of Studio projects, EQ and bass plans, surveys, presets and backups. Compare two versions, check calibration history and recover an earlier copy. Choose a private summary or a full portable archive.

**Local automation starts off.** HTTPS and OSC share read-only status on this computer. You can enable linked level steps, mute and Dim for a Demo pair. These services cannot change physical monitors. Home Assistant must share the controller's loopback interface.

## Project quality

**[v3.1.0 validated in A7V Demo on Windows x64](docs/TESTING.md#v310-demo-sign-off).** After upgrading from v3.0.1, the user confirmed normal operation with no visible flicker or Python crashes. The [results sheet](docs/VALIDATION-v3.1.0.csv) records 33 passes and 8 deferred checks. All [22 physical A7V checks](docs/VALIDATION-v3.1.0-A7V.csv) remain deferred.

**[v2.9.0 software checks passed](docs/TESTING.md#v290-verification-plans).** All 1,341 tests passed on each of six targets. The Windows x64 upgrade from v2.8.0 passed 459 installed tests. Desktop and CLI plans agreed on v2.8.0 exports. [Results](docs/VALIDATION-v2.9.0.csv) separate automated checks from physical testing.

**[v2.8.0 software checks passed](docs/TESTING.md#v280-firmware-comparison).** All 1,320 tests passed on each of six targets. The Windows x64 upgrade from v2.7.0 passed 438 installed tests. Desktop and CLI comparisons agreed on v2.7.0 exports. [Results](docs/VALIDATION-v2.8.0.csv) separate automated checks from physical testing.

**[v2.7.0 software checks passed](docs/TESTING.md#v270-inventory-verification).** All 1,295 tests passed on each of six targets. The isolated Windows x64 upgrade from v2.6.2 preserved the project and survey and passed 413 tests against installed modules. [Results](docs/VALIDATION-v2.7.0.csv) distinguish automated checks from human review and physical testing.

**[v2.6.0 software verification passed](docs/TESTING.md#published-v260-software-checks).** All 1,264 tests passed on each of the six build targets. The isolated Windows x64 upgrade from v2.5.0 passed 380 installed-package tests. [Results](docs/VALIDATION-v2.6.0.csv) cover 55 passes and ten deferred checks. Human review of the installed v2.6.0 app and physical tests remain pending.

**[v2.5.0 passed the A7V Demo check on Windows x64](docs/TESTING.md#installed-v250-demo-validation).** The user confirmed normal operation without visible flicker or Python crashes. The [results sheet](docs/VALIDATION-v2.5.0.csv) records 49 passes and eight deferred checks. Physical and acoustic testing remains deferred.

See the [v2.5.0 release tracker](https://github.com/fantuz/adamaudio-controller/issues/88) for the verification history and the separate [v2.4.0 results](docs/VALIDATION-v2.4.0.csv) and [library tracker](https://github.com/fantuz/adamaudio-controller/issues/83) for the earlier release.

**[v2.3.0 passed the A7V Demo check on Windows x64](docs/TESTING.md#installed-v230-demo-validation).** All six bass management tabs responded, and the user confirmed normal operation with no visible flicker or Python crashes. The [results sheet](docs/VALIDATION-v2.3.0.csv) records 35 passes and eight deferred checks.

All [34 release checks](https://github.com/fantuz/adamaudio-controller/issues/73) passed. Six native builds passed 1,137 tests each. The [Windows x64 upgrade](docs/TESTING.md#published-v230-windows-x64-upgrade) preserved the project, survey and Demo settings. All 144 installed tests passed. [Two intermittent Windows checks](https://github.com/fantuz/adamaudio-controller/issues/74) passed on retest and remain under investigation.

The bass planner uses a simplified acoustic model. Simulation cannot establish physical subwoofer compatibility or a measured improvement in your room. Real speakers, microphones and phones over Wi-Fi remain untested for this release.

The [quality standard](docs/QUALITY.md) defines how changes are tracked, tested and qualified. Qualification is internal to this project.

## Downloads

Choose a native build from the [latest GitHub release](https://github.com/fantuz/adamaudio-controller/releases/latest). The desktop app and standalone command line each run without a separate Python installation.

| System | Desktop app | Read-only CLI |
| --- | --- | --- |
| Windows x64 | [Installer](https://github.com/fantuz/adamaudio-controller/releases/latest/download/ADAM-Controller-windows-x86_64-setup.exe) | [adamctl ZIP](https://github.com/fantuz/adamaudio-controller/releases/latest/download/adamctl-windows-x86_64.zip) |
| Windows Arm64 | [Installer](https://github.com/fantuz/adamaudio-controller/releases/latest/download/ADAM-Controller-windows-arm64-setup.exe) | [adamctl ZIP](https://github.com/fantuz/adamaudio-controller/releases/latest/download/adamctl-windows-arm64.zip) |
| macOS Apple silicon | [App ZIP](https://github.com/fantuz/adamaudio-controller/releases/latest/download/ADAM-Controller-macos-arm64.zip) | [adamctl ZIP](https://github.com/fantuz/adamaudio-controller/releases/latest/download/adamctl-macos-arm64.zip) |
| macOS Intel | [App ZIP](https://github.com/fantuz/adamaudio-controller/releases/latest/download/ADAM-Controller-macos-x86_64.zip) | [adamctl ZIP](https://github.com/fantuz/adamaudio-controller/releases/latest/download/adamctl-macos-x86_64.zip) |
| Linux x64 | [tar.gz](https://github.com/fantuz/adamaudio-controller/releases/latest/download/ADAM-Controller-linux-x86_64.tar.gz) | [adamctl ZIP](https://github.com/fantuz/adamaudio-controller/releases/latest/download/adamctl-linux-x86_64.zip) |
| Linux Arm64 | [tar.gz](https://github.com/fantuz/adamaudio-controller/releases/latest/download/ADAM-Controller-linux-arm64.tar.gz) | [adamctl ZIP](https://github.com/fantuz/adamaudio-controller/releases/latest/download/adamctl-linux-arm64.zip) |

On Windows, run the installer. On macOS, extract the app and move it to Applications. The app is unnotarized. If blocked, [run from source](#run-from-source). On Linux, extract the archive and run `./"ADAM Controller"` inside the extracted folder. Linux builds target Ubuntu 24.04 and compatible distributions.

**v2.3.0 starts OFFLINE on a fresh profile.** [Demo is optional](https://github.com/fantuz/adamaudio-controller/issues/56). Choose **Connect monitors** to enter an address or start a search. Nothing connects or scans automatically.

### Optional Demo

- **Windows Setup** offers **Enable Demo mode with simulated monitors** on the **Startup mode** page. It starts unchecked on a new profile. Repair and upgrade use your latest choice. For unattended installs, use `/DEMO=1` or `/DEMO=0` to override it.
- **In the app**, open **Settings**, select **Enable Demo mode** and choose **Save**. From OFFLINE the pair appears immediately. Clear the option and save to return to OFFLINE. A live speaker session stays connected when you change this preference.
- **Standalone builds** use the same per-user setting. An old model choice alone does not turn Demo on. The app includes the simulator code and generates examples on demand. Setup installs no separate sample projects. Turning Demo off clears the temporary pair and its history, and preserves your own saved files and recovery records.

With **DEMO** visible, choose **Demo model** at the bottom left to switch between A4V, A44H, A7V, A77H and A8H. Confirm with **Switch model**. A new pair starts with fresh temporary history. The app remembers the last simulated model, initially A7V. To leave a live connection after enabling Demo, use **Connection → Demo model → Use simulated monitors**.

A 0.5 dB step or Mute changes the on-screen pair only. Open **Rear panel** to save, change and restore a simulated setting.

**Earlier hardware checks used two A7Vs, connected individually.** The right monitor passed all eight panel write, readback and restore checks. The final profile matched the original backup byte for byte. Visual checks confirmed the Identify flash, dimming, rear LEDs switching off and on, and the front LED changing colour and returning to normal. The left monitor confirmed live application firmware, serial matching and registration of all seven notification sources. Physical equipment tests for v2.0.0 are deferred.

The tests covered EQ and LEDs in UNR, plus delay and LEDs in Ext. Two GUI tests restored three LED settings together, first [from a file in UNR](docs/A7V-HARDWARE.md#multi-setting-restore-through-the-gui) and then [from automatic history in Ext](docs/A7V-HARDWARE.md#one-click-restore-after-the-firmware-update). Separate connections confirmed both results.

**v2.9.0 on two A7Vs.** [Separate Identify pulses and 0.5 dB trim checks](docs/A7V-HARDWARE.md#v290-paired-controls) passed, including a linked step and reversal. After a [Right-only LED brightness restore](docs/A7V-HARDWARE.md#v290-brightness-backup-and-restore), both profiles matched their backups. Equal brightness settings did not establish equal light output. Stereo preset recall and acoustic testing remain unverified. See the [verification guide](docs/TESTING.md).

Open [Tools, Channel and the selectors](docs/READINESS.md#controller-windows) in separate windows. Search Tools by name or category. Adjust one channel with the level and limits in view.

![Separate Identify and Channel buttons above the linked level slider](assets/controller-windows.png)

## Try the controller without hardware

In Demo, open **Tools → Diagnostics → Hardware qualification…**. Choose a case and monitor, then record **NOT RUN** with **Deferred** evidence. Open **History** to review the entry. **Tools → Automation → Connection checks…** shows service status without starting a listener. **Tools → Studio → Snapshot & recovery… → Operation history** shows any interrupted operations for the selected pair.

Enable Demo and open **Tools → Diagnostics → Verification plan… → Demo pair**. Mark a step **Reviewed** in Slot 1 and choose **Attention** for a step in Slot 2. **Hardware NOT RUN** remains visible. Export a copy before changing the inputs. With Demo off, open your own baseline inventory and add a follow-up if you have one.

### Compare firmware reports

In **Tools → Device & firmware info… → Inventory…**, export a Demo reading. Select **Compare… → Open before…** and load that file. The comparison uses the current inventory for **After**. Wait for a reading to expire and see the result change to **Unknown**. To work entirely from files, open **Tools → Diagnostics → Compare firmware reports…** with or without Demo enabled.

Enable **Demo** in Settings and select **A7V**. Open **Tools → Device & firmware info…**, select each monitor once, then choose **Inventory…**. Use **Replay faults → Next event** to follow missing and duplicate replies. **Back to readings** returns to the original pair. This exercise uses simulated devices and needs no audio.

### Try browser control

Enable **Demo** in Settings and select **A7V**. Open **Tools → Browser remote… → Start**. Open the browser, request pairing and grant **Control** to the matching number on the **Browsers** tab. Press **−** once, wait for **Confirmed**, then press **+** to restore both simulated trims. Choose **Stop all** when finished.

The remote starts off. This computer can use loopback. A phone or tablet needs [trusted HTTPS on a private network](docs/REMOTE.md#pair-a-browser). The browser cannot control physical monitors. The [phone recorder](docs/MOBILE.md) has its own permissions and pairing process.

Enable Demo and select A7V. Open **Tools → Local automation… → Demo rules…**. Preview the first rule, choose **Arm rules** and press **+** once in the controller. The right trim crosses −8 dB and the rule cuts both trims by 0.5 dB. Closing the rules window disarms it. The server can stay off.

With Demo enabled, open **Tools → Project library… → Example**. Select **Desk bass** and compare the 80 Hz and 100 Hz revisions. See [the walkthrough](docs/LIBRARY.md#try-a-two-version-comparison) for linked surveys, archives and recovery.

Open **Tools → Bass management…**. Start in **2.0** with the pair alone, then try **2.2**. Set **Room map** to 80 Hz. Move the listening position by 20 cm and compare the five readings. In **Optimisation**, choose **Balanced listening area** and **Find layouts**. Review the worst seat before adopting a candidate in the draft. Nothing is sent to a device.

![Simulated bass at 145 Hz with two virtual subwoofers and five listening positions](assets/bass-map-230.png)

Keep named alternatives in **Compare & export** or run `adamctl bass --example 2.2 --optimise --move --output room.html`. The [guide](docs/BASS.md) explains how to use separate REW traces or compare a [Guided survey](docs/SURVEY-MAP.md).

With Demo enabled, open **Tools → Room survey…**. Choose **Simulate take** to check one microphone response, then **Next missing** for the other side. Try **Guided** at the seat and **20 cm left** before and after a simulated change. Use **Review** to compare them. For a complete example run `adamctl survey --example --mode Roaming --output walk.json` and open that file in Room survey. These steps keep pairing and playback off.

For recording later, use a [trusted HTTPS connection or a mono WAV](docs/MOBILE.md). Local pairing uses a separate capture-only service that starts on request. The browser needs a trusted certificate for the selected private address. There is no audio over the monitor LAN port.

![Simulated 1 kHz changes across five positions with the left monitor selected](assets/survey-220.png)

In **Demo**, open **Tools → Studio • rooms and groups → Studio projects… → Calibration → Calibrate pair…**. The three-seat example recommends reducing Left by 1.0 dB. It predicts a worst gap of 0.50 dB. Choose **Measurements → Example follow-up** and return to **Review** to compare the separate simulated result of 0.40 dB.

![Three bands across three listening positions](assets/balance-210.png)

**Rehearse cut** checks the change on a copy. **Add scenes** keeps existing cues and settings. Choose **Save as…** to retain the [calibration history](docs/PROJECTS.md#calibrate-a-pair-in-an-existing-project) in a new file. Use the [calibration guide](docs/BALANCE.md) for REW imports, repeat measurements, mic correction and [interactive exports](docs/BALANCE-REPORT.md). The standalone command is `adamctl balance --example-after --output review.html`.

## Single-position matching

In **DEMO**, open **Tools → Studio • rooms and groups… → Stereo match…**. The A7V reference has Left 1.50 dB louder. The plan reduces Left by 1.5 dB and predicts a zero gap. **Test interruption** checks recovery on a private copy. Then choose **Back to review → Rehearse** to check both planned levels and restore the starting point.

![A single A7V pair with a 1.50 dB measured gap and a Left-only cut](assets/match-200.png)

**Export JSON…** saves a report without personal labels. **Save project…** includes the whole Demo Studio, histories and two scenes. Only **Apply to Studio…** changes the selected Demo pair, after confirmation. Use **Undo for pair** to revert it. Opening Match stops Studio Lab and Automation. Live stereo recall and live group writes stay disabled.

Try `adamctl match --json` or `adamctl match --interrupt --json` with the standalone CLI. The [walkthrough](docs/MATCH.md) covers external traces, saved room sessions and comparing a prediction with a follow-up measurement.

## Keyboard and offline checks

In **Demo**, press **F1** to see your shortcuts. Press **Esc**, then **Ctrl+L** (**⌘L** on macOS) and use the arrow keys for 0.5 dB steps. In **Tools → Checks & recovery…**, choose **Run self-test**. Review eleven simulated checks or export a JSON report. The same checks are available with `adamctl self-test --json`.

![Offline self-test showing the five monitor profiles, subwoofer boundaries, scene recovery and stereo matching](assets/checks-190.png)

**Installation** checks the Windows or Linux desktop files. See the [recovery steps](docs/READINESS.md) for checking a folder with the standalone CLI and restoring damaged application files.

## Rehearse a scene

In **DEMO**, open **Tools → Studio • rooms and groups…**, choose **Group · Main and desk**, then click **Studio projects… → Example**. Preview the Evening scene. The two selected pairs drop by 3 dB in the example. The A7Vs in Secondary studio stay unchanged.

![Preview showing a three-decibel reduction on two selected Demo pairs](assets/scenes-180.png)

On **Timeline**, choose **Start from zero** for a ten-second rehearsal. Use **A/B comparison** to compare the two scenes in either order and restore your starting point. **Save as…** keeps a portable copy. Opening a project always leaves the timeline stopped. The [Studio projects guide](docs/PROJECTS.md) explains how to transfer a reviewed scene to the local Demo Studio. These controls cannot change physical speakers.

## Calibration workbench

Open **Tools → Calibration workbench…**. Click **Review pair** on the default microphone example. The corrected simulated pair has a 1.50 dB gap. The workbench suggests reducing Left by 1.5 dB. **Room example** adds impulse data for early arrivals. Try the same room from a terminal with `adamctl stereo-review --demo --json`.

![Stereo review with a 1.50 dB difference and three simulated bass peaks](assets/stereo-170.png)

Under **Recall rehearsal**, run **Stop after Left**. The app checks a temporary backup and compares each side after simulated recovery. The [workbench guide](docs/CALIBRATION.md) covers all seven exercises. It uses files and simulations only. Live stereo recall remains disabled.

## Studio for rooms and groups

Open **Tools → Studio • rooms and groups…** while in Demo. Select **Group · Main and desk** and click **− 0.5 dB**. In **Speakers**, the A7Vs in Main studio and the A4Vs at Editing desk change together. The other A7Vs in Secondary studio keep their levels. Return to **Control** and click **+ 0.5 dB** to restore the original levels. Follow the [Studio guide](docs/STUDIO.md) to try all six features.

![Studio showing group membership, per-channel trim, simulated lab links and firmware evidence](assets/studio-160.png)

Studio saves changes locally. Its group controls cannot reach real speakers. The main window's single-pair tools remain available when Studio closes.

## Single-pair automation

| Goal | Start here |
| --- | --- |
| Read the controller from a script | **Tools → Local automation… → Start → Copy token**. Run the [Python status example](docs/AUTOMATION.md#python-example). |
| Try an OSC message | Check **Enable OSC** before starting. Use the [OSC example](docs/OSC.md#python-3-status-check). |
| Build a Home Assistant dashboard | Choose **Export Home Assistant…** and **Export dashboard…**. Configure the [eleven entities](docs/HOME_ASSISTANT.md) using the separate token. |
| Follow changes over OSC | Subscribe with [`/adam/watch`](docs/OSC.md#watch-for-changes) from a local socket for up to 60 seconds. |
| Test MIDI before connecting a device | In the [mapping editor](docs/MIDI.md), load **Example** in a bank, choose a row and open **Sequence…**. |
| Map buttons or a relative dial | **Tools → MIDI & controllers → Mapping editor… → Example**. Select a mapping and choose **Test message**. No device is required. |

![Local automation window with HTTP and OSC enabled in read-only mode](assets/automation-150.png)

## Six offline workflows from v1.4.0

See the [walkthroughs](docs/OFFLINE.md) and [Windows Demo validation](https://github.com/fantuz/adamaudio-controller/issues/8).

| Goal | Start here |
| --- | --- |
| Check whether a 0.5 dB step is repeatable | **Tools → Analysis & calibration → Live meter → [Repeats…](docs/MEASUREMENTS.md#repeated-step-checks)**. Try the simulated USB mic and compare it with gain drift. |
| Find EQ cuts shared by several seats | **Analysis & calibration → EQ & compare → Project → [Multi-position EQ…](docs/EQ.md#multi-position-eq)**. Try the conflicting example and inspect each position. |
| Review stereo settings and firmware | **Tools → [Stereo health…](docs/OFFLINE.md#stereo-health)**. Filter the example to settings that need review or open your own presets. |
| Compare subwoofer placements | **Analysis & calibration → Room planner → Include sub → [Optimise sub…](docs/PLACEMENT.md#rank-subwoofer-alignments)**. Compare the predicted response for each seat. |
| Repeat a network failure | **Tools → Virtual speaker lab → [Scenarios…](docs/LAB.md#run-fault-scenarios)** or run `adamctl scenarios`. All traffic stays on loopback. |
| Recover a partial stereo operation | **Tools → Stereo presets → [Simulate interruption after Left](docs/PRESETS.md#recover-after-restarting-the-app)**. Restart Demo to review the backup before restoring. |

### Other offline tools

| Goal | Start here |
| --- | --- |
| Compare saved configurations | **Tools → [Profiles and firmware audit…](docs/AUDIT.md) → ADAM Control profiles**. Switch between Flat and Manual. Check left and right delay differences in the example. |
| See what changed across an update | In the same window, open **Firmware before / after**. Review the example settings, firmware components and capabilities. **Export report…** saves a redacted comparison. |
| Investigate slow commands | **Dashboard → Timing…**. Try several half-steps, filter by **Step** and lower the warning threshold. |
| Review a suggested EQ cut | **Tools → Analysis & calibration → [Room measurements](docs/MEASUREMENTS.md)**. Simulate Left twice and choose **Review EQ…**. **[EQ & compare](docs/EQ.md) → Mic file** applies a calibration file to a separate curve. |
| Record a controller session | **Tools → [Record and replay…](docs/LAB.md#record-and-replay)**. Record a few Demo actions, stop and use **Play in lab** to reproduce the settings on read-only virtual monitors. |
| Inspect simulated subwoofer filters | **Explorer → Demo · Sub10 PRO example → Read device → [Bass management](docs/SUBWOOFERS.md)**. Compare the high-pass and low-pass settings and see which reads failed. |
| Keep level and mute within reach | **Tools → Compact view**. Choose **Full view** to return. **Tools → Appearance & keys** controls window pinning, light or dark controller surface, larger controls, local stereo labels, colours and four in-app shortcuts. |
| Compare a mixing and listening setup | **Tools → [Stereo presets…](docs/PRESETS.md)**. Save the pair, duplicate the draft, edit each side and rehearse an interrupted recall. Live pairs allow read-only capture and comparison. Recall is limited to Demo. |
| Review multiple measurements | **Tools → Analysis & calibration → Room measurements**. Use **Session** for full archives, recovery and printable reports. Use **Analysis…** to check [repeatability, stereo balance and A7V EQ estimates](docs/MEASUREMENTS.md). |
| Plan a seat or subwoofer move | **Tools → Analysis & calibration → [Room planner](docs/PLACEMENT.md)**. Pin a reference, change the geometry and compare predicted low frequencies in silence. |
| Reproduce a slow or missing reply | **Tools → [Virtual speaker lab…](docs/LAB.md) → Connect lab**. The **LAB** badge identifies local simulated endpoints. The lab binds only to 127.0.0.1 and never advertises on your LAN. |
| See what the controller actually read | Open **Dashboard**. Review changes and timing alongside the controller, then export a redacted JSON snapshot. |

![Compact light controller with larger controls](assets/compact-120.png)

Labels belong to the left and right slots. They never rename speakers or change routing. The light setting affects the controller surface. Tool windows keep their dark appearance. **Settings** still manages global hotkeys, volume limits, feedback and system integration.

### Session dashboard

![Session activity and verified changes in Demo](assets/dash-130.png)

**Dashboard** uses completed requests. Opening it adds no device queries. The elapsed time starts when you select a pair. **Last verified** refers to the latest channel readback. A failed request flags stale data. Open **Rear panel** or **Tools → Device & firmware info…** for additional time-stamped readings. Live device inspection locks control. Temperature appears only when a readable temperature sensor is reported. Check [firmware guidance](#check-for-a-firmware-update) for official update instructions.

**Median** covers the last 120 controller actions or all actions so far in a shorter session. Each interval runs from dispatch through the return of the result, including worker time and verification. Audio latency is outside this measurement. A dash means there are no samples yet. Positive medians below a tenth of a millisecond appear as `<0.1 ms`. The JSON export keeps the unrounded numeric durations in milliseconds as `last_ms` and `median_ms`.

The counters track control-session UDP timeouts and identity retries. Discovery and standalone Explorer scans are excluded from the action count and timing. The log retains the latest 100 changes in memory and clears on a new connection. JSON excludes addresses, serials, custom names and raw error text.

**Timing…** plots the last 120 actions in order. Filter by action to keep frequent polls separate from button presses. Hover over a point to see the command and duration. P95 and P99 use nearest rank. Jitter is the average absolute difference between neighboring durations in the selected group. Failed operations count toward the statistics. **Warn at** starts at 250 ms and changes the warning in both windows. The plot below uses synthetic samples and an 80 ms threshold.

![Step timings with slow responses and one failed action](assets/timing-130.png)

**Export JSON…** includes the trace, threshold and per-action statistics under `timing`. For a playable timeline of settings, choose **[Record…](docs/LAB.md#record-and-replay)** before starting the exercise.

## Plan EQ and check the result

Open **Tools → Analysis & calibration → EQ & compare**. Select **Example** to preview a silent, simulated project. The gold line is the baseline, violet is the target and green is the prediction. Switch to **Before / after** for an independent second response.

![EQ preview with a simulated three-filter plan](assets/eq.png)

**Import…** accepts Room EQ Wizard (REW) text and the controller’s room JSON or CSV files. **Add room takes** copies the current measurements and position averages. Compare two takes, save a project or export a printable report. See [EQ planning and REW exchange](docs/EQ.md) for the complete workflow and supported formats.

**Suggestions only.** The planner uses up to six cut-only peaking filters for external DSP. It sends no settings to the speakers. The four A Series room adaptation controls remain available separately under **Rear panel**.

## Measure your room

Open **Tools → Analysis & calibration**. In **Live meter**, click **Start demo**, wait one second and save A. Tick **−0.5 dB**, wait one more second and save B. Inspect the level difference, FFT or third-octave spectrum. Click **Stop**. No sound is played.

![Silent demonstration of a half-decibel change](assets/meter.png)

In **Room measurements**, simulate Left, Right and Both separately. Compare positions or voicing tags, inspect the impulse and decay, then export the results to CSV or JSON. The graphs below show a generated room.

![Simulated left, right and combined frequency responses](assets/room.png)

**Using a real microphone** requires selecting a device and clicking **Start mic**. Basic USB and built-in mics can help compare relative levels. SPL estimates require a known external reference. Each live sweep requires a selected stereo output and confirmation. Turn the interface down and disable microphone monitoring first. Both timing cues play through the left speaker, even for Right. **Stop** or **Esc** interrupts audio. See the [measurement guide](docs/MEASUREMENTS.md) before using real audio.

## Device and firmware information

Open **Tools → Device & firmware info…** and select the monitor. Check its hardware and OCA revisions, voicing, input, power, mute and Ext trim. Serial numbers are masked and addresses hidden by default. **Copy redacted summary** omits identifiers and local notes. A live read locks control until you enable it again.

Choose **[Inventory…](docs/INVENTORY-PREVIEW.md)** to review both slots using the readings already collected in this window. Select each monitor once to populate its column. The inventory clears version values after a failed refresh or 60 seconds. **Explorer → Firmware → Inventory…** shows one device, including read-only Sub PRO profiles. A fresh A7V application reading can show a comparison with the local package or a dated reference. Choose **Update guide** for the official check. A match does not guarantee the latest firmware. In Demo, **Replay faults** steps through duplicate, missing and late replies without contacting a device.

![Device information for a simulated A7V](assets/device-info.png)

**Application firmware** is the build date and time reported by the A7V. **Firmware ID** is the corresponding hexadecimal identifier. Explorer and `adamctl inspect` include both fields. The device supplies no time zone. An unavailable reading stays unknown, even if a cached version or a manual note exists.

The open-source controller version, installed ADAM Control app version (detected on Windows), application firmware and bootloader are separate. The app never flashes firmware. [What the monitors reported](docs/A7V-HARDWARE.md#application-firmware-and-speaker-positions).

### Check for a firmware update

1. Open **Explorer → Read device → Firmware**. On a connected A7V, **Tools → Device & firmware info** shows the comparison too. The app compares a validated A7V application build with the A Series entry in the locally installed ADAM Control package when available. An older build gets an update reminder. A match only describes that package.
2. Use **Get ADAM Control** to visit [The Collective](https://downloads.adam-audio.com/home) for the official Windows or macOS utility. The vendor's [change log](https://www.adam-audio.com/en/adam-control-version-change-log/) lists releases. This controller never sends the device identity online or checks a server in the background.
3. **Mute the audio source upstream** and close this controller. Use wired Ethernet. In ADAM Control, select the correct device and check [Global Settings](https://www.adam-audio.com/content/uploads/2026/10/adam-audio-sub8-pro-sub10-pro-subwoofer-user-manual-english.pdf#page=7) for a firmware offer. Keep power and Ethernet connected throughout the update.
4. Close ADAM Control and read the device again. Verify voicing and level before unmuting. ADAM Control can switch an A Series monitor to Ext, which bypasses the rear Level knob.

The offline check reads only the short identifiers in `resources/firmware/index.json` under the default Windows installation or, if present, the macOS app resources. With no usable local index, it labels a dated reference from ADAM Control 1.0.2 (16 December 2026). The A Series package ID was `0x12BEC6C0` and the Sub PRO package was `1.0.3`. Only the A7V application query has been verified. Other models show the relevant package separately from any reported components. Bootloader, hardware revision, saved notes and software versions cannot establish installed application firmware. Only ADAM Control can confirm an applicable update.

## Speaker layout and calibration

Open **Tools → Speaker layout & calibration**. Demo includes simulated profiles. With a live connection the controller looks for the selected system in ADAM Control's local `system-state-internal.json`. On Windows this is under `%APPDATA%\com.adam-audio.adam-control\system-configuration`. **Open JSON…** lets you choose a schema 2 file on any platform. Files are read locally. The app never edits the manufacturer's configuration or connects to an address from it.

![Left and Right with two simulated ADAM Control profiles](assets/layout.png)

- **Positions.** At connection, local assignments take priority over the active ADAM Control system. The controller compares live serials. It labels a single matched monitor and reorders a pair only when both match. Otherwise it keeps the entered order. Check the serials before enabling control. To bypass matching, clear the matching checkbox in **Connection**. **Swap L / R** also clears it.
- **Remember a layout.** Select the imported positions, the connected pair's order, the reversed order or a side for a single monitor. **Save and reconnect** stores serial hashes in local preferences and reconnects read-only. To follow the active ADAM Control system again, clear the saved assignments here. Loading a file alone never saves a mapping.
- **Preview a delay.** Select Flat or Manual, then **Preview delay…** on a matching speaker. Compare the draft with a fresh reading in **Rear panel**. Only values from 0 to 10 ms in exact 0.1 ms steps are supported. **Apply…** requires Ext, enabled control and confirmation. [Automatic backups](#configuration-history) and verified readback apply. Gain is shown for reference. The manual filter bank, SoundID and bass management remain in ADAM Control.

![Demo preview of a 1.2 ms delay on Left](assets/import-delay.png)

The layout panel shows how many [AES70 subscriptions](https://docs.deuso.de/AES70-OCC/Control%20Classes/OcaSubscriptionManager.html) each connection accepted. The desktop app listens for voicing, input, filter, mute, gain, delay and sleep changes. Each event prompts a fresh read when the relevant view is idle. Regular polling covers lost or unsupported events and other settings such as LEDs. A notification never issues a setting change.

## Rear panel and profiles

Open **Rear panel** and select a monitor. **Reported** refreshes every 1.25 seconds. **Preview** shows your edits. You can inspect values and save backups while connected read-only. To edit, close the panel, choose **Enable control** in the main window and reopen the panel.

![A7V rear panel with reported values and an editable preview](assets/panel.png)

| Voicing | Editable controls |
| --- | --- |
| Pure or UNR | Bass, Desk, Presence and Treble in verified discrete EQ steps |
| Ext | Delay from 0 to 10 ms in 0.1 ms steps |
| All three | Front brightness from 0 to 255, rear LEDs and alternate front LED colours. Zero brightness may hide status warnings. |

1. **Back up…** saves the selected monitor’s eight reported settings in a checksummed JSON profile. Save a separate file for each speaker. The source voicing is recorded for reference. Backups require a matching model. A8H left and right variants share the A8H profile. Existing A7V files remain compatible.
2. **Restore…** previews the differences. Review the speaker, values and skipped settings. **Apply…** asks for confirmation, writes only compatible changes and checks the monitor’s reply. **Revert** discards a preview. If a physical setting changes during editing, revert and review the fresh readings.
3. To restore skipped controls, mute the source, choose the appropriate voicing separately and reopen the profile. **Ext bypasses the rear level knob.** Profiles leave voicing, input, level, mute, sleep and proprietary calibration filters untouched.

For a worked example, see [Restore three LED settings together](docs/TESTING.md#restore-three-led-settings-together). The preview shows how many values will change. Loading a file alone never writes to the monitor.

## Configuration history

**Rear panel → History…** lists the selected monitor's latest 100 snapshots. The app saves the eight panel readings before each edit, file restore, history restore or shared brightness change. It backs up all affected monitors before changing shared brightness. If the backup fails, the write is blocked. Successful readback adds a verified entry.

![Demo history comparing three changed LED settings with a backup](assets/history.png)

1. Finish or revert pending edits. Open **History…** and compare **Reported** with **Selected**. Polling pauses during review. In read-only mode you can use **Save snapshot** to keep the last reading and **Export profile…** to save a portable JSON file.
2. With control enabled, check the monitor and highlighted differences. Lower the source level first. **Restore selected writes immediately in one click.** The app checks identity, voicing and the current settings again, saves a backup, writes only changed values and checks all eight readings. Incompatible changes block the entire history restore.
3. If interrupted, refresh before retrying. A sequence of network commands can stop partway through. The **Before restore** entry preserves the previous settings. History excludes level, mute, input, power and proprietary filters. Voicing is saved for reference only.

History stays on this computer in the app's local data folder (`%LOCALAPPDATA%\ADAM Controller\history.sqlite3` on Windows). The database keeps existing A7V serial hashes. Other models use a hash of the model and serial together. It is unencrypted and entries do not expire automatically. Export important profiles separately. Demo uses a temporary database.

## Explore one monitor without enabling control

Open **Explorer** for a read-only AES70 snapshot. Demo includes synthetic sensor data. Explorer reports are for diagnostics and cannot be restored as profiles.

### Network device support

| Hardware | Available in v3.0.0 | Hardware evidence |
| --- | --- | --- |
| A7V | Existing UDP controls, rear panel, backup, restore and application firmware readback | [Two A7Vs](docs/A7V-HARDWARE.md) including limited paired checks on v2.9.0 |
| A4V, A44H, A77H, A8H including left and right variants | Experimental UDP controls, rear panel, backup, restore and read-only diagnostics | Simulated replies only |
| Sub8 PRO, Sub10 PRO | Read-only inspection over AES70/TCP, including advertised settings and components | Simulated TCP replies only |
| Missing, unrecognized or conflicting model | Basic device information only | No model-specific requests |

ADAM documents the [A Series](https://www.adam-audio.com/en/a-series/) and specifies AES70/TCP for [Sub8 PRO](https://www.adam-audio.com/en/subwoofers/sub8-pro/) and [Sub10 PRO](https://www.adam-audio.com/en/subwoofers/sub10-pro/). Original Sub8, Sub10 MK2 and USB S Control devices have no profile here. Discovery names are editable. Only the manufacturer and model description select a profile. Control connections also require a serial number. A device that only supplies a friendly name can no longer enter control mode.

**Experimental A Series controls.** Use **Connection** to control a monitor or pair over UDP. Level, Dim, individual trims, mute, sleep, input, voicing, Identify, EQ, delay and LED controls use the candidate A Series mappings. On A4V, A44H, A77H and A8H the app checks class, version, role, current value and limits for the relevant settings before writing. If a mapping differs, the operation stops. A linked operation checks both monitors before its first write. The app pins each reported model and serial for the session, including during recovery. Only A7V uses vendor firmware queries and event subscriptions. Other models refresh by polling.

**Synthetic coverage has limits.** Simulated devices reproduce expected replies. Real firmware may use different roles, ranges, step sizes or meanings. Keep the source muted for initial checks. If a setting is refused, inspect the role and class in Explorer and follow the [new model verification guide](docs/TESTING.md#optional-hardware-validation-for-a-new-model).

**Subwoofers and TCP.** Select either Sub PRO example in **Explorer**, choose **Read device** and open [Bass management](docs/SUBWOOFERS.md). Explorer uses advertised object numbers and exact [AES70 classes](https://docs.deuso.de/AES70-OCC/Control%20Classes.html). Supported filter objects can report frequency, passband, shape, order and enabled state alongside gain, delay, mute and polarity. A matching frequency does not establish crossover routing. Raw switch values retain their reported scale. All Sub PRO and TCP sessions are read-only.

![Read-only bass management in the simulated Sub10 PRO](assets/bass-130.png)

1. Connect the device to the same LAN as the computer. Leave other control apps closed. You can inspect one device directly from Demo.
2. Select **Find devices**. Choose the advertised endpoint. For manual entry use `192.0.2.10:49494` for UDP or `tcp://192.0.2.20:40001` for TCP. These are examples. Use the device's actual advertised port. TCP requires an explicit port.
3. Select **Read device**. Check the LAN address and transport at the top right. Repeat the read to refresh the snapshot.
4. Use **Export JSON** to save a local report. By default it omits the address, serial, name, object roles and raw reply bytes. The optional identifying-data checkbox includes those fields and the first 64 parameter bytes per response. Review the report before sharing. The app never uploads it.

| Tab | What to look for |
| --- | --- |
| Overview | Identity, component versions and reported settings. A7V adds application build ID, Ext gain, input, sleep, mute, voicing and EQ. The last trim command and readback require the same connected channel and serial in this session. |
| Objects | Reported object numbers, parent blocks, roles, class IDs and versions. Unknown vendor classes keep their numeric IDs. |
| Sensors | Advertised sensors, reading status, metering method and decoded values when available. A meter in dB does not establish sound pressure at your seat. |
| Requests | Each getter, OCA method ID, result and round-trip time. Select a row for more detail. A timeout means no reply arrived in time. Unsupported and undecoded replies are shown separately. |
| Firmware | Package source, application comparison when available, official links and [update instructions](#check-for-a-firmware-update). |

The explorer pauses normal polling and blocks controller actions while open. Reading a snapshot with a live pair connected leaves control locked until you explicitly enable it again. No change of voicing, wake command or test signal is needed. The median round-trip time covers successfully decoded queries. It excludes timeouts and is unrelated to audio latency.

The reader checks the model before asking for A7V-specific controls. It requests the [root block](https://docs.deuso.de/AES70-OCC/Control%20Classes/OcaBlock.html) membership recursively and falls back to individual blocks. If the device does not return a usable list, direct replies are still useful. An empty sensor list cannot prove that a monitor lacks a particular internal sensor. The decoder recognizes 20 standard sensor classes and leaves unknown classes uninterpreted. Each snapshot is capped at 180 getter requests, 512 listed objects and a 14-second time budget plus any in-flight request. Cancel preserves partial results.

## Connect one monitor or a pair

1. Plug each monitor into a separate LAN port on a router or Ethernet switch. Your computer can connect to the same LAN by Ethernet or Wi-Fi. No Internet connection is needed. If you have one cable run to the desk, put a powered switch at the desk and run a short cable to each monitor. A passive RJ45 Y cable cannot turn one switch port into two.
2. Keep the analog audio cables connected. Turn your source down, close other monitor controllers and leave both speakers powered on.
3. Choose **Connect monitors** and **Find monitors on this network**. For a single speaker, check **Control one monitor only** and choose its address. A single A7V can connect directly to a computer over link-local Ethernet. For a pair select the left and right monitors. You can also type each IPv4 address, optionally followed by its UDP port, e.g. `192.0.2.10:49494`. Discovery uses the advertised port.
4. Choose **Connect read-only**. Check the model and serial numbers in the **Enable control** confirmation. The app requires a hardware model description. After enabling, use **ID** to blink the front LED if supported. This works on A7V in UNR without a gain change. If the channels are reversed, use **Connection → Swap L / R** and reconnect.
5. For level and Dim, all connected monitors must be awake in **Ext** voicing and report supported level data. **Ext bypasses the rear level knobs.** Reduce your source level before changing voicing, input, wake or mute state. Start with a small downward step and verify the result.

[ADAM's networking instructions](https://support.adam-audio.com/hc/en-gb/articles/9189460690962-How-many-A-Series-speakers-can-I-connect-and-control-at-the-same-time-and-is-a-Dolby-Atmos-or-other-immersive-setup-possible) and [rear knob behavior](https://support.adam-audio.com/hc/en-gb/articles/9190225289490-Why-do-my-A-Series-loudspeakers-have-a-different-level-in-Backplate-mode-compared-to-Manual-or-Sonarworks-mode).

### Windows first search

Choose **Find monitors** in Connection or **Find devices** in Explorer. Windows may ask about network access during the three-second search. Choose according to your network and local policy. Only allow access on a network you trust. The app and installer leave firewall rules unchanged.

If the search finds nothing and the app initially saw no matching rule, you can leave the dialog open for up to 30 seconds. A new matching inbound UDP allow rule triggers **one fresh search**. The app checks the executable path, active profiles and mDNS port. Other network restrictions can still prevent discovery.

You can start another search manually. Editing an address or closing the dialog cancels the wait. If there is a matching block rule or policy information is unavailable, the app skips automatic retry. Review access with your network administrator or try entering the IPv4 address directly. An installed copy, a moved portable copy and the standalone CLI can have separate [Windows application rules](https://learn.microsoft.com/en-us/windows/security/operating-system-security/windows-firewall/rules#applications-rules). The CLI keeps its requested search duration.

## Controls

Connection, Rear panel, Explorer and Tools stay visually steady during ordinary monitor commands. If a command is still running, the app can hold one navigation request and open the panel when the command succeeds. Mute and Lock take priority, and a failed command cancels the request. The brief white [ID pulse](#how-the-white-flash-works) is intentional.

| Control | Behavior |
| --- | --- |
| Level | Adjusts each speaker's Ext trim by the same amount. The readout follows the louder channel. The fader commits on release. Wheel, buttons and arrows move 0.5 dB. |
| Limit | Defaults to 0 dB. Settings allows −20 through +6 dB. Only limits level commands issued here. Changing the setting alone sends no level command. |
| Feedback | Front LED pulses default to on. The computer's optional system beep defaults to off. Change either in Settings. |
| Channels | Choose **Channel…** on a stereo card (**•••** in v2.0.0) for ±0.5 dB balance trim, mute or solo. Solo mutes only the opposite speaker. Open that speaker's channel to unmute it. |
| Reference | **Tools → Remember current level** stores the master trim for this connection. Recall keeps the current stereo offset and asks before a live change. |
| Brightness | **Tools → Front LED brightness** reads the current values and asks for one value from 1 to 255 for all connected monitors. The app checks the role, class and bounds, then verifies the change. |
| Dim | Choose 0.5 to 20 dB in Settings. Default 12 dB, limited by the quieter channel's −20 dB floor. Restore is available while the original state remains valid. |
| Mute and Sleep | Apply to all connected monitors. Sleep is standby, so mains power must remain on for Wake. |
| Input and voicing | Select XLR or RCA and Pure, UNR or Ext on all connected monitors. Mixed settings have no shared selection. |
| Tray | Access common commands from the tray menu. Enable close-to-tray in Settings where supported. |
| Windows session | Optionally sleep on lock and wake on unlock while the controller is running and enabled. |
| In-app keys | Defaults are minus and plus for level, M for mute and D for Dim. Change them under **Tools → Appearance & keys**. |
| Optional global keys | Ctrl+Shift+F9/F10 adjust level, F11 with the same modifiers toggles mute, F12 toggles Dim. Select F1–F4 or F5–F8 in Settings if needed. |

On Windows, hotkeys use RegisterHotKey. On macOS and Linux, optional global shortcuts use pynput. macOS may require Accessibility permission. Wayland users can use the in-app keys. Settings and the last pair of addresses are stored in local Qt preferences. The app includes no telemetry.

### MIDI, USB encoders and Stream Deck

Use the [mapping editor](docs/MIDI.md) to prepare a layout offline, import or export a JSON file, and check each simulated message before applying a layout to an input. This editor is also available in builds without RtMidi.

![MIDI Learn with a simulated controller](assets/midi.png)

1. In Demo, open **Tools → MIDI & controllers**. Scan for inputs, choose one and connect. Choose **Learn** for an action, then press a MIDI note or momentary CC button. CC values of 64–127 count as a press and 0–63 release it.
2. For **Level dial**, select the relative CC format matching your controller, then learn one tick. Supported up/down pairs are 1/127, 65/63 and 1/65. Use a relative encoder with acceleration disabled. An absolute fader can send these same numbers and is unsuitable for this mode.
3. Close the dialog to try the controls. Each accepted tick requests one 0.5 dB step with the normal level limit, verification and LED feedback. Check both directions in Demo. Level and Dim require Ext. **Mute the source before switching to Ext**, which bypasses the physical Level knob.
4. The app stores mappings locally per input name. Switching monitors or leaving Demo disconnects MIDI. Reconnect explicitly for each new session. Use **Clear** to remove a mapping.

For a keyboard-programmable knob or **Stream Deck**, enable global shortcuts in Settings. Pick a group and assign the four displayed keystrokes to counterclockwise, clockwise, press and a separate Dim button in your device software. Use single hotkey actions. This integration uses keyboard events and leaves system media-volume keys alone.

Windows ARM64 supports offline editing and keyboard shortcuts. Physical MIDI input requires RtMidi. Other desktop packages include RtMidi. When running from source, install the optional backend with `python -m pip install python-rtmidi==1.5.8`. Physical MIDI hardware and Stream Deck mappings still need testing.

### How the white flash works

The controller checks the destination model and serial again before each channel write, including recovery attempts and Identify flashes. It checks the gain acknowledgement and readback, then confirms the final connected state and serial numbers. If a speaker changes, reconnect and verify the channel assignments before enabling control again. A stereo operation can still complete on just one side.

Each successful 0.5 dB button, keyboard or wheel step triggers one Identify request per affected monitor. Moving the fader sends one change on release. An individual trim flashes only that channel. The on-screen indicators also pulse in Demo. The queue holds up to six pending steps. Opposite ticks can cancel and very fast pulses can appear merged.

The monitor clears its one-byte Identify flag itself. No brightness toggle or scheduled reset is needed. Blocked steps, polls, Dim and failed gain checks produce no automatic flash. A lost LED acknowledgement shows a warning and never causes a gain retry. The flash confirms reported trim. Actual SPL depends on the source, room and listening position.

### Compare, analyse and calibrate

- **Tools → Compare snapshots** opens exported reports offline. Compare left and right or check a monitor against a baseline. **Explorer → Compare** loads the current snapshot as B. Serial matching requires two reports with serials.
- **Tools → Analysis & calibration → Listening position** accepts measured SPL and distances. Measure one speaker at a time with the same signal and calibrated meter. Suggested gain changes only attenuate the louder channel. Absolute delay targets assume 343 m/s, equal electronic latency and a maximum of 10 ms. No settings are applied.
- **Stereo WAV** analyses up to 20 seconds or two million frames of 8-, 16-, 24- or 32-bit integer PCM. It reports per-channel RMS and sample peaks in dBFS, full-scale samples and channel differences. It works offline without recording or playing sound.

![Listening position calculator with example measurements](assets/calibration.png)

### Read-only command line

For the separate loopback simulator, run `adamctl lab A7V A7V --seconds 60`. See the [lab guide](docs/LAB.md) for model and fault options. The diagnostic commands below never write to speakers.

The standalone CLI includes a synthetic response in `examples/response.txt`. Run `adamctl plan examples/response.txt` for a silent preview. The [file commands](docs/EQ.md#command-line) work without LAN or audio devices.

Extract the [standalone CLI](#downloads). Inside the extracted folder, use `.\adamctl.exe` in PowerShell or `./adamctl` on macOS and Linux. From source, replace `adamctl` with `python -m adamcontroller.cli`. Substitute your monitor’s IP address below.

```sh
adamctl discover --seconds 5
adamctl models
adamctl inspect tcp://192.0.2.20:40001
adamctl inspect 192.0.2.10 --json > baseline.json
adamctl panel 192.0.2.10 --seconds 60
adamctl inspect 192.0.2.10 --json > current.json
adamctl diff baseline.json current.json --json
```

For [firmware inventory exports](docs/INVENTORY-PREVIEW.md#compare-firmware-reports) from the desktop, use the separate offline command below. It compares slots in the supplied order. Check the monitor order yourself because serials are excluded. Exit status 0 means comparison completed, including changed or unknown values. Invalid input or a failed save returns 2.

```sh
adamctl inventory-diff before.json after.json
adamctl inventory-diff before.json after.json --json --save comparison.json
```

Create an [offline verification plan](docs/VERIFICATION-PLAN.md) with a generated pair or saved inventories. The CLI starts with all review steps pending. It never changes a speaker.

```sh
adamctl verification-plan --example
adamctl verification-plan before.json --after after.json --json --save plan.json
```

`models` lists supported profiles offline. Discovery lists addresses and ports. TCP results have a `tcp://` prefix in text or a `"transport": "tcp"` field in JSON. Unmarked addresses use UDP. Inspection redacts names, addresses, serials, roles and raw replies. Diff runs offline and compares advertised values by object number and class. Exit code 0 means success, 1 means no candidates, no readable A7V controls or no usable preview inventory, and 2 indicates a usage or I/O error. No command opens a remote-control server.

`panel` watches voicing, input, EQ and raw gain on one verified A Series monitor for 1–300 seconds. It samples roughly every 350 ms and discards readings spanning a voicing change. Add `--json` for timestamped changes and final differences. **Mute the source before moving physical controls.** Our A7V UNR knob sweep left raw gain unchanged. LAN readings cannot establish the knob’s position or acoustic SPL.

### Limitations

- The fader is monitor trim. It cannot fade to silence. Use Mute or your interface for that. The level limit cannot protect against a loud input, other controllers, state changes or firmware behavior.
- UDP changes to two independent devices cannot be atomic. The app checks acknowledgements and reads back settings. After a partial gain failure it attempts to undo confirmed increases. Panel changes have no automatic rollback. If interrupted, read the monitor again and compare with the saved profile before restoring any differences. Check both channels before resuming playback. Loss of communication locks control. A verified pair with incomplete status may offer a one-time Wake or Mute.
- The app never automatically restores levels on quit or reconnect. Moving the fader, changing input or voicing, sleeping, disconnecting, losing contact or an external level change can discard Dim's restore point. Note your original calibration before trying this build.
- If discovery fails, check for isolated Wi-Fi clients and try manual addresses. Connection browses `_oca._udp.local.` over mDNS. Explorer and CLI discovery also browse `_oca._tcp.local.`. Use a trusted LAN. Discovery never connects to candidates automatically.
- Use the official [ADAM Control](https://downloads.adam-audio.com/adam-audio/series/a7v) app for full calibration, SoundID profiles and firmware updates. The Explorer's component 0 identifies the bootloader. See [version and update checks](docs/A7V-HARDWARE.md#version-and-update-checks) before interpreting it as a speaker firmware revision.

## Run from source

Python 3.12 is the build target. Start in this repository.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

**macOS and Linux**

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

For a local build with the virtual environment activated, use the commands below on the target operating system. See the [workflow](.github/workflows/build.yml) for Linux prerequisites.

```sh
python -m pip install -r packaging/requirements-build.txt
python -m unittest discover -s tests -v
python build.py --smoke-test
python packaging/portable_cli.py
```

The desktop and CLI archives are in `dist/`. The test suite and startup smoke tests run offline.

## Credits and license

MIT for this project's code. See [LICENSE](LICENSE) and the [bundled library notices](packaging/licenses/NOTICE.txt). ADAM Audio and A7V are names of their respective owner. This project has no vendor affiliation.

The network implementation draws on public protocol observations in [PAControl](https://github.com/dmach/pacontrol), [irudoy's StreamDock plugins](https://github.com/irudoy/sd-plugins), [Home Assistant ADAM Audio Control](https://github.com/Perhan35/hass-adam-audio-control) and [MiraBox A7V](https://github.com/GhencianTimotei/mirabox-adam-audio). Thanks to the authors for documenting these controls.
