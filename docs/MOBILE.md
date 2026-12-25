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
3. Leave both PEM fields empty for automatic HTTPS and select **Start pairing**. Each server gets a fresh key and a certificate for the chosen address. The in-memory issuer lasts for this app session, up to seven days. Open **TLS…** to inspect or save the public issuer and verify its fingerprint. Restarting the app changes the issuer. [HTTPS trust](HTTPS.md) explains the options. The app never installs trust on a phone. For an existing trusted identity, select the matching PEM certificate chain and private key before starting. Keep private keys on the computer.
4. Scan the private QR code and open it directly in your browser. Stop at any certificate warning. If the phone cannot verify the address, use the file workflow. Tap **Pair with desktop** and wait for **Paired** on both screens. You can test this entire connection without microphone permission or playback.
5. Return to **Capture**. Match the stage, measurement, position and side on the phone to the desktop. Wait for **Display confirmed**. The browser sends a one-use receipt for the current selection after rendering its heading. It must arrive within 60 seconds. A successful selection request alone leaves the display unconfirmed. The operator still needs to compare both screens.
6. For a connection test, stop here. Only choose **Enable microphone** if you plan to record. Choose **Refresh measurement** after changing the desktop selection. A changed task invalidates the previous display receipt and upload ticket. Wait for the desktop analysis before advancing.

The listener runs for at most 20 minutes. Select **Phone → Stop** or close the survey as soon as you finish. Network isolation between Wi-Fi clients or a firewall can prevent pairing. Do not forward the port or expose the service on a public interface. The separate [automation service](AUTOMATION.md) stays on loopback.

## If pairing fails

Microphone permission lets the page use the phone's input. Only **Pair with desktop** requests a desktop session. In v2.6.1 the Phone tab shows the last step the server saw. The hint clears when the session ends.

| What you see | What to do |
| --- | --- |
| **NOT STARTED** and a port number | Select a free HTTPS port or free the selected port. Start again and use the newly displayed code. |
| HTTPS handshake failed or no HTTPS reply | Check that both devices are on the same trusted network, the session is running and the browser trusts the certificate for the exact address. Use WAV transfer if trust is unavailable. |
| Page requested, still waiting | Open the full invitation in a fresh browser tab. Tap **Pair with desktop**. A page request alone does not pair the phone. |
| **On this phone** or invalid invitation | A page without the complete invitation can save local files. Close the old tab and scan the current code directly. Avoid reloading the page after scanning because it removes the invitation from the address bar. |
| HTTP 401 or expired session | Choose **Stop → Start pairing** and scan the new code. Only one browser can use it. |
| HTTP 403 or 415 | Reopen the complete HTTPS link in a browser. Keep the original address. For 415 check the app version and browser compatibility. |
| Phone reports pairing failed but desktop says **Paired** | The desktop accepted the invitation. The reply may have been lost. Start a new session and scan the new code. |
| **Paired** but no measurement | Check the selected take on the desktop. Wait for a pending take to finish, then tap **Refresh measurement**. |
| **Display unconfirmed** | Keep the page visible, reconnect to trusted Wi-Fi and tap **Refresh measurement**. A lost reply may leave the desktop showing a confirmation. Compare both screens on the new attempt. Microphone activation stays unavailable until the phone receives the reply. |

**Record locally instead** keeps a WAV on the phone. Use **Return to pairing** while idle to go back to an unused invitation. Older versions can enable the microphone before pairing. Stop local capture and scan a fresh code to pair first. If reporting a failure, share only the app and browser versions and the messages from each screen. Keep QR codes, links, addresses and recordings private.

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

## Review a recording on the phone

The recorder follows **Prepare → Record → Review → Finish**. On a paired Guided or Roaming task, the position or area number indicates its place in the route. Check the stage, side and position against the desktop. Advance on the desktop and refresh on the phone. The phone never changes a target or starts playback.

After capture, **Take quality** shows the whole-file peak and RMS in dBFS, the number of samples near full scale, sample rate and browser processing status. The level includes quiet time. A peak below −60 dBFS prompts an input check. Samples at or above 99.9% of full scale prompt a clipping warning. The desktop still checks signal markers, step response and repeatability.

For a rough level comparison, tap **Keep RMS reference**. This is available with processing reported off, sufficient input and no detected clipping. Save or deliver the WAV, clear it and record a second take at the same gain. The phone shows the second RMS minus the reference in dB. Mode, sample rate and paired position and side must match. For standalone WAVs check the side and location yourself. A changed stage is allowed. The browser cannot verify that the mic, routing, signal or room stayed the same. This comparison cannot establish SPL or prescribe EQ.

The reference retains a number and setup labels in the current tab. It survives discarding a WAV. Use **Clear reference** to remove it. It never goes into the upload or survey draft.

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

The paired page attempts five timestamp probes over HTTPS on TCP. Each has a 1.2-second timeout. If any fail, the phone warns you and keeps the valid results. Recording can proceed even if all probes time out. Each successful probe records the phone's send time, desktop receive and reply times, and phone receipt time using monotonic clocks.

Both ends subtract desktop processing time from each round trip. Jitter is the median absolute deviation (MAD). For estimating the clock offset, they exclude trips above the median plus the larger of 2 ms and three MADs. Each retained probe gives an offset range assuming nonnegative travel time. With three or more agreeing probes, the midpoint of their overlap estimates desktop minus browser time. Its half-width, at least 0.5 ms for clock rounding, is a path estimate. Disagreement over 1 ms withholds the offset. With fewer than three agreeing probes the desktop labels the fastest-trip estimate as limited. Browser scheduling and path asymmetry can distort the estimate.

Audio timing comes from the captured samples. The stationary check estimates clock drift from marker spacing. Roaming uses a third marker as a consistency check because movement changes acoustic travel time. Network delays do not shift the measurement or set a speaker delay. A walk measures how the response varies along a route. It does not locate points on a floor plan.

The page keeps one take in memory until you clear it, discard it or leave the page. It sends audio only on explicit request, with a SHA-256 digest, sample rate, processing status, available timing evidence and a rotating task ticket. Each send allows up to three attempts for transient failures. After that, reconnect and tap **Retry this take**. Reconnecting alone starts no transfer. An identical retry after a lost acknowledgement cannot create a second take. A stale task, damaged payload or expired timing evidence is rejected. Save the WAV before discarding and refreshing a rejected take. Keep recordings private because they may include speech.

The desktop accepts one pending take at a time. It analyzes the samples and saves only derived survey results. The service does not write request logs. The invitation is in the URL fragment, which the recorder removes after reading. Pairing credentials stay in memory. The desktop never shares the private key with the phone.

## Synthetic checks

Run `python -m unittest -v tests.test_phone` for loopback TLS, origin and pairing checks, expiry, replay, timing, hash and sample format cases. Run `node tests/phone_browser.mjs` for the bundled page and worklet with simulated audio, offline WAV export, stale tasks, a lost acknowledgement and interrupted captures. These checks use no real microphone or external network.
