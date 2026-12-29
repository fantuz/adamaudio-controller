# External DSP semantic interchange

ADAM Controller can prepare and review an anonymous signal-chain plan for an
A7V pair, a legacy analogue Sub8 and an external 2×4 processor. Open
**Tools → Calibration → External DSP handoff…** or run:

```sh
adamctl external-dsp --example transparent-front-end
adamctl external-dsp --example transparent-front-end --json --save handoff.json
adamctl external-dsp --validate handoff.json
```

This is an offline semantic interchange file, not a shared device protocol.
ADAM monitor management uses AES70/OCP.1 over LAN. The t.racks DSP 204 uses a
separate vendor management protocol over USB or its Ethernet module. ADAM
Controller opens neither link while building, opening or exporting this file.
It does not read or write `.prs` or `.unt` vendor profiles.

Schema 1 is permanently `offline-preview`. It has no apply flag that a file can
enable. A separate device adapter must take a new normalized snapshot, compare
its capabilities and report every exact, quantized, omitted or conflicting
mapping before a future application workflow can even be considered.

## Start with the transparent front-end

For the present stereo chain, keep the external DSP before the Sub8:

```text
source L/R → external DSP outputs 1/2 → Sub8 L/R inputs
                                      ├→ Sub8 bass path
                                      └→ Sub8 satellite L/R → A7V L/R
```

The schema-1 template keeps the DSP input and output processing at identity.
The legacy Sub8 owns its manual 50–150 Hz low-pass and its Flat/85 Hz satellite
high-pass. A7V room EQ stays separate. This avoids claiming that a processor
before the split can independently EQ or delay the subwoofer and monitors.

The file records manual stages but never infers knob positions, electrical
levels, acoustic crossover behavior or room response. Its synthetic 100 Hz and
85 Hz values are a rehearsal, not a reading from the user's system.

## Active 2×4 is a conflict review

The active template fixes routing so stereo is never summed twice:

| Input | Output | Role |
| --- | ---: | --- |
| Left | 1 | main-left |
| Right | 2 | main-right |
| Left | 3 | sub-left |
| Right | 4 | sub-right |

The main pair and sub pair must each have linked-identical processing. Inputs
stay at identity. Schema 1 also keeps PEQ, gain, polarity and delay at identity
because the A7V advanced filters/delay and the Sub8 gain/phase have not been
independently verified clear. Compressor and limiter stay bypassed. The Sub8
satellite outputs are unused.

The legacy Sub8 low-pass cannot be bypassed, so the template records it at its
manual 150 Hz maximum as a secondary analogue stage and marks the crossover
mapping as a conflict. It is a review artifact, not a wiring recommendation.
Do not feed a full stereo sum to both sub inputs: that can change summing and
level.

## What the file protects

- exact schema, enums, fixed routes and bounded Hz/dB/Q/ms values;
- identity input processing and no hidden gate, EQ, polarity or delay;
- bounded cut-only peaking-filter fields for a future schema, while schema 1
  requires both linked PEQ lists to stay empty;
- explicit ownership of main high-pass, primary sub low-pass, room EQ, delay,
  polarity, trim and protection;
- the legacy Sub8 kept separate from the LAN-connected **Sub8 PRO** profile;
- A7V advanced PEQ and calibration state kept `unknown`, because ordinary
  backups do not prove those filters are clear;
- canonical SHA-256 integrity, duplicate/unknown field rejection, a 128 KiB
  limit and new-file-only export;
- no names, paths, addresses, serial numbers, notes or timestamps.

The checksum detects accidental file changes; it is not a signature or device
authorization. Physical DSP application, A7V readback, microphone capture,
playback, acoustic crossover behavior and listening remain **NOT RUN**.

## Adapter boundary

[t.racks Studio PR #6](https://github.com/fantuz/t.racks-studio/pull/6)
tracks the separate DSP204 adapter work. Its first DSP204 profile is deliberately
read-only. It implements an identity and snapshot path in software, while its
capability guard rejects settings and preset writes. Physical qualification is
tracked separately and cannot qualify this ADAM interchange. ADAM Controller
must never add DSP204 to the ADAM/AES70 model registry.

Schema 1 now has one shared, LF-normalized golden fixture at
`tests/fixtures/adamaudio-external-dsp-v1-transparent.json`. The t.racks fork
keeps a byte-identical copy in its protocol tests. Both sides verify the file
checksum and the embedded Python-canonical plan digest. The TypeScript boundary
is deliberately limited to the already-parsed versioned fixture: it rejects raw
text and bytes and exposes no general JSON/file importer, because JavaScript
objects cannot retain duplicate JSON keys or the lexical difference between
`1` and `1.0`. Static tests forbid session, transport, command, dynamic-import,
network, WebHID and WebSerial dependencies. The preview maps only the two
transparent routes and returns `apply: false`.

This proves only fixture-level offline compatibility. It does not authorize the adapter to
apply a plan, relax DSP204 read-only mode or infer live device state. Keep
upstream changes and fork changes separate during review.
