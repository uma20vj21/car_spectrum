"""Bass isolation, new display choices and metadata lifecycle regressions."""

import struct
import time
import unittest

import numpy as np

from car_dsp_lab.models.display_settings import DisplaySettings
from car_dsp_lab.models.equalizer import EQ_MODELS
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.processing.file_renderer import render_audio
from car_dsp_lab.processing.live_filters import snapshot
from car_dsp_lab.processing.spectrum import Spectrum
from car_dsp_lab.windows.media import MediaMonitor


class AudioQualityTests(unittest.TestCase):
    def test_bass_boost_keeps_absolute_treble_gain_in_preview_and_live_snapshot(self):
        rate = 48000
        t = np.arange(rate * 3) / rate
        mono = 0.03 * (np.sin(2 * np.pi * 60 * t) + np.sin(2 * np.pi * 8000 * t))
        source = np.repeat(mono[:, None], 2, axis=1).astype(np.float32)
        settings = Settings(preset_key="k_bypass", eq_mode="User", eq_gains=(9,) + (0,) * 8)
        original, effected = render_audio(source, settings)

        def amplitude(signal, frequency):
            piece = signal[rate : rate * 2, 0]
            return abs(np.dot(piece, np.exp(-2j * np.pi * frequency * t[:rate]))) * 2 / rate

        bass_db = 20 * np.log10(amplitude(effected, 60) / amplitude(original, 60))
        treble_db = 20 * np.log10(amplitude(effected, 8000) / amplitude(original, 8000))
        self.assertAlmostEqual(bass_db, 9, delta=0.02)
        self.assertAlmostEqual(treble_db, 0, delta=0.02)
        header = struct.unpack("<8s6I", snapshot(settings, rate, True, 1)[:32])
        self.assertEqual(header[5], 0)
        spec = EQ_MODELS["kenwood"]
        self.assertEqual(spec.limit * spec.step_db, 9)
        self.assertTrue({"Rock", "Pops", "Dance", "Vocal", "Flat"} <= set(spec.presets))

    def test_crosslight_channels_are_independently_selectable(self):
        display = DisplaySettings().update(
            {"mode": "custom", "blue_pattern": 6, "white_pattern": 6}
        )
        self.assertEqual((display.blue_pattern, display.white_pattern), (6, 6))
        for value in (-1, 7, True, 1.5):
            with self.assertRaises(ValueError):
                display.update({"white_pattern": value})

    def test_spectrum_does_not_cancel_opposite_phase_stereo(self):
        t = np.arange(4096) / 48000
        x = 0.1 * np.sin(2 * np.pi * 1000 * t)
        levels, peak = Spectrum(bands=16, size=4096, mirrored=False).levels(
            np.column_stack((x, -x)), 48000
        )
        self.assertEqual(len(levels), 16)
        self.assertGreater(max(levels), 0.5)
        self.assertGreater(peak, 0.09)

    def test_media_disappearance_clears_stale_song(self):
        monitor = MediaMonitor()
        monitor.value = {"available": True, "title": "曲名", "position": 32}
        monitor.received = time.monotonic()
        self.assertEqual(monitor.state()["title"], "曲名")
        monitor.received -= 4
        self.assertFalse(monitor.state()["available"])
        monitor.close()
