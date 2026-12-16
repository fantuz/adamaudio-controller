# ADAM Controller

An independent, open-source desktop remote for a **stereo pair of ADAM Audio A7V monitors**. Control the monitors over the local network while your audio interface continues to feed XLR or RCA. Built with Python and Qt for Windows, macOS and Linux.

**Experimental hardware support.** Automated tests use simulated monitors and local UDP replies. Real A7V firmware has yet to be verified. Keep a physical volume control within reach. This app is independent of ADAM Audio.

![ADAM Controller in demo mode](assets/preview.png)

## Try it

The [build workflow](https://github.com/fantuz/adamaudio-controller/actions/workflows/build.yml) creates portable desktop archives. Open a successful run and download the artifact for your platform. GitHub requires sign-in to download workflow artifacts. Extract the outer artifact, then the archive inside.

- **Windows x64** — Extract the whole folder. Run `ADAM Controller.exe` with its `_internal` folder alongside it.
- **macOS** — Use the appropriate Apple silicon or Intel archive. The app is not notarized. If your system blocks it, use the source instructions below.
- **Linux x64** — Extract the tarball and run `./"ADAM Controller"` inside the extracted folder. The build targets Ubuntu 24.04 and similar distributions with compatible Qt and glibc dependencies.

The app opens in **Demo** every time. Try dragging the fader, turning the mouse wheel over it or pressing Dim twice. The simulated left speaker starts 0.5 dB below the right one. Both move together and keep that difference.

## Connect your pair

1. Plug each A7V into a separate LAN port on a router or Ethernet switch. Your computer can connect to the same LAN by Ethernet or Wi-Fi. No Internet connection is needed. If you have one cable run to the desk, put a powered switch at the desk and run a short cable to each monitor. A passive RJ45 Y cable cannot turn one switch port into two.
2. Keep the analog audio cables connected. Turn your source down, close other monitor controllers and leave both speakers powered on.
3. Choose **Connect monitors** and **Find monitors on this network**. Select the left and right addresses or type each IPv4 address, optionally followed by its UDP port, e.g. `192.0.2.10:49494`. Discovery uses the advertised port.
4. Choose **Connect read-only**. Check the model and serial numbers in the **Enable control** confirmation. After enabling, use each **ID** button to blink its LED. If the channels are reversed, use **Monitor pair → Swap L / R** and reconnect.
5. For level and Dim, both monitors must be awake in **Ext** voicing and report supported level data. **Ext bypasses the rear level knobs.** Reduce your source level before changing voicing, input, wake or mute state. Start with a small downward step and verify both channels.

[ADAM's networking instructions](https://support.adam-audio.com/hc/en-gb/articles/9189460690962-How-many-A-Series-speakers-can-I-connect-and-control-at-the-same-time-and-is-a-Dolby-Atmos-or-other-immersive-setup-possible) and [rear knob behavior](https://support.adam-audio.com/hc/en-gb/articles/9190225289490-Why-do-my-A-Series-loudspeakers-have-a-different-level-in-Backplate-mode-compared-to-Manual-or-Sonarworks-mode).

## Controls

| Control | Behavior |
| --- | --- |
| Level | Adjusts each speaker's Ext trim by the same amount. The readout follows the louder channel. The fader commits on release. Wheel, buttons and arrows move 0.5 dB. |
| Limit | Defaults to 0 dB. Settings allows −20 through +6 dB. Only limits level commands issued here. Changing the setting alone sends no level command. |
| Dim | Reduces both levels by up to 12 dB, limited by the quieter channel's −20 dB floor. Restore is available while the original state remains valid. |
| Mute and Sleep | Pair-wide controls. Sleep is standby, so mains power must remain on for Wake. |
| Input and voicing | Select XLR or RCA and Pure, UNR or Ext on both speakers. Mixed settings have no shared selection. |
| Tray | Access common commands from the tray menu. Enable close-to-tray in Settings where supported. |
| Windows session | Optionally sleep on lock and wake on unlock while the controller is running and enabled. |
| In-app keys | Minus and plus adjust level, M toggles mute and D toggles Dim. |
| Optional global keys | Ctrl+Shift+F9/F10 adjust level, F11 with the same modifiers toggles mute, F12 toggles Dim. Map a programmable USB dial to those keys. |

On Windows, hotkeys use RegisterHotKey. On macOS and Linux, optional global shortcuts use pynput. macOS may require Accessibility permission. Wayland users can use the in-app keys. Settings and the last pair of addresses are stored in local Qt preferences. The app includes no telemetry.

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
