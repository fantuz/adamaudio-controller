# Virtual speaker lab

The lab runs one or two synthetic ADAM Audio devices on your computer. A Series monitors exchange real OCP.1 packets over UDP. Sub8 PRO and Sub10 PRO expose example read-only settings over TCP. Both transports bind only to `127.0.0.1` on ports assigned by the operating system. Other local programs can use those ports while the lab is open. There is no LAN advertisement, speaker discovery, audio stream or firmware installation.

Use **Demo** to try the interface with in-memory values. Use **Virtual speaker lab** to test the network clients, readback, error handling and recovery. These fixtures exercise the project's compatibility assumptions. Hardware support still needs separate validation.

## Try a stereo pair

![Two local monitor profiles with independent reply and fault controls](../assets/lab-130.png)

1. Start in Demo and open **Tools → Virtual speaker lab…**.
2. Leave the default A7Vs or choose **A4V**, **A44H**, **A7V**, **A77H** or **A8H** independently on each side. Choose **Off** on one side for a single monitor.
3. Select **Connect lab**. The lab starts and attaches the monitors read-only. Leave its window open and check for **LAB** in the main window. Each monitor starts awake in Ext with XLR selected, mute off and trim at −9 dB.
4. Choose **Enable control** in the main window. Try a half-dB step, Mute, Dim or Identify. Watch the state, request counts and last write on each card. Identify returns to zero immediately. If LED feedback is enabled, one level change can also produce an Identify write.
5. With the lab still running, choose **Mute → On → Apply** under **Simulate a local change** on the right. Watch that channel update in the controller. An A7V supports change hints for subscribed settings. The other models refresh through polling.
6. Select **Stop lab** or close its window. The servers stop and an idle attached controller returns to Demo. If a request was still running, choose **Connection → Use simulated monitors** once it finishes.

Lab sessions use temporary configuration history and leave saved LAN addresses alone. Restarting assigns fresh serial numbers and ports. **Start only** runs the simulators without switching the main controller's connection.

## Record and replay

1. In Demo, choose **Tools → Record and replay…** or **Dashboard → Record…**. Select **Start recording**. The window stays open while you use the controller.
2. Try **−**, **Mute**, a step in the other direction and **Unmute**. Open **Rear panel** for a verified panel reading. Return to the recorder, select **Stop recording** and **Save…**. Saving is optional. Closing the dialog stops recording and keeps the take in memory until you replace it or quit.
3. Drag the timeline or choose **Previous** and **Next** to inspect a frame without opening sockets. **Open…** loads a saved recording for preview. Dashboard session summaries have a different format.
4. Choose a speed from 0.5× to 4× and press **Play in lab**. Pause to inspect a frame. Copy one of the displayed local addresses into **Explorer** and select **Read device**. The read-only peers remain available at the last frame until you stop replay or close the window.

![Recorded A7V settings at a selected Demo frame](../assets/replay-130.png)

Recordings store relative times, model order, action names and reported states. The first frame uses the last verified readings. Later frames follow channel readbacks, including changes observed by polling. Unchanged consecutive polls are skipped. Failed actions hold the previous frame. Unread panel settings and unavailable Ext trims stay absent. Panel and preset reads refresh panel values. Closing a connection or changing monitor identity stops capture. The limit is 600 frames or 30 minutes, whichever comes first.

The recorder omits serials, endpoint addresses, labels, audio, command arguments and raw replies. A saved file still reveals settings and timing. Replay accepts only the supported A Series models, known controls and validated values in a recording of at most 1 MiB. Files cannot supply a destination.

Playback reproduces the state timeline on fresh read-only lab peers, separate from the main connection. It never reissues the original commands. It cannot reproduce audible output, physical LED flashes, packet loss or exact network delays. Use the fault controls below for transport tests.

## Inspect a subwoofer

Choose **Sub8 PRO** or **Sub10 PRO** and select **Start only**. On its card select **Copy**, open **Explorer**, paste the entire `tcp://127.0.0.1:port` address and select **Read device**. Open [Bass management](SUBWOOFERS.md) to inspect the sample filters, gain, polarity, delay and mute. For a mixed setup, **Connect lab** attaches the A Series monitor and leaves the subwoofer available to Explorer. A subwoofer cannot receive control writes.

A lab snapshot follows the same network path as a hardware reading. Look for **Synthetic lab** under Model version. The numeric readings are examples. Use the address on the card directly, since **Find devices** searches for actual network advertisements.

## Reproduce failures

| Setting | What to try | Expected result |
| --- | --- | --- |
| Delay | Set 10 ms on the right and refresh. | The delay applies to each reply. Multiple getters add up. A high delay can exceed the client's deadline. |
| Timeout | Check it on a monitor and request a refresh. | Commands are ignored, including writes. Dropped requests increase. Clear the checkbox and reconnect. |
| Apply next write but lose its reply | Arm it on one monitor and change a setting. | The simulator applies exactly one write without replying to it. The checkbox clears. Read the state again before deciding what to do. The controller may attempt recovery for some paired operations. |
| Unavailable | Disable Input on a simulated A4V. | The object stops answering as a supported control. Restore **None** and reconnect to test recovery. |
| Change serial | Change the identity on an attached monitor. | Its address and settings stay the same. The old connection fails identity checks. Use **Connect lab** again. |
| Firmware example | Try Older, Reference, Newer and Missing on an A7V. Refresh device information after each change. | The simulated application reply changes or becomes unavailable. The comparison depends on the actual local ADAM Control package or dated fallback. Other models report sample components only. |

The **Delay** under **Reply behaviour** affects communication. **Delay** under **Simulate a local change** is the simulated monitor's DSP setting. Neither plays audio. **Clear faults** restores the reference firmware example and normal replies on both cards while keeping their settings and serials.

## Command line

Run the lab in one terminal and inspect the printed addresses in another. From source, replace `adamctl lab` with `python -m adamcontroller.lab` and other `adamctl` commands with `python -m adamcontroller.cli`.

```sh
adamctl lab
adamctl lab A4V A8H --seconds 120 --latency-ms 5
adamctl lab A7V "Sub10 PRO" --firmware older --json
adamctl lab A77H --unsupported brightness --seconds 60
```

Each command starts a separate session. **Ctrl+C** ends it early. With no model arguments, the lab starts two A7Vs. Options apply to both slots. Use `--offline` to ignore requests and `--lose-ack` to lose the first successful write response per monitor. `--json` prints an array of model names and addresses at startup. For scripting, supply `--seconds` to end the session automatically.

## Repeat the checks

```sh
python -m unittest discover -s tests -p "test_lab*.py" -v
```

The [network tests](../tests/test_lab.py) exercise all seven models, 100 linked gain changes across 25 fresh connections, control faults, serial replacement and firmware examples. The [desktop tests](../tests/test_labui.py) use isolated preferences and offscreen Qt to start a pair, enable control, change trim, stop the lab and return to Demo.
