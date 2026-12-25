"""Compare EQ strategies by leaving one microphone position out of each fit."""

from dataclasses import dataclass
from html import escape
from pathlib import Path

import numpy as np

from . import correction as eq
from . import multieq, roominsights
from .project import Settings

PROFILES = (multieq.CONSERVATIVE, multieq.STANDARD)
MAX_POSITIONS = 12
MIN_BENEFIT = 0.1
NO_CORRECTION = "No correction"
RULE = (
    f"Require at least {MIN_BENEFIT:.2f} dB benefit at every position in both the held-out "
    "tests and the full preview. If both profiles qualify, prefer Conservative unless "
    f"Standard adds at least {MIN_BENEFIT:.2f} dB to the held-out mean without lowering "
    "either minimum. Imported curves need two clear takes per position. Without mic "
    "correction, only Conservative is eligible for imported curves."
)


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
    preview_worst: float

    @property
    def mean_benefit(self):
        return sum(p.benefit for p in self.predictions) / len(self.predictions)

    @property
    def worst_benefit(self):
        return min(p.benefit for p in self.predictions)

    @property
    def meets_floor(self):
        return self.worst_benefit >= MIN_BENEFIT and self.preview_worst >= MIN_BENEFIT

    @property
    def confidence(self):
        gains = [p.benefit for p in self.predictions]
        if min(gains) < 0:
            return "Conflict"
        if self.repeated:
            return "Repeated input"
        if max(gains) == 0:
            return "No benefit"
        return "Consistent" if min(gains) >= MIN_BENEFIT else "Limited"

    @property
    def summary(self):
        n = len(self.predictions)
        gains = [p.benefit for p in self.predictions]
        return (
            f"{self.profile} · {self.confidence} · {sum(b > 0 for b in gains)}/{n} improve "
            f"· worst benefit {min(gains):+.3f} dB"
        )


@dataclass(frozen=True)
class Recommendation:
    profile: str
    evidence: str
    reason: str

    @property
    def title(self):
        return f"Recommendation · {self.profile}    |    Evidence · {self.evidence}"


def _recommend(conservative, standard, evidence):
    """Screen both the test fits and the actual preview, never the power mean alone."""
    if conservative.repeated or standard.repeated:
        return Recommendation(
            NO_CORRECTION, evidence, "Collect independent measurements at the matching positions."
        )
    if evidence not in ("Demo", "Limited", "Repeatable"):
        return Recommendation(
            NO_CORRECTION, evidence, "Collect two clear takes at each position before choosing EQ."
        )
    if conservative.meets_floor:
        if not standard.meets_floor:
            return Recommendation(
                multieq.CONSERVATIVE, evidence, "Only Conservative helps enough at every position."
            )
        if evidence == "Limited":
            return Recommendation(
                multieq.CONSERVATIVE, evidence, "Without mic correction, prefer one gentle cut."
            )
        if (
            standard.worst_benefit < conservative.worst_benefit
            or standard.preview_worst < conservative.preview_worst
        ):
            return Recommendation(
                multieq.CONSERVATIVE, evidence, "Standard lowers a worst-position benefit."
            )
        gain = standard.mean_benefit - conservative.mean_benefit
        if gain < MIN_BENEFIT:
            return Recommendation(
                multieq.CONSERVATIVE,
                evidence,
                f"Standard adds less than {MIN_BENEFIT:.2f} dB to the held-out mean.",
            )
        return Recommendation(
            multieq.STANDARD,
            evidence,
            f"Standard improves the held-out mean by {gain:.3f} dB more.",
        )
    if standard.meets_floor:
        if evidence == "Limited":
            return Recommendation(
                NO_CORRECTION, evidence, "Only Standard passes. Verify mic correction first."
            )
        return Recommendation(
            multieq.STANDARD, evidence, "Only Standard helps enough at every position."
        )
    if any(min(s.worst_benefit, s.preview_worst) < 0 for s in (conservative, standard)):
        reason = "At least one position gets worse. Review the losses before changing EQ."
    else:
        reason = f"Neither profile clears {MIN_BENEFIT:.2f} dB at every position in both checks."
    return Recommendation(NO_CORRECTION, evidence, reason)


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
    recommendation: Recommendation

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
        # The full preview can pick different cuts from every individual test.
        # Fit it separately after the held-out scoring to avoid leaking test data.
        cuts = multieq._fit(grid, errors, supports, *limits)
        response = eq.apply_filters(grid, cuts)
        preview_worst = min(
            p.before - eq._rms(error + response) for p, error in zip(positions, errors)
        )
        strategies.append(
            Strategy(
                profile, tuple(positions), tuple(bands), multieq.REPEATED in warnings, preview_worst
            )
        )
        yield f"{profile} · checked the full preview"
    c = curves[0]
    evidence, _ = roominsights.confidence(
        c.simulated, False, c.corrected, min(curve.clear_takes for curve in curves)
    )
    recommendation = _recommend(*strategies, evidence)
    if c.corrected and not c.mic_known:
        recommendation = Recommendation(
            NO_CORRECTION,
            "Unknown mic",
            "Use original curves with a known mic file and orientation.",
        )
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
        recommendation,
    )


def cuts_text(p):
    return " · ".join(f"{f.frequency:g} Hz {f.gain:g} dB Q {f.q:g}" for f in p.filters) or "None"


def report(result):
    """A self-contained, inert, printable report. Never include the raw curves."""
    advice = result.recommendation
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
        f"<h2>{escape(advice.title)}</h2><p>{escape(advice.reason)}</p><p>{escape(RULE)}</p>",
        "<p>Conflict means at least one loss. Consistent means all positions improve by at "
        "least 0.1 dB. Limited indicates smaller or mixed gains without losses.</p>",
        *(f"<p>{escape(w)}</p>" for w in result.warnings),
    ]
    for strategy in result.strategies:
        html.append(
            f"<section><h2>{escape(strategy.summary)}</h2>"
            f"<p>Held-out mean benefit {strategy.mean_benefit:+.3f} dB. "
            f"Full preview minimum benefit {strategy.preview_worst:+.3f} dB.</p>"
            "<table><thead><tr>"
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
