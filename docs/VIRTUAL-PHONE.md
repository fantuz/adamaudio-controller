# Virtual phone

Open **Tools → Diagnostics → Virtual phone** while Demo is enabled and the
controller is offline. Pick a scenario and a side, then choose **Run simulation**.
The timeline uses simulated elapsed time. Even a 20-minute expiry runs immediately.
Changing a field clears the previous result. **Reset** restores the starting values.

Start with **Normal transfer**. Look for the same side in the display confirmation,
five timing probes and one delivery. Then choose **Lost delivery receipt**. Two
upload attempts should still produce just one delivery.

## Interpreting the timeline

| Scenario | Expected result |
| --- | --- |
| Normal transfer | One invitation, a confirmed selection and one delivery |
| Expired invitation | Pairing rejected with 410 after 20 minutes. Start a fresh invitation |
| Missing display receipt | No display confirmation until the selection is refreshed |
| Late display receipt | 409 after one minute. Only the fresh receipt confirms the display |
| Wi-Fi delay spikes | Two probes time out. The recorder uses the three that returned |
| All probes lost | One delivery with network timing unavailable |
| Wi-Fi interrupted | Two upload attempts never reach the desktop. The third succeeds |
| Lost delivery receipt | The same payload is accepted again with no duplicate take |
| Phone wakes after sleep | After 90 seconds, reject the old display receipt and confirm the selection before timing a new take |
| Delayed upload | Queue the take for 45 seconds. The original probes remain within their two-minute lifetime |
| Retake after Wi-Fi outage | Reject the 125-second delay with 409. Check the display again and deliver only a fresh take with five new probes |
| Expired during sleep | The 20-minute session has ended. A request on wake receives 410 and delivers nothing |
| Selection changed | The desktop switches sides. The old ticket receives 409 |
| Expired timing | The recorder rejects expired clock probes with 409 |

**Blocked** means the expected rejection prevented delivery. **Recovered**
means the rehearsal completed after a refresh, partial probe loss or retry.
**Simulation failed** means a response differed from what the exercise expected.

One-way delay applies in both directions (1–400 ms). Return variation adds
0–300 ms to probe replies in a fixed pattern. Clock drift changes the rate of
the virtual phone clock by up to ±1,000 parts per million. It starts 25 ms ahead
of the desktop. With the defaults, the fastest round trip is 30 ms, jitter
(median absolute deviation) is 2 ms and the estimated desktop offset is
−25 ms with a ±15 ms path estimate. An asymmetric path can bias that offset.
These values cannot determine acoustic delay or adjust recorded samples.

## Scope and verification

Each run creates a private in-memory recorder with its own clock. It uses the
production invitation, pairing, selection, display receipt, timing, integrity,
ticket and delivery logic. Five seconds of fixed synthetic data exercise the
upload handler. The data are discarded immediately. No listener starts and no
QR code, address, token, recording or monitor setting is saved. The simulated
browser models timeouts and retries. Real browser rendering, TLS, Wi-Fi,
physical phones, microphone, playback, acoustic markers and monitors require
separate checks. See [mobile measurements](MOBILE.md).

After a rehearsal, read the next action under the outcome. For example, run **Phone wakes after sleep** with **Clock drift** set to +1,000 ppm. The phone clock gains 90 ms during the 90-second pause. In **Delayed upload**, the queue time contributes to probe age separately from the recorded duration. These are simulated clocks. The rehearsal does not keep a real browser alive or recover an audio file after the browser closes.

During a real pairing, the desktop now prompts you to wake the phone and refresh when a display request goes unconfirmed for a minute. Refreshing replaces the upload ticket and timing probes. Do this only when you are ready to discard an unsent attempt. If the recorder rejects expired timing, refresh and make a new recording. A delayed retry of an old rejected upload cannot clear a newer display confirmation. Review any previous delivery before retrying. Never share a QR link.

Run the focused tests from the project root.

```sh
python -m unittest -v tests.test_virtualphone tests.test_virtualphoneui tests.test_phone
python -m tests.stress_virtualphone
```

The existing phone tests use loopback HTTPS. The separate stress run forbids
socket creation and checks 200 rounds of all 14 scenarios. Expect 600 direct
deliveries, 1,400 recoveries and 800 intentional blocks. For each Qt scale
(100%, 125%, 150%, 175% and 200%), use a fresh process for `tests.test_virtualphoneui`.
Check that End reaches the last fully visible choice, Enter selects it, Escape
preserves the prior selection and the result stays readable in a narrow window.
