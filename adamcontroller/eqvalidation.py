"""Compare EQ strategies by leaving one microphone position out of each fit."""

from dataclasses import dataclass
from html import escape
from pathlib import Path

import numpy as np

from . import correction as eq
from . import multieq
from .project import Settings

PROFILES = (multieq.CONSERVATIVE, multieq.STANDARD)
MAX_POSITIONS = 12


@dataclass(frozen=True)
class Prediction:
    position: str
    filters: tuple[eq.Filter, ...]
    before: float
    predicted: float

    @property
    def benefit(self):
        return self.before - self.predicted

    @property
    def outcome(self):
        if self.benefit < 0:
            return "Worse"
        if not self.filters:
            return "No cuts"
        return "Improved" if self.benefit else "Unchanged"


@dataclass(frozen=True)
class Band:
    low: float
    high: float
    improved: int
    worse: int
    mean: float


@dataclass(frozen=True)
class Strategy:
    profile: str
    predictions: tuple[Prediction, ...]
    bands: tuple[Band, ...]
    repeated: bool

    @property
    def confidence(self):
        gains = [p.benefit for p in self.predictions]
        if min(gains) < 0:
            return "Conflict"
        if self.repeated:
            return "Repeated input"
        if max(gains) == 0:
            return "No benefit"
        return "Consistent" if min(gains) >= 0.1 else "Limited"

    @property
    def summary(self):
        n = len(self.predictions)
        gains = [p.benefit for p in self.predictions]
        return (
            f"{self.profile} · {self.confidence} · {sum(b > 0 for b in gains)}/{n} improve "
            f"· worst benefit {min(gains):+.3f} dB"
        )


@dataclass(frozen=True)
class Assessment:
    side: str
    tag: str
    simulated: bool
    corrected: bool
    target: str
    low: float
    high: float
    warnings: tuple[str, ...]
    strategies: tuple[Strategy, ...]

    @property
    def heading(self):
        kind = "Simulated" if self.simulated else "Imported"
        mic = "corrected" if self.corrected else "uncorrected"
        return (
            f"{kind} · {self.side} · {self.tag or 'Untagged'} · mic {mic} · "
            f"{self.target} · {self.low:g}–{self.high:g} Hz"
        )


def assess(curves, settings=Settings(), custom=None):
    """Run every fit without a GUI event loop."""
    for progress in assessment_steps(curves, settings, custom):
        if isinstance(progress, Assessment):
            return progress


def assessment_steps(curves, settings=Settings(), custom=None):
    """Use common frequency support, but no held-out levels or peaks in the fit."""
    curves = tuple(curves)
    if not 3 <= len(curves) <= MAX_POSITIONS:
        raise ValueError(f"Use 3–{MAX_POSITIONS} individual positions to test both profiles.")
    grid, target, data, supports, warnings = multieq._prepare(curves, settings, custom)
    errors = data - target
    # Half-open third-octave bins, anchored at the shared lower frequency.
    bins = np.floor(np.log2(grid / grid[0]) * 3).astype(int)
    # Do not create a final bin containing just a boundary sample.
    if bins[-1] != bins[-2]:
        bins[-1] = bins[-2]
    strategies = []
    for profile in PROFILES:
        limits = multieq._limits(settings, profile)
        positions = []
        residuals = []
        for i, curve in enumerate(curves):
            train = [j for j in range(len(curves)) if j != i]
            cuts = multieq._fit(grid, errors[train], [supports[j] for j in train], *limits)
            residual = errors[i] + eq.apply_filters(grid, cuts)
            residuals.append(residual)
            positions.append(
                Prediction(curve.position, cuts, eq._rms(errors[i]), eq._rms(residual))
            )
            yield f"{profile} · tested {i + 1} of {len(curves)} positions"
        bands = []
        after = np.asarray(residuals)
        for index in np.unique(bins):
            mask = bins == index
            before_rms = np.sqrt(np.mean(errors[:, mask] ** 2, axis=1))
            after_rms = np.sqrt(np.mean(after[:, mask] ** 2, axis=1))
            delta = before_rms - after_rms
            hz = grid[mask]
            bands.append(
                Band(
                    float(hz[0]),
                    float(hz[-1]),
                    int(sum(delta > 0)),
                    int(sum(delta < 0)),
                    float(delta.mean()),
                )
            )
        strategies.append(
            Strategy(profile, tuple(positions), tuple(bands), multieq.REPEATED in warnings)
        )
    c = curves[0]
    yield Assessment(
        c.side,
        c.tag,
        c.simulated,
        c.corrected,
        settings.target,
        float(grid[0]),
        float(grid[-1]),
        tuple(warnings),
        tuple(strategies),
    )


