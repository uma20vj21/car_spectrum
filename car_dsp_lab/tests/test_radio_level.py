import unittest

import numpy as np
from scipy.signal import resample_poly

from car_dsp_lab.audio.radio_level import RadioLeveler


def feed(leveler, data):
    return np.concatenate([leveler.process(data[i:i + 1024])
                           for i in range(0, len(data), 1024)])


def tone(seconds=5, amplitude=.1):
    mono = amplitude * np.sin(np.arange(round(seconds * 48000)) * 2 * np.pi * 1000 / 48000)
    return np.column_stack((mono, mono)).astype(np.float32)


class RadioLevelTests(unittest.TestCase):
    def test_37_db_input_difference_converges_to_one_level(self):
        levels = []
        for amplitude in [.01, .1, .7]:
            out = feed(RadioLeveler(), tone(amplitude=amplitude))
            rms = np.sqrt(np.mean(out[48000:].astype(np.float64) ** 2))
            levels.append(20 * np.log10(rms))
        self.assertLess(max(levels) - min(levels), .1)
        # BS.1770's full-scale 1 kHz mono sine is -3.01 LKFS; two identical
        # stereo channels add 3.01, so -18 LUFS corresponds to -21.01 dBFS RMS.
        for level in levels:
            self.assertAlmostEqual(level, -21.01, delta=.2)

    def test_silence_and_low_noise_do_not_drive_gain_up(self):
        leveler = RadioLeveler()
        silence = feed(leveler, np.zeros((48000 * 4, 2), np.float32))
        self.assertEqual(float(abs(silence).max()), 0)
        quiet = tone(amplitude=1e-5)
        out = feed(leveler, quiet)
        self.assertLessEqual(float(abs(out).max()), 1.01e-5)
        self.assertEqual(leveler.gain_db, 0)

    def test_sudden_loud_programme_preserves_peak_headroom(self):
        data = np.concatenate((tone(2, .01), tone(3, .95)))
        out = feed(RadioLeveler(), data)
        self.assertTrue(np.isfinite(out).all())
        self.assertLessEqual(float(abs(out).max()), .851)
        self.assertLessEqual(float(abs(resample_poly(out, 4, 1, axis=0)).max()), .9)

    def test_stereo_balance_is_not_modified(self):
        data = tone(amplitude=.03)
        data[:, 1] *= -.35
        out = feed(RadioLeveler(), data)
        np.testing.assert_allclose(out[:, 1], -.35 * out[:, 0], atol=2e-7)

    def test_invalid_pcm_never_enters_the_meter(self):
        for data in [np.ones((32, 1)), np.full((32, 2), np.nan)]:
            with self.assertRaises(ValueError):
                RadioLeveler().process(data)


if __name__ == '__main__':
    unittest.main()
