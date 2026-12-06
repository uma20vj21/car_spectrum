import unittest

import numpy as np
from scipy.signal import fftconvolve

from car_dsp_lab.common.audio_constants import BLOCK, TARGET_RATE
from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.convolution import PartitionedConvolver
from car_dsp_lab.processing.streaming_processor import StreamingDSP


class StreamingProcessingTests(unittest.TestCase):
    def test_partitioned_convolution_matches_direct_fir_across_blocks(self):
        rng = np.random.default_rng(42)
        ir = rng.normal(0, 0.01, (BLOCK * 4 + 17, 2)).astype(np.float32)
        source = rng.normal(0, 0.1, BLOCK * 8).astype(np.float32)
        conv = PartitionedConvolver(ir)
        streamed = np.concatenate(
            [conv.process(source[i : i + BLOCK]) for i in range(0, len(source), BLOCK)]
        )
        expected = np.column_stack([fftconvolve(source, ir[:, c])[: len(source)] for c in range(2)])
        np.testing.assert_allclose(streamed, expected, atol=3e-6)

    def test_bypass_is_identical_and_later_blocks_keep_reverb_tail(self):
        bypass = StreamingDSP(Settings(preset_key="k_bypass"))
        x = np.ones((BLOCK, 2), dtype=np.float32) * 0.25
        dry, wet = bypass.process(x)
        np.testing.assert_array_equal(dry, wet)
        hall = StreamingDSP(Settings(preset_key="k_hall"))
        impulse = np.zeros_like(x)
        impulse[0] = 0.6
        hall.process(impulse)
        tail = np.concatenate([hall.process(np.zeros_like(x))[1] for _ in range(70)])
        self.assertGreater(float(np.linalg.norm(tail)), 0.001)
        self.assertTrue(np.isfinite(tail).all())
        self.assertLessEqual(float(np.max(np.abs(tail))), 0.98)

    def test_studio_has_reflections_without_long_tail(self):
        studio = StreamingDSP(Settings(preset_key="k_studio"))
        impulse = np.zeros((BLOCK, 2), dtype=np.float32)
        impulse[0] = 0.5
        responses = [studio.process(impulse)[1]]
        responses.extend(studio.process(np.zeros_like(impulse))[1] for _ in range(45))
        output = np.concatenate(responses)
        self.assertGreater(
            float(np.max(abs(output[int(0.02 * TARGET_RATE) : int(0.12 * TARGET_RATE)]))), 0.0001
        )
        self.assertLess(float(np.max(abs(output[int(0.3 * TARGET_RATE) :]))), 1e-6)

    def test_invalid_live_input_is_rejected(self):
        dsp = StreamingDSP(Settings(preset_key="k_bypass"))
        with self.assertRaises(ValueError):
            dsp.process(np.zeros((BLOCK, 1), np.float32))
        source = np.zeros((BLOCK, 2), np.float32)
        source[3, 1] = np.nan
        with self.assertRaises(ValueError):
            dsp.process(source)

    def test_all_presets_remain_finite_at_maximum_controls(self):
        source = np.random.default_rng(10).uniform(-0.8, 0.8, (BLOCK, 2)).astype(np.float32)
        for key in PRESETS:
            with self.subTest(preset=key):
                dsp = StreamingDSP(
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
                    )
                )
                for _ in range(12):
                    dry, wet = dsp.process(source)
                    self.assertTrue(np.isfinite(wet).all())
                    self.assertLessEqual(float(np.max(abs(wet))), 0.980001)
