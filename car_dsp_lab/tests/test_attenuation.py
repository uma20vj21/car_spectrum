"""ATT restoration, device changes and external volume ownership."""

import unittest
from unittest.mock import patch

import numpy as np

from car_dsp_lab.models.attenuation import Attenuation
from car_dsp_lab.processing.spectrum import Spectrum


def volume(db, endpoint="speaker-a"):
    return {"volume_available": True, "volume_id": endpoint,
            "volume_db": db, "volume_min_db": -96.0}


class AttenuationTests(unittest.TestCase):
    def test_toggle_reduces_amplitude_to_one_tenth_and_restores(self):
        att = Attenuation()
        endpoint, target, enabled = att.request(volume(-8))
        self.assertEqual((endpoint, target, enabled), ("speaker-a", -28, True))
        self.assertAlmostEqual(10 ** ((target + 8) / 20), 0.1)
        att.applied(volume(-8), volume(-28), enabled)
        self.assertTrue(att.active(volume(-28)))
        _, target, enabled = att.request(volume(-28))
        self.assertEqual((target, enabled), (-8, False))
        att.applied(volume(-28), volume(-8), enabled)
        self.assertFalse(att.active(volume(-8)))

    def test_external_change_is_respected_even_inside_poll_grace(self):
        att = Attenuation()
        with patch("car_dsp_lab.models.attenuation.time.monotonic", return_value=10):
            att.request(volume(-10))
        with patch("car_dsp_lab.models.attenuation.time.monotonic", return_value=10.4):
            _, target, enabled = att.request(volume(-20))
        self.assertEqual((target, enabled), (-40, True))
        self.assertEqual(att.records["speaker-a"].restore_db, -20)

    def test_device_switch_keeps_old_restoration_separate(self):
        att = Attenuation()
        att.request(volume(-10))
        att.observe(volume(-4, "speaker-b"))
        self.assertFalse(att.active(volume(-4, "speaker-b")))
        self.assertEqual(att.records["speaker-a"].restore_db, -10)
        att.request(volume(-4, "speaker-b"))
        self.assertEqual(att.records["speaker-b"].restore_db, -4)
        att.clear("speaker-a")
        self.assertTrue(att.active(volume(-24, "speaker-b")))

    def test_device_minimum_and_later_external_change(self):
        att = Attenuation()
        _, target, _ = att.request(volume(-90))
        self.assertEqual(target, -96)
        with patch("car_dsp_lab.models.attenuation.time.monotonic", return_value=1e12):
            att.observe(volume(-80))
        self.assertFalse(att.active(volume(-80)))

    def test_stereo_spectrum_pairs_share_energy_without_phase_cancellation(self):
        time = np.arange(4096) / 48000
        sine = np.sin(time * 2 * np.pi * 1000) * .2
        values, _ = Spectrum(9, 4096, mirrored=False, paired=True).levels(
            np.column_stack((sine, -sine)), 48000)
        self.assertEqual(values[::2], values[1::2])
        self.assertGreater(values[8], .7)
        self.assertEqual(np.argmax(values) // 2, 4)


if __name__ == "__main__":
    unittest.main()
