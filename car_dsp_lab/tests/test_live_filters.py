"""History-preserving native FIR changes and documented graphic EQ controls."""

import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve

from car_dsp_lab.models.equalizer import EQ_MODELS
from car_dsp_lab.models.sound_presets import Settings, with_preset
from car_dsp_lab.processing.equalizer import graphic_tone
from car_dsp_lab.processing.live_filters import snapshot
from car_dsp_lab.processing.live_processor import LiveProcessor
from car_dsp_lab.processing.native_dynamics import Dynamics
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse


class EqualizerTests(unittest.TestCase):
    def test_manual_band_centres_ranges_and_flat_transparency(self):
        self.assertEqual(
            EQ_MODELS["kenwood"].bands, (60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000)
        )
        self.assertEqual(EQ_MODELS["kenwood"].limit * EQ_MODELS["kenwood"].step_db, 9)
        self.assertEqual(tuple(EQ_MODELS), ("kenwood",))
        x = np.random.default_rng(401).normal(0, 0.01, (4000, 2)).astype(np.float32)
        for model, spec in EQ_MODELS.items():
            np.testing.assert_array_equal(graphic_tone(x, 48000, model, (0,) * len(spec.bands)), x)

    def test_eq_centre_boost_and_cut_reach_requested_db(self):
        t = np.arange(48000) / 48000
        x = np.repeat((0.02 * np.sin(2 * np.pi * 1000 * t))[:, None], 2, axis=1).astype(np.float32)
        for gain in (-6, 6):
            gains = (0, 0, 0, 0, gain, 0, 0, 0, 0)
            y = graphic_tone(x, 48000, "kenwood", gains)
            measured = 20 * np.log10(np.linalg.norm(y[8000:]) / np.linalg.norm(x[8000:]))
            self.assertAlmostEqual(float(measured), gain, places=3)

    def test_sfc_change_preserves_eq_and_compression(self):
        settings = Settings(
            eq_mode="User", eq_gains=(0, 0, 0, 0, 3, 0, 0, 0, 0), compression=2, bass_db=2
        )
        updated = with_preset(settings, "k_studio")
        self.assertEqual(updated.eq_gains, settings.eq_gains)
        self.assertEqual(updated.compression, 2)
        self.assertEqual(updated.bass_db, 2)

    def test_sfc_bypass_still_applies_independent_eq(self):
        h, _ = matrix_impulse(
            Settings(preset_key="k_bypass", eq_gains=(0, 0, 0, 0, 6, 0, 0, 0, 0)), 48000
        )
        self.assertGreater(np.linalg.norm(h[1:, :2]), 0.01)
        np.testing.assert_array_equal(h[:, 2:], 0)

    def test_narrow_bluetooth_formats_skip_unrepresentable_upper_bands(self):
        x = np.ones((1000, 2), np.float32) * 0.01
        y = graphic_tone(x, 8000, "kenwood", (0, 0, 0, 0, 0, 0, 9, 9, 9))
        np.testing.assert_array_equal(x, y)


