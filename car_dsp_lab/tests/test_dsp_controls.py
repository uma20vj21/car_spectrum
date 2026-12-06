"""Manual semantics and objective DSP regressions (no physical-device claims)."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scipy.signal import freqz

from car_dsp_lab.controllers.backend import dispatch
from car_dsp_lab.controllers.lab_controller import LabController
from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.bass_boost import bass_impulse
from car_dsp_lab.processing.native_dynamics import Dynamics
from car_dsp_lab.processing.positioning import _position_direct
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse


class DspControlTests(unittest.TestCase):
    def test_defaults_bypass_constraints_persistence_and_separate_off(self):
        with tempfile.TemporaryDirectory() as folder, patch(
            'car_dsp_lab.controllers.lab_controller.PROJECT_ROOT', Path(folder)
        ):
            lab = LabController(capture=False)
            try:
                self.assertEqual((lab.settings.nuance, lab.settings.dbb_step, lab.settings.compression), ('Mid', 2, 0))
                lab.update_settings({'preset_key': 'k_hall', 'nuance': 'High', 'dbb_step': 3,
                                     'position': 'Front Right', 'compression': 2})
                saved = lab.settings
                dispatch(lab, 'dsp_off', {})
                self.assertEqual(lab.settings, saved)
                effective = lab.selection.effective(saved)
                self.assertEqual((effective.preset_key, effective.position, effective.compression), ('k_bypass', 'All', 0))
                dispatch(lab, 'dsp_cycle', {})
                self.assertEqual(lab.settings, saved)
                self.assertTrue(lab.selection.dsp_enabled)
                lab.update_settings({'preset_key': 'k_bypass'})
                self.assertTrue(lab.selection.dsp_enabled)
                for change in ({'nuance': 'Low'}, {'dbb_step': 1}):
                    with self.assertRaises(ValueError):
                        lab.update_settings(change)
                lab.update_settings({'compression': 3})  # independent of SFC Bypass
                with self.assertRaises(ValueError):
                    lab.update_settings({'dbb_step': 4})
                restored = LabController(capture=False)
                try:
                    self.assertEqual(restored.settings, lab.settings)
                finally:
                    restored.close()
            finally:
                lab.close()

    def test_sfc_levels_change_only_wet_gain_and_preserve_direct_attack(self):
        for key in PRESETS:
            if key == 'k_bypass':
                continue
            responses = [matrix_impulse(Settings(preset_key=key, nuance=level), 16000)[0]
                         for level in ('Low', 'Mid', 'High')]
            # Cross paths contain the SFC alone; bass restoration is stereo diagonal.
            for response, ratio in zip(responses, (.4, 1, 1.6)):
                np.testing.assert_allclose(response[:, 2:], responses[1][:, 2:] * ratio,
                                           rtol=2e-6, atol=1e-8)
                np.testing.assert_allclose(response[0], responses[1][0], atol=1e-7)

    def test_dbb_widens_bandwidth_with_same_dc_gain_and_no_bypass_effect(self):
        responses = []
        for step in (1, 2, 3):
            _, response = freqz(bass_impulse(step, 48000), worN=np.array([0, 70, 140, 280, 1000]), fs=48000)
            self.assertAlmostEqual(abs(response[0]), .2, places=6)
            responses.append(abs(response))
        self.assertTrue(np.all(np.diff(responses, axis=0)[:, 1:] > 0))
        a, _ = matrix_impulse(Settings(preset_key='k_bypass', dbb_step=1), 48000)
        b, _ = matrix_impulse(Settings(preset_key='k_bypass', dbb_step=3), 48000)
        np.testing.assert_array_equal(a, b)

    def test_positions_use_timing_without_channel_volume_emphasis(self):
        unit = np.zeros((20, 2)); unit[0] = 1
        left = _position_direct(unit, 100, 48000, 'Front Left')
        right = _position_direct(unit, 100, 48000, 'Front Right')
        np.testing.assert_array_equal(left, right[:, ::-1])
        np.testing.assert_array_equal(left.sum(axis=0), [1, 1])
        self.assertGreater(np.argmax(right[:, 1]), np.argmax(right[:, 0]))
        positions = ['All', 'Front Right', 'Front Left', 'Front', 'Rear']
        curves = [matrix_impulse(Settings(position=p), 16000)[0] for p in positions]
        for i, curve in enumerate(curves):
            for other in curves[:i]:
                self.assertTrue(curve.shape != other.shape or not np.array_equal(curve, other))
        all_small, _ = matrix_impulse(Settings(room='Small'), 16000)
        all_large, _ = matrix_impulse(Settings(room='Large'), 16000)
        np.testing.assert_array_equal(all_small, all_large)

    def test_compression_transition_and_block_size_do_not_clip_or_move_stereo(self):
        for rate in (16000, 44100, 48000, 96000):
            t = np.arange(rate * 2) / rate
            x = np.sin(2*np.pi*500*t) * np.where(t < 1, .003, .8)
            stereo = np.column_stack((x, x*.3)).astype(np.float32)
            with Dynamics(rate, 3) as a, Dynamics(rate, 3) as b:
                first, second = a.process(stereo, 127), b.process(stereo, 1024)
                np.testing.assert_array_equal(first, second)
                self.assertLessEqual(np.max(abs(first)), .940001)
                np.testing.assert_allclose(first[:, 1], first[:, 0]*.3, atol=3e-7)
                delay = a.effect.initialDelay
                np.testing.assert_allclose(first[-rate//2:], stereo[-rate//2-delay:-delay], atol=3e-7)


if __name__ == '__main__':
    unittest.main()
