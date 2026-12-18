# Inspecting Sub8 PRO and Sub10 PRO

For an offline crossover or placement experiment, use [Bass management](BASS.md). It uses illustrative labels and ideal filters. It cannot identify a connected sub or write a setting.

**Explorer is read-only.** It can show which AES70 objects a recognized subwoofer advertises and which standard getters answer. Both models have been tested with synthetic responses. A physical Sub PRO may report a different object list, use other class versions, or expose none of these settings.

## Try both examples offline

1. Open **Explorer**. Select **Demo · Sub8 PRO example** and click **Read device**. The built-in examples need no network connection.
2. Open **Bass management**. Search for `Passband` to locate the low-pass and high-pass objects. Replace the search with an object number such as `0x000001F9` to see that object's frequency, shape, order and enabled state together.
3. Select **Demo · Sub10 PRO example** and read again. In this example the high-pass filter reports a frequency but its worker is disabled. Its shape getter is unsupported. Open **Requests** to inspect the status of each reply.

| Synthetic example | Low-pass | High-pass | What to check |
| --- | --- | --- | --- |
| Sub8 PRO | 80 Hz | 80 Hz | Both workers report enabled. Matching values alone cannot establish a crossover pair. |
| Sub10 PRO | 90 Hz | 100 Hz | The disabled high-pass worker still returns settings. A missing shape stays unknown. |

Both examples list a separate 55 Hz frequency control, a raw routing switch and a custom class. These choices illustrate how to read the table. Their object numbers, values and ranges are invented for the tests.

For a full TCP test, [start the local lab](LAB.md#inspect-a-subwoofer), copy its exact `tcp://127.0.0.1:port` address into Explorer and click **Read device**. The lab uses local sockets and reports **Synthetic lab** under Model version. For a physical endpoint use the transport and port advertised by the device. Reading a live target locks active monitor control.

## Interpreting a snapshot

**Bass management** appears only for a matching manufacturer and Sub PRO model description. Each row ties a property to its object number, role, getter and result. **Objects** lists classes, class versions and parent blocks. **Sensors** lists reported measurements separately.

- A gain in dB is a device setting. It does not measure sound pressure at the listening position. A delay uses seconds. Polarity indicates inversion, with no inferred continuous phase angle.
- Read a filter's passband and frequency on the **same object**. A standalone frequency, a role containing “crossover” or an index on a switch cannot establish signal routing. The worker flag describes that object only. Actual transfer functions, crossover pairing, routing to satellites and acoustic alignment need separate verification.
- **No decoder** means the class or revision has no supported getter here. **Unsupported** means the endpoint rejected that getter as unavailable. **Undecoded** means a reply did not match the expected format. **Not read** can appear after a cancellation, interruption or read limit. A missing value stays unknown.
- Explorer retains its limits of 180 requests, 512 objects and 14 seconds. The time budget is checked between requests. A failed TCP stream ends the read with any earlier results preserved.

## Save and compare

Use **Export JSON…** twice and **Compare…** to see changes by object number and filter property. Compare snapshots from the same device and firmware when possible. Default exports hide the endpoint, names, serial, roles and response bytes. Keep identifying exports private.

`adamctl inspect ADDRESS --json` returns the same redacted snapshot. The optional `subwoofer` section includes inventory and decoding counts, plus `rows` with object number, class ID, version, property, getter, result and value. Missing values are JSON `null`. The original `objects` and `requests` remain available. Older snapshots without the extra section still open.

## Protocol scope

The new reads require a non-reserved object in the returned block list with the exact class and version shown below. Explorer sends zero arguments for these getters. It does not probe guessed addresses, issue writes or invoke A7V vendor methods on a Sub PRO.

| AES70 class | Getter | Expected reply |
| --- | --- | --- |
| [OcaFrequencyActuator](https://github.com/DeutscheSoft/AES70.js/blob/master/src/controller/ControlClasses/OcaFrequencyActuator.js) `1.1.1.8` v3 or [OcaFilterClassical](https://github.com/DeutscheSoft/AES70.js/blob/master/src/controller/ControlClasses/OcaFilterClassical.js) `1.1.1.9` v3 | 4.1 GetFrequency | Float32 frequency, minimum and maximum in Hz |
| OcaFilterClassical v3 | 4.3 GetPassband and 4.5 GetShape | One [standard enumeration](https://docs.deuso.de/AES70-OCC/Data%20Types/Signal%20Processing%20Datatypes.html) byte per getter |
| OcaFilterClassical v3 | 4.7 GetOrder | Uint16 order, minimum and maximum |
| OcaFilterClassical v3, inherited from [OcaWorker](https://github.com/DeutscheSoft/AES70.js/blob/master/src/controller/ControlClasses/OcaWorker.js) | 2.1 GetEnabled | One Boolean byte |

The [offline tests](../tests/test_subwoofer.py) check both TCP lab models, exact getter selection, reserved objects, malformed replies, cancellation limits, redaction and property comparisons. Run them with `python -m unittest discover -s tests -p test_subwoofer.py -v`.
