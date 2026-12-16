# ADAM Controller

An independent, open-source desktop remote for a **single ADAM Audio A7V or a stereo pair**. Control the monitors over the local network while your audio interface continues to feed XLR or RCA. Built with Python and Qt for Windows, macOS and Linux.

**v0.3.0** adds verified step feedback, single-monitor operation, per-channel controls, snapshot comparison, a read-only CLI and offline calibration tools.

**Experimental hardware support.** On one physical A7V we verified discovery, identity, diagnostics and two Identify commands. A listener confirmed the second white flash. Gain and other checked settings stayed unchanged. Gain changes, other settings writes and stereo operation were tested with simulated devices and local UDP replies. Keep a physical volume control within reach. This app is independent of ADAM Audio.

![ADAM Controller in demo mode](assets/preview.png)

## Try it

The [build workflow](https://github.com/fantuz/adamaudio-controller/actions/workflows/build.yml) creates portable desktop archives. Open a successful run and download the artifact for your platform. GitHub requires sign-in to download workflow artifacts. Extract the outer artifact, then the archive inside.

- **Windows x64** — Extract the whole folder. Run `ADAM Controller.exe` with its `_internal` folder alongside it.
- **macOS** — Use the appropriate Apple silicon or Intel archive. The app is not notarized. If your system blocks it, use the source instructions below.
- **Linux x64** — Extract the tarball and run `./"ADAM Controller"` inside the extracted folder. The build targets Ubuntu 24.04 and similar distributions with compatible Qt and glibc dependencies.

The app opens in **Demo** every time. Try dragging the fader, turning the mouse wheel over it or pressing Dim twice. The simulated left speaker starts 0.5 dB below the right one. Both move together and keep that difference.

## Explore one monitor without enabling control

Version 0.2.0 adds the **AES70 explorer**. Open **Explorer** from the main window. In Demo the example data is synthetic, including the example sensors. No hardware is needed to try the panel.

![Read-only AES70 explorer with simulated objects](assets/explorer.png)

1. Connect a powered A7V to the same LAN as the computer. Leave other control apps closed. You can inspect just one monitor without setting up a stereo pair.
2. Select **Find monitors**. Choose a discovered endpoint, or replace the contents of the address field with the monitor's IPv4 address. Add a port if needed, for example `192.0.2.10:49494`.
3. Select **Read monitor**. Check that the top right shows **LAN** and the intended address. A scan is a snapshot. Repeat the read to check for changes or select the other speaker to inspect it separately.
4. Use **Export JSON** to save a local report. By default it omits the address, serial, name, object roles and raw reply bytes. The optional identifying-data checkbox includes those fields and the first 64 parameter bytes per response. Review the report before sharing. The app never uploads it.

| Tab | What to look for |
| --- | --- |
| Overview | Identity, firmware components if supported, current Ext gain, input, sleep, mute, voicing and EQ switch positions. The last trim command and immediate readback are available only for the same connected channel and serial in this session. |
| Objects | Reported object numbers, parent blocks, roles, class IDs and versions. Unknown vendor classes keep their numeric IDs. |
| Sensors | Advertised sensors, reading status, metering method and decoded values when available. A meter in dB does not establish sound pressure at your seat. |
| Requests | Each getter, OCA method ID, result and round-trip time. Select a row for more detail. A timeout means no reply arrived in time. Unsupported and undecoded replies are shown separately. |

The explorer pauses normal polling and blocks controller actions while open. Reading a snapshot with a live pair connected leaves control locked until you explicitly enable it again. No change of voicing, wake command or test signal is needed. The median round-trip time covers successfully decoded queries. It excludes timeouts and is unrelated to audio latency.

The reader checks the model before asking for A7V-specific controls. It requests the [root block](https://docs.deuso.de/AES70-OCC/Control%20Classes/OcaBlock.html) membership recursively and falls back to individual blocks. If the device does not return a usable list, direct replies are still useful. An empty sensor list cannot prove that a monitor lacks a particular internal sensor. The decoder recognizes 20 standard sensor classes and leaves unknown classes uninterpreted. Each snapshot is capped at 180 getter requests, 512 listed objects and a 14-second time budget plus any in-flight request. Cancel preserves partial results.

## Connect one monitor or a pair

1. Plug each A7V into a separate LAN port on a router or Ethernet switch. Your computer can connect to the same LAN by Ethernet or Wi-Fi. No Internet connection is needed. If you have one cable run to the desk, put a powered switch at the desk and run a short cable to each monitor. A passive RJ45 Y cable cannot turn one switch port into two.
2. Keep the analog audio cables connected. Turn your source down, close other monitor controllers and leave both speakers powered on.
3. Choose **Connect monitors** and **Find monitors on this network**. For a single speaker, check **Control one monitor only** and choose its address. A single A7V can connect directly to a computer over link-local Ethernet. For a pair select the left and right monitors. You can also type each IPv4 address, optionally followed by its UDP port, e.g. `192.0.2.10:49494`. Discovery uses the advertised port.
4. Choose **Connect read-only**. Check the model and serial numbers in the **Enable control** confirmation. The app checks the hardware model when available, even if the network name starts with ASeries. After enabling, use **ID** to blink the front LED. This works in UNR without a gain change. If the channels are reversed, use **Connection → Swap L / R** and reconnect.
5. For level and Dim, all connected monitors must be awake in **Ext** voicing and report supported level data. **Ext bypasses the rear level knobs.** Reduce your source level before changing voicing, input, wake or mute state. Start with a small downward step and verify the result.

[ADAM's networking instructions](https://support.adam-audio.com/hc/en-gb/articles/9189460690962-How-many-A-Series-speakers-can-I-connect-and-control-at-the-same-time-and-is-a-Dolby-Atmos-or-other-immersive-setup-possible) and [rear knob behavior](https://support.adam-audio.com/hc/en-gb/articles/9190225289490-Why-do-my-A-Series-loudspeakers-have-a-different-level-in-Backplate-mode-compared-to-Manual-or-Sonarworks-mode).

## Controls

| Control | Behavior |
| --- | --- |
| Level | Adjusts each speaker's Ext trim by the same amount. The readout follows the louder channel. The fader commits on release. Wheel, buttons and arrows move 0.5 dB. |
| Limit | Defaults to 0 dB. Settings allows −20 through +6 dB. Only limits level commands issued here. Changing the setting alone sends no level command. |
| Feedback | Front LED pulses default to on. The computer's optional system beep defaults to off. Change either in Settings. |
| Channels | Open **•••** on a stereo card for ±0.5 dB balance trim, mute or solo. Solo mutes only the opposite speaker. Use its channel menu to unmute it explicitly. |
| Reference | **Tools → Remember current level** stores the master trim for this connection. Recall keeps the current stereo offset and asks before a live change. |
| Brightness | **Tools → Front LED brightness** reads the current values and asks for one value from 1 to 255 for all connected monitors. The app checks the role, class and bounds, then verifies the change. |
| Dim | Choose 0.5 to 20 dB in Settings. Default 12 dB, limited by the quieter channel's −20 dB floor. Restore is available while the original state remains valid. |
| Mute and Sleep | Apply to all connected monitors. Sleep is standby, so mains power must remain on for Wake. |
| Input and voicing | Select XLR or RCA and Pure, UNR or Ext on all connected monitors. Mixed settings have no shared selection. |
| Tray | Access common commands from the tray menu. Enable close-to-tray in Settings where supported. |
| Windows session | Optionally sleep on lock and wake on unlock while the controller is running and enabled. |
| In-app keys | Minus and plus adjust level, M toggles mute and D toggles Dim. |
| Optional global keys | Ctrl+Shift+F9/F10 adjust level, F11 with the same modifiers toggles mute, F12 toggles Dim. Map a programmable USB dial to those keys. |

On Windows, hotkeys use RegisterHotKey. On macOS and Linux, optional global shortcuts use pynput. macOS may require Accessibility permission. Wayland users can use the in-app keys. Settings and the last pair of addresses are stored in local Qt preferences. The app includes no telemetry.

### How the white flash works

The controller checks the gain acknowledgement and readback, then confirms the final connected state and serial numbers. Each successful 0.5 dB button, keyboard or wheel step triggers one Identify request per affected monitor. Moving the fader sends one change on release. An individual trim flashes only that channel. The on-screen indicators also pulse in Demo. The queue holds up to six pending steps. Opposite ticks can cancel and very fast pulses can appear merged.

The monitor clears its one-byte Identify flag itself. No brightness toggle or scheduled reset is needed. Blocked steps, polls, Dim and failed gain checks produce no automatic flash. A lost LED acknowledgement shows a warning and never causes a gain retry. The flash confirms reported trim. Actual SPL depends on the source, room and listening position.

### Compare, analyse and calibrate

- **Tools → Compare snapshots** opens exported reports offline. Compare left and right or check a monitor against a baseline. **Explorer → Compare** loads the current snapshot as B. Serial matching requires two reports with serials.
- **Tools → Analysis & calibration → Listening position** accepts measured SPL and distances. Measure one speaker at a time with the same signal and calibrated meter. Suggested gain changes only attenuate the louder channel. Absolute delay targets assume 343 m/s, equal electronic latency and a maximum of 10 ms. No settings are applied.
- **Stereo WAV** analyses up to 20 seconds or two million frames of 8-, 16-, 24- or 32-bit integer PCM. It reports per-channel RMS and sample peaks in dBFS, full-scale samples and channel differences. It works offline without recording or playing sound.

![Listening position calculator with example measurements](assets/calibration.png)

### Read-only command line

Windows and Linux packages include `adamctl` beside the desktop executable. Use `.\adamctl.exe` in PowerShell or `./adamctl` on Linux from the extracted app folder. From source on any platform, including macOS, replace `adamctl` with `python -m adamcontroller.cli` after installing the requirements.

```sh
adamctl discover --seconds 5
adamctl inspect 192.0.2.10 --json > baseline.json
adamctl inspect 192.0.2.10 --json > current.json
adamctl diff baseline.json current.json --json
```

Discovery lists network addresses and ports. Inspection redacts names, addresses, serials, roles and raw replies. Diff runs offline. Exit code 0 means success, 1 means no candidates or no readable A7V controls and 2 indicates a usage or I/O error. No command opens a remote-control server.

### Limitations

- The fader is monitor trim. It cannot fade to silence. Use Mute or your interface for that. The level limit cannot protect against a loud input, other controllers, state changes or firmware behavior.
- UDP changes to two independent devices cannot be atomic. If an operation fails, verify both channels before resuming playback. The app checks acknowledgements and reads back settings. It attempts to undo confirmed increases after a partial failure. Loss of communication locks control. A verified pair with incomplete status may offer a one-time Wake or Mute.
- The app never automatically restores levels on quit or reconnect. Moving the fader, changing input or voicing, sleeping, disconnecting, losing contact or an external level change can discard Dim's restore point. Note your original calibration before trying this build.
- If discovery fails, allow local network access, check for isolated Wi-Fi clients and try manual addresses. The service is `_oca._udp.local.` over mDNS. The control protocol is AES70/OCA over unicast UDP. Use a trusted LAN.
- The official [ADAM Control](https://downloads.adam-audio.com/adam-audio/series/a7v) app is still needed for full calibration, SoundID profiles and firmware updates.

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
```

The resulting archive is in `dist/`. The test suite and startup smoke test do not discover or operate real speakers.

## Credits and license

MIT for this project's code. See [LICENSE](LICENSE) and the [bundled library notices](packaging/licenses/NOTICE.txt). ADAM Audio and A7V are names of their respective owner. This project has no vendor affiliation.

The network implementation draws on public protocol observations in [PAControl](https://github.com/dmach/pacontrol), [irudoy's StreamDock plugins](https://github.com/irudoy/sd-plugins), [Home Assistant ADAM Audio Control](https://github.com/Perhan35/hass-adam-audio-control) and [MiraBox A7V](https://github.com/GhencianTimotei/mirabox-adam-audio). Thanks to the authors for documenting these controls.
