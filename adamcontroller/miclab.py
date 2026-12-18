"""Offline microphone profiles and repeatable frequency-domain reference trials."""

import json
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from .art import GOLD, MINT
from .dialogs import button, card, label, row
from .meter import curve_summary, microphone_curve
from .presets import _checksum, _save_json, _unique
from .response import Curve, corrected_copy
from .studioplot import ResponsePlot

FORMAT = "adamaudio-controller/mic-library"
MAX_BYTES = 12 * 1024 * 1024
MAX_POINTS = 120_000
MAX_PROFILES = 16
ANGLES = ("Unspecified", "0°", "45°", "90°")
CONVENTIONS = ("Response", "Correction")
DEMO_NAME = "Example mic"
BIAS, TILT = 1.5, 0.7


@dataclass(frozen=True, eq=False)
class Profile:
    """Keep only an alias, orientation and relative level data in the supplied convention."""

    alias: str
    angle: str
    convention: str
    hz: np.ndarray
    db: np.ndarray

    def __post_init__(self):
        if (
            not isinstance(self.alias, str)
            or not self.alias.isprintable()
            or not 1 <= len(self.alias) <= 40
            or self.alias.strip() != self.alias
            or any(ch in self.alias for ch in ("/", "\\", ":"))
        ):
            raise ValueError("Choose a short, non-identifying alias without paths.")
        if self.angle not in ANGLES or self.convention not in CONVENTIONS:
            raise ValueError("Choose the orientation and file convention.")
        curve = Curve(self.alias, self.hz, self.db)
        if (
            len(curve.hz) > MAX_POINTS
            or curve.hz[-1] > 500_000
            or curve.hz[0] >= 20_000
            or curve.hz[-1] <= 20
            or np.max(abs(curve.db)) > 60
        ):
            raise ValueError("Use up to 120,000 points within ±60 dB overlapping 20 Hz–20 kHz.")
        object.__setattr__(self, "hz", curve.hz)
        object.__setattr__(self, "db", curve.db)

    @property
    def correction(self):
        return self.hz, -self.db if self.convention == "Response" else self.db

    @classmethod
    def read(cls, path, alias, angle, convention):
        # Keep the original signs for display, re-interpretation and portable storage.
        return cls(alias, angle, convention, *microphone_curve(path, response=False))

    def record(self):
        return dict(
            alias=self.alias,
            angle=self.angle,
            convention=self.convention,
            hz=self.hz.tolist(),
            db=self.db.tolist(),
        )


def _validate(profiles, selected):
    if not 1 <= len(profiles) <= MAX_PROFILES:
        raise ValueError("Keep one to sixteen imported profiles in a library.")
    if sum(len(p.hz) for p in profiles) > MAX_POINTS:
        raise ValueError("A library supports 120,000 points in total.")
    names = {p.alias.casefold() for p in profiles}
    if len(names) != len(profiles) or DEMO_NAME.casefold() in names:
        raise ValueError("Each microphone needs a distinct alias.")
    if selected is not None and selected not in [p.alias for p in profiles]:
        raise ValueError("Unknown microphone selection.")


def save_library(path, profiles, selected=None):
    _validate(profiles, selected)
    _save_json(
        path,
        dict(format=FORMAT, schema=1, profiles=[p.record() for p in profiles], selected=selected),
    )