def cuts_text(p):
    return " · ".join(f"{f.frequency:g} Hz {f.gain:g} dB Q {f.q:g}" for f in p.filters) or "None"


def report(result):
    """A self-contained, inert, printable report. Never include the raw curves."""
    html = [
        '<!doctype html><html lang="en"><meta charset="utf-8">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">""",
        """<title>EQ validation</title><style>
        body{max-width:70rem;margin:2em auto;font:14px/1.45 system-ui;color:#193143}
        table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
        th,td{text-align:left;padding:.35em;border-bottom:1px solid #b9cad1;overflow-wrap:anywhere}
        tr{break-inside:avoid}th{background:#e8f7f3}h1,h2{break-after:avoid}
        @media print{body{font-size:9pt}section+section{break-before:page}}
        </style><body><h1>EQ validation · ADAM Controller</h1>""",
        f"<p>{escape(result.heading)}</p>",
        "<p>Each position was excluded when fitting its own test cuts. "
        "Benefit is the reduction in predicted RMS error in dB. Negative values mean worse. "
        "Each row uses a separate fit. These are model predictions only. "
        "No EQ was applied. Verify the result with new measurements.</p>",
        "<p>Conflict means at least one loss. Consistent means all positions improve by at "
        "least 0.1 dB. Limited indicates smaller or mixed gains without losses.</p>",
        *(f"<p>{escape(w)}</p>" for w in result.warnings),
    ]
    for strategy in result.strategies:
        html.append(
            f"<section><h2>{escape(strategy.summary)}</h2><table><thead><tr>"
            "<th>Held out</th><th>Before</th><th>Predicted</th><th>Benefit</th>"
            "<th>Result</th><th>Test cuts only</th></tr></thead><tbody>"
        )
        for p in strategy.predictions:
            html.append(
                f"<tr><td>{escape(p.position)}</td><td>{p.before:.3f}</td>"
                f"<td>{p.predicted:.3f}</td><td>{p.benefit:+.3f}</td>"
                f"<td>{p.outcome}</td><td>{cuts_text(p)}</td></tr>"
            )
        html.append(
            "</tbody></table><h3>Frequency consistency</h3><table><thead><tr>"
            "<th>Hz</th><th>Improved</th><th>Worse</th><th>Mean benefit (dB)</th>"
            "</tr></thead><tbody>"
        )
        for b in strategy.bands:
            html.append(
                f"<tr><td>{b.low:g}–{b.high:g}</td><td>{b.improved}</td>"
                f"<td>{b.worse}</td><td>{b.mean:+.3f}</td></tr>"
            )
        html.append("</tbody></table></section>")
    return "\n".join([*html, "</body></html>\n"])


def save(path, result):
    path = Path(path)
    if (
        path.suffix.lower() != ".html"
        or str(path).replace("\\", "/").startswith("//")
        or ":" in path.name
    ):
        raise ValueError("Choose a new local .html file.")
    try:
        with path.open("x", encoding="utf-8") as out:
            out.write(report(result))
    except OSError:
        raise ValueError(
            "Choose a new filename in a writable folder. Existing files are preserved."
        ) from None