class LiveFilterTests(unittest.TestCase):
    def write(self, root, impulse, generation, rate=48000, compression=0, match=0):
        path = root / f"test_{generation}.bin"
        path.write_bytes(
            struct.pack(
                "<8s6I", b"CDLFIR5\0", 2500, rate, len(impulse), compression, match, generation
            )
            + np.asarray(impulse, dtype="<f4").tobytes()
        )
        return path

    def test_live_convolution_matches_offline_with_variable_blocks_and_eq(self):
        for rate in (8000, 16000, 44100, 48000, 96000):
            with self.subTest(rate=rate), tempfile.TemporaryDirectory() as directory:
                settings = Settings(
                    preset_key="k_studio",
                    bass_db=2,
                    eq_gains=(0, 0, 0, 0, 3, 0, 0, 0, 0),
                    compression=2,
                )
                h, _ = matrix_impulse(settings, rate)
                path = Path(directory) / "initial.bin"
                path.write_bytes(snapshot(settings, rate, True, 1))
                x = np.random.default_rng(142).normal(0, 0.03, (rate, 2)).astype(np.float32)
                linear = np.column_stack(
                    [
                        fftconvolve(x[:, 0], h[:, 0])[: len(x)]
                        + fftconvolve(x[:, 1], h[:, 2])[: len(x)],
                        fftconvolve(x[:, 1], h[:, 1])[: len(x)]
                        + fftconvolve(x[:, 0], h[:, 3])[: len(x)],
                    ]
                ).astype(np.float32)
                with Dynamics(rate, compression=2, match=False) as d:
                    expected = d.process(linear, reference=x)
                    delay = d.effect.initialDelay
                with LiveProcessor(rate) as a, LiveProcessor(rate) as b:
                    self.assertTrue(a.load(path))
                    self.assertTrue(b.load(path))
                    warm = np.zeros(((rate // 512 + 2) * 512, 2), np.float32)
                    a.process(warm)
                    b.process(warm)
                    source = np.pad(x, ((0, 1024 + delay), (0, 0)))
                    first = a.process(source, 127)
                    second = b.process(source, 997)
                    np.testing.assert_array_equal(first, second)
                    convolution_delay = a.effect.initialDelay - delay
                    np.testing.assert_allclose(
                        first[convolution_delay : convolution_delay + len(x)],
                        expected,
                        atol=3e-6,
                        rtol=5e-4,
                    )
                    self.assertEqual(a.generation, 1)

    def test_switch_to_long_delay_retains_history_and_never_inserts_silence(self):
        with tempfile.TemporaryDirectory() as directory, LiveProcessor() as p:
            root = Path(directory)
            dry = np.array([[1, 1, 0, 0]], np.float32)
            lag = np.zeros((9001, 4), np.float32)
            lag[9000, :2] = 1
            self.assertTrue(p.load(self.write(root, dry, 1)))
            constant = np.tile([0.04, 0.02], (48000, 1)).astype(np.float32)
            p.process(constant)
            self.assertTrue(p.load(self.write(root, lag, 2)))
            y = p.process(constant, 127)
            self.assertGreater(float(y[:, 0].min()), 0.0399)
            np.testing.assert_allclose(y[:, 1], y[:, 0] * 0.5, atol=2e-7)
            self.assertEqual(p.generation, 2)

    def test_pending_changes_coalesce_and_corrupt_snapshot_keeps_old_audio(self):
        with tempfile.TemporaryDirectory() as directory, LiveProcessor() as p:
            root = Path(directory)
            for generation, gain in [(1, 0.8), (2, 0.6), (3, 0.4)]:
                self.assertTrue(
                    p.load(self.write(root, np.array([[gain, gain, 0, 0]]), generation))
                )
            y = p.process(np.full((48000, 2), 0.05, np.float32))
            self.assertEqual(p.generation, 3)
            np.testing.assert_allclose(y[-5000:], 0.02, atol=2e-7)
            bad = root / "invalid.bin"
            bad.write_bytes(b"invalid")
            self.assertFalse(p.load(bad))
            np.testing.assert_allclose(
                p.process(np.full((5000, 2), 0.05, np.float32)), 0.02, atol=2e-7
            )

    def test_overload_and_nonfinite_input_are_safe_during_transition(self):
        with tempfile.TemporaryDirectory() as directory, LiveProcessor() as p:
            impulse = np.array([[8, 8, 0, 0]], np.float32)
            p.load(self.write(Path(directory), impulse, 1))
            x = np.random.default_rng(541).normal(0, 3, (48000, 2)).astype(np.float32)
            x[2000] = [np.nan, np.inf]
            y = p.process(x)
            self.assertTrue(np.isfinite(y).all())
            self.assertLessEqual(float(np.max(np.abs(y))), 0.940002)


if __name__ == "__main__":
    unittest.main()
