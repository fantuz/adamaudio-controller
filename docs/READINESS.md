# Keyboard access, self-test and recovery

## Try the keyboard in Demo

In v2.2.0, [Demo is optional](../README.md#optional-demo). Open **Settings → Enable Demo mode → Save** first. If already connected, use **Connection → Use simulated monitors** to switch. When Demo is off, **Checks & recovery** still offers **Installation**. Enable Demo for the synthetic self-test.

Check that **DEMO** appears in the main window. **F1** opens the shortcut guide with your current assignments. Press **Esc** to return to the controller. Use **Tools → Appearance & keys…** to change the level, mute and Dim shortcuts.

![Controller shortcut guide with the default assignments on Windows](../assets/keys-190.png)

- Press **Ctrl+L** on Windows or Linux, or **⌘L** on macOS, to focus the available level slider. One left or right arrow press changes level by 0.5 dB. On a pair the louder channel sets the displayed value. Both channels move together.
- Use **Tab** and **Shift+Tab** to visit enabled controls in either direction. **Space** presses a focused button. In **Tools**, use **↓** or **↑** to focus a command and **Enter** to choose it. **Esc** closes the window.
- The level description includes dB, the applicable range or the reason the slider is unavailable. Channel controls include the local name and the corresponding channel information. Repeated readings leave unchanged labels alone. The focus outline works in both themes.
- Shortcuts apply to the current mode. With physical controls enabled a shortcut can change the monitors. A level adjustment cancels Dim restore. The existing editing, Ext and ceiling checks still apply.

The response plot redraws its cursor and values over a saved background. Resizing, a scale change or new traces cause a fresh drawing. Above 4,194,304 device pixels the plot draws directly. Pointer values come from the original response samples even if the graph uses fewer points. In **Projects → Timeline**, selecting a row to review keeps it selected while later cues run. The clock advances without replacing unchanged rows.

## Controller windows

These windows are available in v2.1.0. The older v2.0.0 download uses a Tools menu, an **ID** button, a **•••** channel menu and direct selection from drop-down lists.

**Find a tool.** Open **Tools…** in full or compact view. Type a name, or choose Studio, Calibration, Diagnostics, Automation or Controller. Search covers all five groups. Press **Ctrl+F** (**⌘F** on macOS) to return to search. The arrow keys skip unavailable commands. In a narrow window the categories collapse into a single searchable list.

![Tools window with search, categories and full-width commands](../assets/tools-window.png)

**Adjust one speaker.** In full view, choose **Channel…** below **Identify** on the Left or Right card. The window shows the selected side, current trim and limits. Each **−0.5 dB**, **+0.5 dB**, mute or solo command takes effect immediately. **Done** or **Esc** closes the window and keeps those changes. Solo mutes only the other speaker. Open that speaker's channel and press **Unmute channel** to hear it again.

![Left channel showing trim, mute and exactly which speaker Solo affects](../assets/channel-window.png)

**Review a choice first.** Open the current value beside **Demo model**, in **Rear panel**, or beside the replay timeline. The current value stays visible while you browse. Select a row and confirm with **Switch model**, **View monitor** or **Set speed**. With the keyboard, use arrows to select, **Enter** to focus the confirmation button and **Enter** again to confirm. **Cancel** or **Esc** keeps the previous value. Switching Demo model resets the simulated pair and its temporary history.

![Demo model window showing the current A7V and five choices](../assets/model-window.png)

## Run the eleven checks

Open **Tools → Checks & recovery… → Self-test** and choose **Run self-test**. A fresh simulation runs in the background. There is no discovery, playback, microphone access or write to your Studio. The test sends no commands to connected speakers. Choose **Export JSON…** and a new filename to keep the latest result.

![Offline results for the synthetic checks on Windows](../assets/checks-190.png)

| Cases | Pass condition |
| --- | --- |
| A4V, A44H, A7V, A77H, A8H | Each profile moves down and up one half-step, mutes, unmutes, dims, restores, rejects a raise above the ceiling and undoes the limit change. |
| Sub8 PRO and Sub10 PRO | Neither can become an active pair. Only A Series pairs appear as control targets. |
| Linked pairs | A blocked group raise leaves both histories unchanged. Two hundred alternating steps finish at the original levels with bounded undo. |
| Scene recall | A stale preview is rejected. A/B returns to its starting state without changing a second A7V pair. |
| Cue timing | Repeating a tick and catching up late execute two cues exactly once. |
| Stereo match | A generated 1.50 dB gap from 500 Hz to 2 kHz reads within 0.10 dB. Only Left receives a suggested 1.5 dB cut. |
| Studio review | Seven offline stages, the 22-check field/bench crosswalk and stopped independent recovery complete while hardware, acoustics, microphone, playback and phone stay NOT RUN. |

The self-test report includes the build version, operating system, architecture, UTC completion time, case results, elapsed milliseconds and untested scopes. Timings include scheduling and vary by computer. No time limit determines a pass. Failures omit private exception text. A failed check leaves later cases available. Repeat it, check the installation and include the failing case and version when reporting an issue.

## Check an installation

Open **Installation → Check installation** in a Windows or Linux desktop build. For a different local copy use **Choose folder…** and select the folder containing **installation.json**. Use the same app version as the installation. If the desktop cannot start, use a separate matching standalone CLI.

```text
adamctl self-test
adamctl self-test --json
adamctl verify-install
adamctl verify-install "PATH_TO_DESKTOP_FOLDER" --json
```

The desktop CLI defaults to its own folder. Supply the desktop folder explicitly when using the standalone CLI or running from source. The macOS application has no local inventory. Use release checksums and a clean copy for that package. The commands return 0 for success, 1 for a failed or unavailable check and 2 for invalid arguments.

| Result | Meaning and next step |
| --- | --- |
| ok | Listed files match their expected sizes and SHA-256 values. |
| damaged | One or more files are missing, changed or unreadable. Review the relative names and check access permissions. |
| unavailable | No applicable inventory was found. Confirm the selected folder and version. |
| invalid | The inventory failed validation or cannot be read safely. Check that the package is intact and the version matches. |

The check reads listed regular files only. It excludes extra files, the Windows uninstaller, Linux symbolic links, user settings, saved projects and history. The report lists affected relative paths. Review these before sharing a report. Local hashes detect accidental damage. Someone who can replace files could also replace the inventory.

### Restore application files

1. Save your work and close the app. Keep separate copies of important projects and backups. These checks cannot restore a speaker configuration.
2. Download the matching package and **SHA256SUMS** from the [official project release](https://github.com/fantuz/adamaudio-controller/releases/tag/v2.0.0). Compare the checksum before opening the download. On Windows run `Get-FileHash -Algorithm SHA256 .\ADAM-Controller-2.0.0-windows-x86_64-setup.exe` in the download directory. On Linux use `sha256sum`, or on macOS use `shasum -a 256`, with the downloaded filename.
3. For a Windows installation, rerun the same version of Setup into the same location. For a portable package, extract a fresh copy into a new directory. Avoid mixing versions. The checker never launches an installer or removes files.
4. Reopen in Demo. Repeat the file check where supported, then run the self-test. Check a copy of a saved project before resuming work.

## Evidence for v2.0.0

See the [current v2.0.0 matrix](COVERAGE.md) for results by model, platform and feature. The table below records the earlier v1.9.0 scope.

The [versioned results](VALIDATION-v1.9.0.csv) and [release tracker](https://github.com/fantuz/adamaudio-controller/issues/40) record outcomes. This matrix defines which evidence can be used for each claim.

| Target | Simulation | Installed software | Physical control | Acoustics | External integration |
| --- | --- | --- | --- | --- | --- |
| A7V | Half-steps, scenes, faults, calibration reference | Windows x64 Demo, bundled and standalone CLI | Deferred for this build | Deferred | Local loopback only |
| A4V, A44H, A77H, A8H | Per-model cases and fault scenarios | Windows x64 Demo and CLI | Experimental, deferred | Deferred | Simulated inputs |
| Sub8 PRO, Sub10 PRO | Read-only profiles and control exclusion | Windows x64 self-test | Read-only, deferred | Deferred | Deferred |
| Windows x64 | Native suite and four display scales | Clean install, upgrade, damage, repair, uninstall | Deferred | Deferred | Templates and local requests |
| Windows ARM64 | Native suite, packaged startup and CLI | Setup built, execution deferred | Deferred | Deferred | Simulations only |
| Linux x64 and ARM64 | Native suite, packaged startup, CLI and file check | Archive checks only | Deferred | Deferred | Simulations only |
| macOS Intel and Apple silicon | Native suite, packaged startup and standalone CLI | Archive checks only | Deferred | Deferred | Simulations only |

Visible flicker, screen reader speech, real MIDI and a running Home Assistant instance require separate observations. A passing local self-test covers the eleven examples above. Full release qualification follows the [project quality standard](QUALITY.md).
