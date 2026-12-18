"""Independent gain, timing and energy-mean checks without using audio devices."""

import unittest

import numpy as np

from adamcontroller import survey_signal as survey

RATE = 48000


def resample(signal, count):
    """Model another ADC clock without using the estimator."""
    return np.fft.irfft(np.fft.rfft(signal.astype(float)), count) * count / len(signal)


class SurveySignals(unittest.TestCase):
    def test_durations_level_caps_and_routing(self):
        for mode, seconds in zip(survey.MODES, (5, 4.4, 24)):
            for rate in (44100, RATE):
                for i, side in enumerate(survey.SIDES):
                    audio = survey.stimulus(mode, side, rate)
                    self.assertEqual(audio.shape, (round(rate * seconds), 2))
                    self.assertEqual(audio.dtype, np.float32)
                    self.assertLessEqual(np.max(abs(audio)), 10 ** (-36 / 20) + 1e-8)
                    self.assertTrue(audio[:, i].any())
                    if mode == "Guided" and side == "Right":
                        self.assertTrue(audio[: rate // 2, 0].any())
                        self.assertFalse(audio[rate : 3 * rate, 0].any())
                    else:
                        self.assertFalse(audio[:, 1 - i].any())

    def test_flat_path_with_long_pre_roll_and_independent_sample_rates(self):
        self.assertEqual((len(survey.BANDS), survey.BANDS[0], survey.BANDS[-1]), (24, 50, 10000))
        for mode in survey.MODES:
            stereo = survey.stimulus(mode, "Right")
            mono = -0.5 * stereo.sum(axis=1)
            for rate in (RATE, 44100):
                with self.subTest(mode=mode, rate=rate):
                    recording = resample(mono, round(len(mono) * rate / RATE))
                    capture = np.pad(recording, (rate * 5, rate // 2))
                    result = survey.analyze(capture, rate, mode, "Right")
                    self.assertFalse(result["warnings"])
                    np.testing.assert_allclose(result["levels"], 20 * np.log10(0.5), atol=0.1)
                    np.testing.assert_allclose(result["spread"], 0, atol=0.01)
                    self.assertAlmostEqual(result["drift"], 0, delta=15)
                    if mode == "Guided":
                        self.assertIsNone(result["step_error"])
                    else:
                        self.assertAlmostEqual(result["step_error"], 0, delta=0.2)

    def test_acoustic_clock_estimate_and_large_drift_warning(self):
        source = survey.stimulus("Check", "Left")[:, 0]
        for ppm in (-350, 350, 850):
            capture = resample(source, round(len(source) * (1 + ppm / 1e6)))
            result = survey.analyze(capture, RATE, "Check", "Left")
            self.assertAlmostEqual(result["drift"], ppm, delta=15)
            self.assertAlmostEqual(result["step_error"], 0, delta=0.2)
            self.assertEqual(any("clock" in x for x in result["warnings"]), abs(ppm) > 500)

    def test_guided_closing_chirp_can_be_stronger(self):
        samples = survey.stimulus("Guided", "Left")[:, 0]
        capture = np.pad(samples, (0, 5 * RATE))
        capture[: RATE // 2] += np.random.default_rng(9).normal(0, 0.0002, RATE // 2)
        result = survey.analyze(capture, RATE, "Guided", "Left")
        np.testing.assert_allclose(result["levels"], 0, atol=0.1)
        self.assertFalse(result["warnings"])

    def test_spatial_mean_is_energy_weighted_and_spread_is_separate(self):
        # Nine full one-second cycles of each gain. Arithmetic mean of dB
        # would give −3.01 dB. The correct average power gives −2.04 dB.
        samples = survey.stimulus("Roaming", "Left")[:, 0]
        samples[14 * RATE : 23 * RATE] *= 0.5
        result = survey.analyze(samples, RATE, "Roaming", "Left")
        np.testing.assert_allclose(result["levels"], 10 * np.log10(0.625), atol=0.01)
        np.testing.assert_allclose(result["spread"], 20 * np.log10(2), atol=0.01)
        self.assertFalse(result["warnings"])

    def test_frequency_selective_path_is_not_flattened(self):
        samples = survey.stimulus("Roaming", "Right")[:, 1]
        # Apply a known cut from 900 to 1100 Hz on each complete walking cycle.
        for second in range(5, 23):
            block = samples[second * RATE : (second + 1) * RATE]
            spectrum = np.fft.rfft(block)
            spectrum[900:1101] *= 0.5
            block[:] = np.fft.irfft(spectrum)
        result = survey.analyze(samples, RATE, "Roaming", "Right")
        levels = dict(zip(survey.BANDS, result["levels"]))
        self.assertLess(levels[1000], -3)
        for hz in (125, 500, 2000, 8000):
            self.assertAlmostEqual(levels[hz], 0, delta=0.1)

    def test_movement_confounds_only_final_marker(self):
        samples = survey.stimulus("Roaming", "Left")[:, 0]
        start = 23 * RATE
        samples[start:] = np.roll(samples[start:], round(0.015 * RATE))
        result = survey.analyze(samples, RATE, "Roaming", "Left")
        self.assertEqual(result["drift"], 0)
        self.assertTrue(any("marker shifted" in w for w in result["warnings"]))

    def test_warning_conditions_and_signed_gain_error(self):
        samples = survey.stimulus("Check", "Left")[:, 0]
        samples[round(1.8 * RATE) : round(2.8 * RATE)] *= 10 ** (2 / 20)
        result = survey.analyze(samples, RATE, "Check", "Left")
        self.assertAlmostEqual(result["step_error"], 2, delta=0.01)
        self.assertTrue(any("compression" in w for w in result["warnings"]))

        samples[round(2.8 * RATE) : round(3.8 * RATE)] *= 0.5
        samples[RATE] = 1
        result = survey.analyze(samples, RATE, "Check", "Left")
        self.assertTrue(any("gain" in w and "changed" in w for w in result["warnings"]))
        self.assertTrue(any("clipping" in w for w in result["warnings"]))
        self.assertEqual(result["peak"], 0)

        samples = survey.stimulus("Check", "Left")[:, 0]
        level = samples[2 * RATE : round(2.5 * RATE)].std()
        samples[: round(0.4 * RATE)] = np.random.default_rng(1).normal(
            0, level / 4, round(0.4 * RATE)
        )
        result = survey.analyze(samples, RATE, "Check", "Left")
        self.assertAlmostEqual(result["snr"], 12, delta=1.5)
        self.assertTrue(any("noise" in w for w in result["warnings"]))

    def test_missing_wrong_or_dropped_audio_is_rejected(self):
        samples = survey.stimulus("Roaming", "Left")[:, 0]
        for side, mode in (("Right", "Roaming"), ("Left", "Check")):
            with self.assertRaises(ValueError):
                survey.analyze(samples, RATE, mode, side)
        for time in (0.4, 4.4, 23.4):
            edited = samples.copy()
            start = round(time * RATE)
            edited[start : start + RATE // 10] = 0
            with self.assertRaisesRegex(ValueError, "marker"):
                survey.analyze(edited, RATE, "Roaming", "Left")
        samples[7 * RATE - 200 : 7 * RATE + 280] = 0.083
        with self.assertRaisesRegex(ValueError, "Dropout"):
            survey.analyze(samples, RATE, "Roaming", "Left")

    def test_deterministic_demo_has_useful_variation(self):
        for mode in survey.MODES:
            results = []
            for variant in (0, 3):
                capture, rate = survey.simulate(mode, "Right", variant)
                result = survey.analyze(capture, rate, mode, "Right")
                self.assertEqual(result["warnings"], [])
                self.assertTrue(np.isfinite(result["levels"]).all())
                results.append(result)
            self.assertNotEqual(*results)
            repeated, _ = survey.simulate(mode, "Right", 3)
            np.testing.assert_array_equal(capture, repeated)

    def test_invalid_input_does_not_become_a_measurement(self):
        for bad in (None, [], np.zeros(RATE * 5), np.ones(RATE * 41), np.ones((RATE * 5, 2))):
            with self.assertRaises(ValueError):
                survey.analyze(bad, RATE, "Check", "Left")
        for value in (np.nan, np.inf, -1.1):
            samples = survey.stimulus("Check", "Left")[:, 0]
            samples[0] = value
            with self.assertRaises(ValueError):
                survey.analyze(samples, RATE, "Check", "Left")
        for args in (("Test", "Right"), ("Guided", "Both"), ("Check", "Left", 8000)):
            with self.assertRaises(ValueError):
                survey.stimulus(*args)
        with self.assertRaises(ValueError):
            survey.simulate("Check", "Right", True)
