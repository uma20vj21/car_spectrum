import sys
import unittest

import numpy as np


from car_dsp_lab.processing.native_dynamics import Dynamics


@unittest.skipUnless(sys.platform == "win32", "Windows DLL")
class DynamicsTests(unittest.TestCase):
    def test_level_matcher_matches_reference_rms_and_retains_stereo_ratio(self):
        rng = np.random.default_rng(724)
        x = rng.normal(0, 0.05, (48000 * 3, 2)).astype(np.float32)
        x[:, 1] = x[:, 0] * 0.4
        for rate in (44100, 48000, 96000):
            a, b = Dynamics(rate, match=True), Dynamics(rate, match=True)
            try:
                first = a.process(x * 3, 127, reference=x)
                second = b.process(x * 3, 1024, reference=x)
                np.testing.assert_array_equal(first, second)
                delay = a.effect.initialDelay
                measured = first[delay:][-rate:]
                reference = x[:-delay][-rate:]
                self.assertLess(
                    abs(20 * np.log10(np.linalg.norm(measured) / np.linalg.norm(reference))), 0.15
                )
                np.testing.assert_allclose(measured[:, 1], measured[:, 0] * 0.4, atol=1e-7)
            finally:
                a.close()
                b.close()

    def test_silence_preserves_reverberation_tail(self):
        n = 48000 * 3
        t = np.arange(n) / 48000
        effect = np.repeat((0.06 * np.sin(2 * np.pi * 400 * t))[:, None], 2, axis=1).astype(
            np.float32
        )
        ref = effect.copy()
        ref[48000:] = 0
        with Dynamics(match=True) as p:
            y = p.process(effect, reference=ref)
            delay = p.effect.initialDelay
        # The source stops; a room tail must not be gated by silent reference.
        np.testing.assert_allclose(y[delay:], effect[:-delay], atol=1e-7)

    def test_level_matching_and_limiter_together_protect_overload(self):
        x = np.random.default_rng(932).normal(0, 0.8, (48000 * 3, 2)).astype(np.float32)
        x[:, 1] = x[:, 0] * 0.4
        with Dynamics(match=True) as p:
            y = p.process(x * 5, reference=x)
        self.assertTrue(np.isfinite(y).all())
        self.assertLessEqual(float(np.max(np.abs(y))), 0.940001)
        np.testing.assert_allclose(y[:, 1], y[:, 0] * 0.4, atol=2e-7)

    def test_stereo_lookahead_is_block_size_independent_and_preserves_quiet_audio(self):
        x = np.random.default_rng(842).normal(0, 0.1, (25000, 2)).astype(np.float32)
        for rate in (44100, 48000, 96000, 192000):
            a, b = Dynamics(rate), Dynamics(rate)
            try:
                first, second = a.process(x, 127), b.process(x, 1024)
                np.testing.assert_array_equal(first, second)
                delay = a.effect.initialDelay
                np.testing.assert_array_equal(first[:delay], 0)
                np.testing.assert_allclose(first[delay:], x[:-delay], atol=1e-7)
            finally:
                a.close()
                b.close()

    def test_full_scale_overload_has_linked_stereo_peak_protection(self):
        x = np.random.default_rng(931).normal(0, 2, (30000, 2)).astype(np.float32)
        x[:, 1] = x[:, 0] * 0.4
        p = Dynamics()
        try:
            y = p.process(x)
            self.assertTrue(np.isfinite(y).all())
            self.assertLessEqual(float(np.max(np.abs(y))), 0.940001)
            np.testing.assert_allclose(y[:, 1], y[:, 0] * 0.4, atol=2e-7)
        finally:
            p.close()

    def test_compression_lifts_quiet_passages_without_changing_loud_audio(self):
        t = np.arange(48000 * 2) / 48000
        for step in (0, 1, 2, 3):
            for peak in (.001, .6, 1e-6):
                x = (peak * np.sin(2*np.pi*1000*t)).astype(np.float32)
                stereo = np.column_stack((x, x * .4))
                with Dynamics(compression=step) as processor:
                    y = processor.process(stereo)
                    delay = processor.effect.initialDelay
                reference = stereo[-48000-delay:-delay]
                actual = y[-48000:]
                gain_db = 20*np.log10(np.linalg.norm(actual)/np.linalg.norm(reference))
                self.assertAlmostEqual(float(gain_db), step*3 if peak == .001 else 0, delta=.04)
                np.testing.assert_allclose(actual[:,1], actual[:,0]*.4, atol=2e-7)

    def test_nan_and_infinity_never_escape_into_output(self):
        x = np.zeros((3000, 2), dtype=np.float32)
        x[40:44] = np.array([[np.nan, np.inf], [-np.inf, np.nan], [3, 0.2], [0.1, 2]])
        p = Dynamics()
        try:
            y = p.process(x)
            self.assertTrue(np.isfinite(y).all())
            self.assertLessEqual(float(np.max(np.abs(y))), 0.940001)
        finally:
            p.close()
