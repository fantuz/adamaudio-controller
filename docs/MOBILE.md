# Room microphone on a phone

Use a phone to collect a relative measurement for the [room survey](SURVEY.md). The computer generates the stereo reference. The phone records one microphone and can send the take to the computer or save it as a WAV. The page cannot play the test, adjust levels or control a speaker.

**Experimental.** The recorder and transport have synthetic checks. Measurements on physical iPhones and Android devices, actual Wi-Fi conditions and microphone accuracy remain unverified. A repeatable result does not establish absolute SPL.

## Choose a connection

| Option | What you need | How the take travels |
| --- | --- | --- |
| Pair over Wi-Fi | A trusted network and an HTTPS certificate the phone accepts for the desktop's private IPv4 address | The phone sends one recording after you select **Send to desktop**. |
| Save a WAV | The standalone recorder on a trusted HTTPS site, or an independent mono PCM recorder | Transfer the WAV yourself and import it for the selected side and position. There is no pairing step. |

Use a browser with microphone access, AudioWorklet and a 44.1 or 48 kHz audio context. A plain HTTP address on another computer is unsuitable for microphone capture. See [browser microphone requirements](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia).

## Pair one browser

1. Open **Tools → Room survey… → Capture**. Select the measurement, side, position or zone and **Before** or **After**. Start with **Check**.
2. Open **Phone → List local IPs**. Select or enter the computer's private IPv4 address on the same trusted network as the phone. Keep the default HTTPS port 8767 unless it is busy. Loopback works only on the computer itself.
3. For a phone with an established certificate trust chain, supply the PEM **Certificate chain** and its matching, unencrypted PEM **Private key**. The leaf must include the exact IP address in its subject alternative names. Keep the key private on this computer. If both fields are empty the app generates a temporary self-signed certificate. It does not add any trusted roots. If the phone cannot verify the certificate, use the file workflow. Do not bypass browser warnings.
4. Select **Start pairing**. Scan the displayed QR code with the phone, open the page and tap **Pair with desktop**. Keep the code private. If a browser used the invitation already, stop the session and start a new one for another code.
5. Return to **Capture**. Check the task at the top of the phone page against the desktop. Choose **Refresh measurement** after changing the desktop selection. A changed task invalidates the previous upload ticket. Wait for the desktop analysis before advancing.

The listener runs for at most 20 minutes. Select **Phone → Stop** or close the survey as soon as you finish. Network isolation between Wi-Fi clients or a firewall can prevent pairing. Do not forward the port or expose the service on a public interface. The separate [automation service](AUTOMATION.md) stays on loopback.

## Record a take

Read the [audio routing precautions](MEASUREMENTS.md#run-a-live-sweep-when-ready) before any playback. Start with the interface turned down, keep headphones off and disable direct monitoring. Verify the output and channel routing. **Stop and discard** stops phone capture only. Use **Stop** or **Esc** on the computer to interrupt the app's playback. Clipping on the phone cannot stop the computer.

1. Keep the phone awake with the page visible. Hold it in a consistent orientation. Tap **Enable microphone**, grant permission and inspect **Timing and input settings**. The page requests no automatic gain, echo cancellation or noise suppression. It reports the settings exposed by the browser. Missing information is marked unknown. The phone or its operating system may still process sound.
2. Watch the input meter. If the input clips, stop and repeat at a lower source level. Keep the same gain and phone orientation across a comparison.
3. On the computer, choose **Audio output…** and **Play test…**. Check the confirmation prompt. Tap **Start recording** on the phone, then choose **Play now** on the computer within five seconds. Alternatively, play the matching exported WAV once in a separate player without fades, normalization or effects. Keep recording through the final marker. The time displayed on the phone includes spare time before and after the signal.

| Mode | Desktop signal | Phone recording | What to do |
| --- | ---: | ---: | --- |
| Check | 5 s | 10 s | Hold still. Two white-noise markers bracket the level test. The middle segment drops by 6 dB. |
| Guided | 4.4 s | 10 s | Hold still at the selected point. Both timing chirps use Left, even during the Right sweep. |
| Roaming | 24 s | 34 s | Stand still for the initial level check. When the steady noise begins five seconds into the file, move slowly through the selected zone. |

4. Inspect the take before sending. **Send to desktop** transfers audio for the selected task. **Delivered** confirms receipt only. The phone disables sending again and keeps **Save WAV on this phone** available. Check the desktop analysis and save the file if needed. **Clear WAV and continue** releases the recording and requests the next task. Before delivery, **Discard and start over** clears the in-page copy.
5. Refresh the next task. Repeat independently on each side. A lost input, missing audio block, interrupted audio context or hidden tab can cancel capture. If delivery is uncertain, retry the same take or save the WAV. A stale ticket needs a new measurement or a deliberate file import.

## Use a trusted website or transfer a WAV

Select **Save recorder…** in the desktop app or run the following command.

```sh
adamctl survey --page recorder.html
```

Serve this self-contained file on a trusted HTTPS site that allows microphone access, inline code and a local audio worklet. No external scripts or API credentials are required. Open the page directly without a QR invitation. Select **Local recording**, choose the matching mode and follow the recording steps. The standalone page makes no pairing requests and saves a mono 16-bit PCM WAV. Keep filenames and recordings private.

Transfer the file, verify the desktop task, and import it. A WAV does not identify microphone processing, so the file workflow marks it unknown. This example creates a reference file, then analyzes a separately recorded take.

```sh
adamctl survey --mode Check --side Left --signal check-left.wav
adamctl survey --mode Check --side Left --capture phone-left.wav --output first.json
```

## Timing, retries and privacy

The paired page attempts five timestamp probes over HTTPS on TCP. Each has a 1.2-second timeout. If any fail, the phone warns you and keeps the valid results. Recording can proceed even if all probes time out. Each successful probe records the phone's send time, desktop receive and reply times, and phone receipt time using monotonic clocks. The report subtracts desktop processing time from the round trip and shows the fastest result, median absolute deviation of the round trips and estimated clock offset. Half the fastest round trip is a path uncertainty estimate. It includes connection and browser scheduling overhead. Asymmetric paths can bias the estimate.

Audio timing comes from the captured samples. The stationary check estimates clock drift from marker spacing. Roaming uses a third marker as a consistency check because movement changes acoustic travel time. Network delays do not shift the measurement or set a speaker delay. A walk measures how the response varies along a route. It does not locate points on a floor plan.

The page keeps one take in memory until you clear it, discard it or leave the page. It sends audio only on explicit request, with a SHA-256 digest, sample rate, processing status, available timing evidence and a rotating task ticket. Transient failures get up to three attempts in total. An identical retry after a lost acknowledgement cannot create a second take. A stale task, damaged payload or expired timing evidence is rejected. Use **Save WAV** if the desktop is unavailable. Keep recordings private because they may include speech.

The desktop accepts one pending take at a time. It analyzes the samples and saves only derived survey results. The service does not write request logs. The invitation is in the URL fragment, which the recorder removes after reading. Pairing credentials stay in memory. The desktop never shares the private key with the phone.

## Synthetic checks

Run `python -m unittest -v tests.test_phone` for loopback TLS, origin and pairing checks, expiry, replay, timing, hash and sample format cases. Run `node tests/phone_browser.mjs` for the bundled page and worklet with simulated audio, offline WAV export, stale tasks, a lost acknowledgement and interrupted captures. These checks use no real microphone or external network.
