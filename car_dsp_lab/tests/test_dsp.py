import unittest

import numpy as np

from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.processing.audio_formats import to_stereo_48k
from car_dsp_lab.processing.demo_audio import make_demo
from car_dsp_lab.processing.file_renderer import render_audio


class SoundFieldTests(unittest.TestCase):
    def setUp(self):
        self.impulse = np.zeros((int(0.4 * TARGET_RATE), 2), dtype=np.float32)
        self.impulse[100, :] = 0.5

    def test_studio_has_early_reflections_but_no_long_tail(self):
        _, out = render_audio(self.impulse, Settings(preset_key="k_studio"))
        self.assertGreater(
            np.max(np.abs(out[int(0.02 * TARGET_RATE) : int(0.12 * TARGET_RATE)])), 0.0001
        )
        self.assertLess(np.max(np.abs(out[int(0.3 * TARGET_RATE) :])), 1e-7)

    def test_concert_hall_and_church_have_long_tails(self):
        _, hall = render_audio(self.impulse, Settings(preset_key="k_hall"))
        _, church = render_audio(self.impulse, Settings(preset_key="k_church"))
        self.assertGreater(
            np.max(np.abs(hall[int(0.4 * TARGET_RATE) : int(1.2 * TARGET_RATE)])), 0.00001
        )
        self.assertGreater(
            np.max(np.abs(church[int(1.6 * TARGET_RATE) : int(2.5 * TARGET_RATE)])), 0.000001
        )

    def test_bypass_matches_original_and_peak_is_safe(self):
        demo = make_demo(1)
        dry, wet = render_audio(demo, Settings(preset_key="k_bypass"))
        np.testing.assert_array_equal(dry, wet)
        self.assertLessEqual(np.max(np.abs(wet)), 0.97)

    def test_bypass_protects_float_audio_above_full_scale(self):
        x = np.full((1024, 2), 2.0, np.float32)
        dry, wet = render_audio(x, Settings(preset_key="k_bypass"))
        np.testing.assert_array_equal(dry, wet)
        self.assertLessEqual(float(np.max(abs(wet))), 0.970001)

    def test_nuance_high_has_more_late_energy_than_low(self):
        _, low = render_audio(self.impulse, Settings(preset_key="k_hall", nuance="Low"))
        _, high = render_audio(self.impulse, Settings(preset_key="k_hall", nuance="High"))
        segment = slice(int(0.3 * TARGET_RATE), int(0.9 * TARGET_RATE))
        self.assertGreater(np.linalg.norm(high[segment]), np.linalg.norm(low[segment]) * 1.2)

    def test_mono_44100_resamples_to_stereo_48000(self):
        mono = np.ones(4410, dtype=np.float32) * 0.1
        result = to_stereo_48k(mono, 44100)
        self.assertEqual(result.shape, (4800, 2))
        self.assertTrue(np.isfinite(result).all())


if __name__ == "__main__":
    unittest.main()