def load_library(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError("Choose a regular library file.")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Mic library exceeds 12 MiB.")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
        if (
            type(data) is not dict
            or data.keys() != {"format", "schema", "profiles", "selected", "sha256"}
            or data["format"] != FORMAT
            or type(data["schema"]) is not int
            or data["schema"] != 1
            or type(data["profiles"]) is not list
            or len(data["profiles"]) > MAX_PROFILES
            or data.pop("sha256") != _checksum(data)
        ):
            raise ValueError
        profiles = [Profile(**entry) for entry in data["profiles"]]
        _validate(profiles, data["selected"])
        return profiles, data["selected"]
    except (ValueError, TypeError, RecursionError, OverflowError) as exc:
        raise ValueError("Invalid or damaged mic library. Choose an intact schema 1 file.") from exc


def _response(hz, bias, tilt):
    return bias + tilt * np.log2(hz / 1000)


def example_profile():
    hz = np.array([20, 1000, 20_000])
    return Profile(DEMO_NAME, ANGLES[0], "Response", hz, _response(hz, BIAS, TILT))


def _transfer(hz):
    """A high-pass response with three damped modes and three discrete echoes."""
    room = np.ones_like(hz, dtype=complex)
    for center, amplitude, q in ((63, 1.8, 12), (112, 1.1, 10), (197, 0.65, 9)):
        room += amplitude / (1 + 1j * q * (hz / center - center / hz))
    for delay, amplitude in ((0.00325, 0.22), (0.0075, -0.14), (0.014, 0.08)):
        room += amplitude * np.exp(-2j * np.pi * hz * delay)
    return room * (1j * hz / (33 + 1j * hz)) ** 2


def _curve(hz, signal, side):
    return Curve(
        f"Demo {side}",
        hz,
        20 * np.log10(np.maximum(abs(signal), 1e-12)),
        np.angle(signal, deg=True),
        side=side,
        position="Seat",
        tag="Ext",
        simulated=True,
    )


def reference_pair():
    """Analytic reference. Right is 1.5 dB quieter and arrives 0.75 ms later."""
    hz = np.geomspace(20, 20_000, 961)
    left = _transfer(hz)
    right = left * 10 ** (-1.5 / 20) * np.exp(-2j * np.pi * hz * 0.00075)
    return _curve(hz, left, "Left"), _curve(hz, right, "Right")


def _rms(x):
    return float(np.sqrt(np.mean(abs(x) ** 2)))


@dataclass(frozen=True)
class Trial:
    output: Curve
    before: np.ndarray
    after: np.ndarray
    snr: float


def simulate_pair(profile=None, *, bias=BIAS, tilt=TILT, snr=None):
    """Mix fixed-seed complex noise before microphone coloration.

    Each channel receives equal noise power. SNR is referenced to Left before
    coloration and correction, with equal weight per log-frequency sample.
    """
    for value, low, high in (
        (bias, -12, 12),
        (tilt, -3, 3),
        (snr if snr is not None else 80, 0, 80),
    ):
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError("Check simulated bias, tilt and signal-to-noise ratio.")
    if profile is None:
        profile = example_profile()
    left, right = reference_pair()
    f = left.hz
    noise_rms = 0.0 if snr is None else _rms(10 ** (left.db / 20)) * 10 ** (-snr / 20)
    gain = _response(f, bias, tilt)
    overlap = (f >= profile.hz[0]) & (f <= profile.hz[-1])
    trials = []
    for index, ref in enumerate((left, right)):
        raw = 10 ** (ref.db / 20) * np.exp(1j * np.deg2rad(ref.phase))
        rng = np.random.default_rng(170 + index)
        noise = rng.normal(size=f.size) + 1j * rng.normal(size=f.size)
        noise = noise * (noise_rms / _rms(noise))
        # Round away floating-point noise at the 20 dB threshold.
        actual = (
            float("inf")
            if not noise_rms
            else round(float(20 * np.log10(_rms(raw) / _rms(noise))), 10)
        )
        captured = _curve(f, raw + noise, ref.side)
        warnings = ("Low simulated SNR. Reduce noise and repeat.",) if actual < 20 else ()
        measured = replace(captured, db=captured.db + gain, warnings=warnings)
        result = corrected_copy(measured, profile.correction)
        reference = ref.db[overlap]
        trials.append(
            Trial(result, measured.db[overlap] - reference, result.db - reference, actual)
        )
    return tuple(trials)


class _Details(QDialog):
    def __init__(self, parent, alias, profile=None):
        super().__init__(parent)
        self.setWindowTitle("Microphone profile")
        layout = QVBoxLayout(self)
        self.alias = QLineEdit(alias)
        self.alias.setMaxLength(40)
        self.alias.setStyleSheet("background:#252c38; padding:6px;")
        self.angle = QComboBox()
        self.angle.addItems(ANGLES)
        self.sign = QComboBox()
        self.sign.addItems(("Mic response    ·    subtract", "Additive correction    ·    add"))
        if profile:
            self.angle.setCurrentText(profile.angle)
            self.sign.setCurrentIndex(CONVENTIONS.index(profile.convention))
        form = QFormLayout()
        form.addRow("Alias", self.alias)
        form.addRow("Orientation", self.angle)
        form.addRow("File convention", self.sign)
        layout.addLayout(form)
        layout.addWidget(label("Use an anonymous alias. The library stores the alias and values."))
        layout.addLayout(
            row(None, button("Cancel", self.reject), button("Use profile", self.accept, "primary"))
        )


def _spin(name, suffix, limit, value):
    field = QDoubleSpinBox()
    field.setRange(-limit, limit)
    field.setDecimals(1)
    field.setSingleStep(0.1)
    field.setValue(value)
    field.setSuffix(suffix)
    field.setAccessibleName(name)
    return field


class MicLab(QWidget):
    """Profile manager and synthetic trials. No devices, stored preferences or network."""

    pair_ready = Signal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.demo_enabled = getattr(parent, "demo_enabled", True)
        self.profiles = []
        self.dirty = False
        self.trials = ()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(7)
        self.profile = QComboBox()
        self.profile.setAccessibleName("Active microphone profile")
        self.profile.setMinimumContentsLength(14)
        self.profile.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.profile.currentIndexChanged.connect(self.refresh)
        self.add = button("Import…", self.import_file)
        self.edit = button("Edit…", self.edit_profile)
        self.remove = button("Remove", self.remove_profile)
        self.open = button("Open library…", self.open_library)
        self.save = button("Save library…", self.save_library)
        tools = row(self.profile, self.add, self.edit, self.remove, None, self.open, self.save)
        tools.setStretch(0, 1)
        layout.addLayout(tools)
        self.summary = label("")
        layout.addWidget(self.summary)
        if self.demo_enabled:
            self._trial_controls(layout)
        else:
            layout.addWidget(
                label(
                    "Select an imported profile to apply its correction to a pair of "
                    "measurements on the Stereo & room tab.",
                    wrap=True,
                )
            )
            layout.addStretch()
        self.message = label(
            "Save imported profiles to keep them when the window closes.", wrap=True
        )
        layout.addWidget(self.message)
        self._set_profiles([], None, False)

    def _trial_controls(self, layout):
        self.bias = _spin("Mic bias at 1 kHz", " dB", 12, BIAS)
        self.tilt = _spin("Mic response slope", " dB/oct", 3, TILT)
        self.noise = QComboBox()
        self.noise.setAccessibleName("Simulated input SNR relative to Left")
        self.noise.addItem("No noise", None)
        for n in (45, 30, 20, 12, 3):
            self.noise.addItem(f"{n} dB", n)
        for field in (self.bias, self.tilt):
            field.valueChanged.connect(self.refresh)
        self.noise.currentIndexChanged.connect(self.refresh)
        layout.addLayout(
            row(
                label("Bias at 1 kHz"),
                self.bias,
                label("Tilt"),
                self.tilt,
                label("Left SNR"),
                self.noise,
                None,
                button("Reset trial", self.reset),
            )
        )
        content = QHBoxLayout()
        graph = QVBoxLayout()
        self.side = QComboBox()
        self.side.setAccessibleName("Preview channel")
        self.side.addItems(("Left", "Right"))
        self.side.currentIndexChanged.connect(self.show_trial)
        raw = label("●  Raw")
        raw.setStyleSheet(f"color:{GOLD};")
        compensated = label("●  Corrected")
        compensated.setStyleSheet(f"color:{MINT};")
        graph.addLayout(row(self.side, label("Error vs reference (dB)"), None, raw, compensated))
        self.plot = ResponsePlot()
        self.plot.setAccessibleName("Mic error before and after correction, relative dB")
        graph.addWidget(self.plot, 1)
        content.addLayout(graph, 1)
        frame, info = card()
        frame.setMinimumWidth(228)
        self.rms = label("", "heading")
        self.peak = label("")
        self.snr = label("")
        self.review = button("Review pair", self.send_pair, "primary")
        info.addWidget(label("RMS ERROR   /   dB", "kicker"))
        info.addWidget(self.rms)
        info.addWidget(self.peak)
        info.addWidget(self.snr)
        info.addStretch()
        info.addWidget(label("Right    −1.5 dB   ·   +0.75 ms"))
        info.addWidget(self.review)
        content.addWidget(frame)
        layout.addLayout(content, 1)
        self.quality = label("", wrap=True)
        layout.addWidget(self.quality)

    def _set_profiles(self, profiles, selected, dirty=True):
        if profiles:
            _validate(profiles, selected)
        self.profiles = profiles
        self.dirty = dirty
        with QSignalBlocker(self.profile):
            self.profile.clear()
            self.profile.addItem(DEMO_NAME if self.demo_enabled else "Choose a profile…")
            aliases = [p.alias for p in profiles]
            self.profile.addItems(aliases)
            if selected:
                self.profile.setCurrentIndex(aliases.index(selected) + 1)
        self.save.setEnabled(bool(profiles))
        self.refresh()

    def selected_correction(self):
        """Only explicitly imported profiles may correct external responses."""
        if self.profile.currentIndex() < 1:
            raise ValueError("Select an imported mic profile on the Microphone tab.")
        return self.profiles[self.profile.currentIndex() - 1].correction

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select microphone calibration",
            "",
            "Mic files (*.txt *.cal *.csv *.tsv *.dat);;All files (*)",
        )
        if path:
            self.edit_profile(path)

    def edit_profile(self, path=None):
        index = self.profile.currentIndex() - 1
        if not path and index < 0:
            return
        original = None if path else self.profiles[index]
        taken = {p.alias.casefold() for p in self.profiles}
        alias = next(f"Mic {i}" for i in range(1, MAX_PROFILES + 2) if f"mic {i}" not in taken)
        dialog = _Details(self, original.alias if original else alias, original)
        try:
            if not dialog.exec():
                return
            fields = (
                dialog.alias.text().strip(),
                dialog.angle.currentText(),
                CONVENTIONS[dialog.sign.currentIndex()],
            )
            items = self.profiles.copy()
            if path:
                items.append(Profile.read(path, *fields))
            else:
                items[index] = Profile(*fields, original.hz, original.db)
            self._set_profiles(items, fields[0])
            self.message.setText("Profile selected. Save the library to keep this change.")
        except OSError:
            self.message.setText("Cannot read this microphone file.")
        except ValueError as exc:
            self.message.setText(str(exc))
        finally:
            dialog.deleteLater()

    def remove_profile(self):
        i = self.profile.currentIndex() - 1
        if i < 0:
            return
        if (
            QMessageBox.question(
                self,
                "Remove profile",
                "Remove this profile from the open library?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            == QMessageBox.Yes
        ):
            self._set_profiles(self.profiles[:i] + self.profiles[i + 1 :], None)
            self.message.setText("Profile removed from memory. Saved files are unchanged.")

    def save_library(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save mic library", "microphones.json", "JSON (*.json)"
        )
        if not path:
            return
        try:
            selected = self.profile.currentText() if self.profile.currentIndex() else None
            save_library(path, self.profiles, selected)
            self.dirty = False
            self.message.setText("Mic library saved. The file contains aliases and relative data.")
        except OSError:
            self.message.setText("Could not save the mic library. Check folder permissions.")
        except ValueError as exc:
            self.message.setText(str(exc))

    def open_library(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open mic library", "", "JSON (*.json)")
        if not path:
            return
        try:
            profiles, selected = load_library(path)
            if (
                self.dirty
                and self.profiles
                and QMessageBox.question(
                    self,
                    "Open library",
                    "Replace unsaved profiles with the selected library?",
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                != QMessageBox.Yes
            ):
                return
            self._set_profiles(profiles, selected, False)
            self.message.setText("Mic library opened. Check the orientation before applying.")
        except OSError:
            self.message.setText("Could not open the mic library.")
        except ValueError as exc:
            self.message.setText(str(exc))

    def reset(self):
        with QSignalBlocker(self.bias), QSignalBlocker(self.tilt), QSignalBlocker(self.noise):
            self.bias.setValue(BIAS)
            self.tilt.setValue(TILT)
            self.noise.setCurrentIndex(0)
        self.refresh()

    def refresh(self):
        index = self.profile.currentIndex() - 1
        self.edit.setEnabled(index >= 0)
        self.remove.setEnabled(index >= 0)
        if index < 0 and not self.demo_enabled:
            self.summary.setText("Import a microphone file or open a saved library.")
            return
        profile = self.profiles[index] if index >= 0 else example_profile()
        self.summary.setText(
            f"{profile.convention}   ·   {profile.angle}   ·   {curve_summary(profile.correction)}"
        )
        if not self.demo_enabled:
            return
        self.trials = ()
        try:
            self.trials = simulate_pair(
                profile,
                bias=self.bias.value(),
                tilt=self.tilt.value(),
                snr=self.noise.currentData(),
            )
        except ValueError as exc:
            self.quality.setText(str(exc))
        self.show_trial()

    def show_trial(self):
        ready = bool(self.trials) and not any(t.output.warnings for t in self.trials)
        self.review.setEnabled(ready)
        if not self.trials:
            self.plot.render_result(None, False, (20, 20000))
            for w in (self.rms, self.peak, self.snr):
                w.setText("—")
            return
        t = self.trials[self.side.currentIndex()]
        hz = t.output.hz
        self.plot.render_result(
            SimpleNamespace(hz=hz, before=t.before, after=t.after),
            True,
            (hz[0], hz[-1]),
            names=("Raw", "Corrected"),
        )
        self.rms.setText(f"{_rms(t.before):.2f} → {_rms(t.after):.2f}")
        self.peak.setText(f"Peak residual    {np.max(abs(t.after)):.2f} dB")
        self.snr.setText("Noise off" if np.isinf(t.snr) else f"Input SNR   {t.snr:.1f} dB")
        msg = f"Simulation only   ·   Relative levels   ·   {hz[0]:.1f}–{hz[-1]:.1f} Hz"
        if not ready:
            msg += "   ·   SNR below 20 dB on at least one side. Reduce noise."
        elif _rms(t.after) > _rms(t.before) + 0.01:
            msg += "   ·   Error increased. Check the file and sign."
        else:
            msg += "   ·   No audio or SPL measurement."
        self.quality.setText(msg)

    def send_pair(self):
        if self.trials and self.review.isEnabled():
            self.pair_ready.emit(*(t.output for t in self.trials))
