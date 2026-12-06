import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve

from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.models.windows_output import DefaultEndpoint
from car_dsp_lab.processing.demo_audio import make_demo
from car_dsp_lab.processing.file_renderer import render_audio
from car_dsp_lab.processing.native_dynamics import Dynamics
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse, render_config
from car_dsp_lab.windows.configuration_store import INCLUDE, ConfigStore


class InsertTests(unittest.TestCase):
    def test_file_preview_and_insert_match_with_crossfeed_eq_position_and_compression(self):
        rng = np.random.default_rng(751)
        x = rng.normal(0, 0.06, (48000, 2)).astype(np.float32)
        for step, position in enumerate(("All", "Front Left", "Front Right", "Rear")):
            settings = replace(
                Settings(), position=position, bass_db=4, treble_db=-3, compression=step
            )
            h, _ = matrix_impulse(settings, 48000)
            _, sample = render_audio(x, settings)
            reference = np.pad(x, ((0, len(sample) - len(x)), (0, 0)))
            linear = np.column_stack(
                [
                    fftconvolve(reference[:, 0], h[:, 0])[: len(reference)]
                    + fftconvolve(reference[:, 1], h[:, 2])[: len(reference)],
                    fftconvolve(reference[:, 1], h[:, 1])[: len(reference)]
                    + fftconvolve(reference[:, 0], h[:, 3])[: len(reference)],
                ]
            )
            with Dynamics(compression=step, match=False) as processor:
                delay = processor.effect.initialDelay
                actual = processor.process(linear, block=480, reference=reference)[delay:]
            np.testing.assert_allclose(actual, sample[:-delay], atol=3e-7, rtol=1e-5)

    def test_hall_has_unity_direct_and_controlled_late_field(self):
        from car_dsp_lab.processing.bass_boost import bass_impulse
        h, gain = matrix_impulse(Settings(early_pct=0, echo_pct=0), 48000)
        bass = bass_impulse(2, 48000)
        expected = gain * (1 + bass[0])
        np.testing.assert_allclose(h[0], [expected, expected, 0, 0], atol=5e-8)
        h[:len(bass), :2] -= (bass * gain)[:, None]
        for column in range(4):
            self.assertAlmostEqual(float(np.linalg.norm(h[1:, column])),
                                   1.05 * .78 * .18 * 2.5 * gain, places=5)
        self.assertEqual(gain, 1)

    def test_demo_keeps_stereo_spread_without_excessive_level_change(self):
        x = make_demo(6)
        _, y = render_audio(x, Settings())
        y = y[48000 * 2 : len(x)]
        reference = x[48000 * 2 :]
        rms_ratio = np.linalg.norm(y) / np.linalg.norm(reference)
        self.assertGreater(rms_ratio, 0.7)
        # Mid now has 2.5 times the reflection amplitude; unity dry + added field
        # may raise RMS, but must remain below +5 dB and retain stereo spread.
        self.assertLess(rms_ratio, 10 ** (5 / 20))
        mid, side = y.mean(axis=1), (y[:, 0] - y[:, 1]) * 0.5
        reference_mid = reference.mean(axis=1)
        reference_side = (reference[:, 0] - reference[:, 1]) * 0.5
        self.assertGreater(
            np.linalg.norm(side) / np.linalg.norm(mid),
            np.linalg.norm(reference_side) / np.linalg.norm(reference_mid) * 0.85,
        )

    def test_all_insert_presets_protect_peaks_at_maximum_controls(self):
        x = np.random.default_rng(765).uniform(-0.9, 0.9, (48000, 2)).astype(np.float32)
        for key in PRESETS:
            with self.subTest(preset=key):
                _, y = render_audio(
                    x,
                    Settings(
                        preset_key=key,
                        room="Large",
                        early_pct=200,
                        late_pct=200,
                        echo_pct=200,
                        rear_pct=200,
                        bass_db=6,
                        treble_db=6,
                        compression=3,
                    ),
                )
                self.assertTrue(np.isfinite(y).all())
                self.assertLessEqual(float(np.max(np.abs(y))), 0.940001)

    def test_bypass_has_no_crossfeed_or_tail(self):
        impulse, gain = matrix_impulse(Settings(preset_key="k_bypass"), 48000)
        np.testing.assert_array_equal(impulse, np.array([[1, 1, 0, 0]], dtype=np.float32))
        self.assertEqual(gain, 1)

    def test_graph_targets_only_default_endpoint_and_has_no_capture_or_replay(self):
        endpoint = "{0.0.0.00000000}.{59557360-27d1-4a31-b782-14e3571765d6}"
        config = render_config(
            endpoint, 44100, "test.wav", Path("C:/Test DSP/dynamics.dll"), Settings(), True, 0.5
        )
        self.assertIn("Device: {59557360-27d1-4a31-b782-14e3571765d6}", config)
        self.assertIn("If: sampleRate == 44100", config)
        self.assertIn("Copy: CDL_OUT_L=CDL_LL+CDL_LR CDL_OUT_R=CDL_RR+CDL_RL", config)
        self.assertIn("Copy: CDL_REF_L=CDL_OUT_L CDL_REF_R=CDL_OUT_R", config)
        self.assertIn("Channel: CDL_OUT_L CDL_OUT_R CDL_REF_L CDL_REF_R", config)
        self.assertIn("Match 0", config)
        self.assertIn(
            'Library "C:\\Test DSP\\dynamics.dll"',
            config if os.name == "nt" else config.replace("/", "\\"),
        )

    def test_config_preserves_existing_filters_and_restores_pass_through(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "config"
            root.mkdir()
            runtime = Path(directory) / "runtime"
            original = b"Preamp: -3 dB\nFilter: ON PK Fc 900 Hz Gain 1 dB Q 1\n"
            (root / "config.txt").write_bytes(original)
            store = ConfigStore(root, runtime)
            store.attach()
            self.assertEqual((store.directory / "config_before_car_dsp.txt").read_bytes(), original)
            self.assertTrue((root / "config.txt").read_bytes().startswith(original))
            endpoint = DefaultEndpoint(
                "{0.0.0.00000000}.{59557360-27d1-4a31-b782-14e3571765d6}", "test", 48000, 2
            )
            store.publish(endpoint, Settings(), True)
            self.assertIn("VSTPlugin:", store.active.read_text())
            before = {
                p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in root.rglob("*")
                if p.is_file()
            }
            store.publish(endpoint, replace(Settings(), preset_key="k_church"), True)
            self.assertEqual(
                {
                    p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns)
                    for p in root.rglob("*")
                    if p.is_file()
                },
                before,
            )
            store.publish(endpoint, Settings(), False)
            self.assertEqual(
                {
                    p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns)
                    for p in root.rglob("*")
                    if p.is_file()
                },
                before,
            )
            self.assertTrue((runtime / "live_48000.bin").exists())
            store.release()
            self.assertNotIn("VSTPlugin:", store.active.read_text())
            # Late UI update cannot reactivate effects after shutdown.
            store.publish(endpoint, Settings(), True)
            self.assertNotIn("VSTPlugin:", store.active.read_text())
            store.attach()
            self.assertEqual((root / "config.txt").read_text().count(INCLUDE), 1)
            other = ConfigStore(root, runtime)
            with self.assertRaises(RuntimeError):
                other.attach()
            store.release()

    def test_guardian_restores_pass_through_when_pipe_owner_exits(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(Path(directory) / "config", Path(directory) / "runtime")
            store.root.mkdir()
            store.attach()
            store.active.write_text("Preamp: -12 dB\n")
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "car_dsp_lab.windows.guardian",
                    str(store.root),
                    store.token,
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            _, stderr = process.communicate(timeout=20)
            self.assertEqual(process.returncode, 0, stderr)
            self.assertFalse(store.owner.exists())
            self.assertNotIn("Preamp:", store.active.read_text())
