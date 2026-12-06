"""Audio causality and physical-dot regressions for Dragon and Circle Beams."""

import os
import unittest

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np

from car_dsp_lab.models.dpx9000 import State9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_contours import AudioContours9000
from car_dsp_lab.processing.dpx9000_modes import Patterns9000
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum


class AudioContourTests(unittest.TestCase):
    """Exercise actual FFT inputs and the public mode selection/render path."""

    @classmethod
    def setUpClass(cls):
        cls.config, _ = load_reference()

    def sound(self, hz, amplitude=0.12):
        """Generate a stereo tone in memory without an output or recording."""
        analysis = ReferenceSpectrum(self.config)
        mono = amplitude * np.sin(
            2 * np.pi * hz * np.arange(self.config.fft_size) / self.config.sample_rate
        )
        target = analysis.targets(np.column_stack((mono, -mono)))
        # The shared continuous spectrum is a height, rather than a second FFT.
        return target, analysis.surface_target * self.config.steps, analysis.atlas_target

    def update(self, patterns, sound, dt=1 / 60):
        """Push one deterministic analysis frame through the real shared updater."""
        target, surface, bands = sound
        heights = np.rint(target * self.config.steps).astype(int)
        patterns.advance(heights, target, dt, surface=surface, atlas_targets=bands)
        return heights

    def picture(self, patterns, sound, mode, elapsed=0):
        """Select a named mode, with red/white independent settings disabled."""
        target, _surface, _bands = sound
        heights = np.rint(target * self.config.steps).astype(int)
        return patterns.render(State9000(analyzer=mode, custom=False), elapsed,
                               heights, 0, target)

    def test_different_audio_changes_white_at_the_same_clock_time(self):
        for mode in (5, 8):
            with self.subTest(mode=mode):
                a, b = Patterns9000(self.config), Patterns9000(self.config)
                bass, treble = self.sound(100, 0.06), self.sound(8000, 0.25)
                for _ in range(60 if mode == 5 else 30):
                    self.update(a, bass)
                    self.update(b, treble)
                low, high = self.picture(a, bass, mode, 1), self.picture(b, treble, mode, 1)
                self.assertGreater(np.count_nonzero(low[1] != high[1]), 10)
                if mode == 5:
                    self.assertGreater(np.count_nonzero(low[0] != high[0]), 10)

    def test_loudness_changes_geometry_without_changing_lamp_brightness(self):
        for mode in (5, 8):
            a, b = Patterns9000(self.config), Patterns9000(self.config)
            quiet, loud = self.sound(100, 0.004), self.sound(100, 0.4)
            for _ in range(120 if mode == 5 else 30):
                self.update(a, quiet)
                self.update(b, loud)
            weak, strong = self.picture(a, quiet, mode), self.picture(b, loud, mode)
            self.assertFalse(np.array_equal(weak[1], strong[1]), mode)
            for picture in (*weak, *strong):
                self.assertTrue(set(np.unique(picture)).issubset({0, 1}))

    def test_constant_input_settles_instead_of_repeating_movie_poses(self):
        sound = self.sound(1000)
        patterns = Patterns9000(self.config)
        poses = set()
        red_poses = set()
        for tick in range(300):
            self.update(patterns, sound)
            red, white = self.picture(patterns, sound, 5, tick / 60)
            if tick >= 240:
                poses.add(white.tobytes())
                red_poses.add(red.tobytes())
        self.assertEqual(len(poses), 1)
        self.assertGreater(len(red_poses), 1)

        beams = Patterns9000(self.config)
        appeared = False
        for tick in range(600):
            self.update(beams, sound)
            _, white = self.picture(beams, sound, 8, tick / 60)
            if tick < 60:
                appeared |= bool(white.any())
            if tick >= 150:
                self.assertFalse(white.any(), tick)
        self.assertTrue(appeared)

    def test_rhythms_drive_new_positions_and_silence_finishes(self):
        low, high = self.sound(100), self.sound(8000)
        silence = (np.zeros(11), np.zeros(64), np.zeros(4))
        for mode in (5, 8):
            patterns = Patterns9000(self.config)
            for _ in range(90 if mode == 5 else 32):
                self.update(patterns, low)
            previous = self.picture(patterns, low, mode)[1]
            changed_at = None
            for step in range(1, 10):
                self.update(patterns, high)
                if not np.array_equal(previous, self.picture(patterns, high, mode)[1]):
                    changed_at = step / 60
                    break
            self.assertIsNotNone(changed_at)
            self.assertLessEqual(changed_at, 0.15)
            for _ in range(180):
                self.update(patterns, silence)
            red, white = self.picture(patterns, silence, mode)
            self.assertEqual(red.sum() + white.sum(), 0)
            self.update(patterns, low)
            self.assertGreater(self.picture(patterns, low, mode)[1].sum(), 0)

    def test_named_independent_scan_and_off_use_the_same_live_component(self):
        sound = self.sound(100)
        for mode in (5, 8):
            patterns = Patterns9000(self.config)
            for _ in range(32):
                heights = self.update(patterns, sound)
            expected = self.picture(patterns, sound, mode)
            self.assertTrue(expected[1].any(), mode)
            custom = State9000(custom=True, red=mode, white=mode)
            actual = patterns.render(custom, 4 * mode + 0.1, heights, 0, sound[0])
            for a, b in zip(expected, actual):
                np.testing.assert_array_equal(a, b)
            custom.red, custom.white = 11, 10
            scanned = patterns.render(custom, 4 * mode + 0.1, heights, 0, sound[0])
            self.assertEqual(scanned[0].sum(), 0)
            np.testing.assert_array_equal(scanned[1], expected[1])
            custom.white = 11
            self.assertEqual(patterns.render(custom, 1, heights, 0, sound[0])[1].sum(), 0)
            custom.red = 10
            np.testing.assert_array_equal(
                patterns.render(custom, 4 * mode + 0.1, heights, 0, sound[0])[0], expected[0]
            )

    def test_zero_deformation_preserves_every_measured_core(self):
        patterns = Patterns9000(self.config)
        # Retain the historical source-art helper as an extraction regression;
        # the live display now separates spectral white and transported red.
        contours = AudioContours9000(self.config, patterns.sequences)
        for art, name, second, bit in (
            (contours.dragon, "white_6", 2.0, 2),
            (contours.beams, "white_9", 1.0, 2),
            (contours.red, "red_6", 1.2, 1),
        ):
            expected = (patterns.sequences[name].at(second, loop=False) & bit) > 0
            actual = art.scaled(art.known_columns) if bit == 1 else art.shifted(art.centres)
            np.testing.assert_array_equal(actual, expected)

    def test_displaced_lines_keep_point_count_parity_and_bounds(self):
        contours = AudioContours9000(self.config, Patterns9000(self.config).sequences)
        yy, xx = np.indices((32, 64))
        for art in (contours.dragon, contours.beams):
            for desired in (np.full(64, -100), np.full(64, 100), np.linspace(-20, 50, 64)):
                mask = art.shifted(desired)
                # Points entering/leaving the glass are legitimate; the
                # original visible columns must never lose a contour core.
                self.assertGreaterEqual(np.count_nonzero(mask), art.reference_count)
                self.assertFalse(mask[(xx + yy) % 2 != 0].any())

    def test_dragon_does_not_lose_high_bands_outside_the_reference_pose(self):
        for hz in (100, 1000, 8000):
            patterns = Patterns9000(self.config)
            sound = self.sound(hz)
            for _ in range(180):
                self.update(patterns, sound)
            red, white = self.picture(patterns, sound, 5)
            # White responds at fixed spectral columns and preserves empty
            # columns. The discrete red passage has its own horizontal gaps.
            self.assertTrue(red.any())
            self.assertTrue(white.any())
            self.assertTrue(white[:25].any())

    def test_steady_audio_is_independent_of_render_framerate(self):
        pictures = []
        sound = self.sound(250)
        for fps in (30, 60, 120):
            patterns = Patterns9000(self.config)
            for _ in range(fps * 3):
                self.update(patterns, sound, 1 / fps)
            dragon = self.picture(patterns, sound, 5)
            beams = self.picture(patterns, sound, 8)
            pictures.append((dragon[0], dragon[1], beams[1]))
        for picture in pictures[1:]:
            for a, b in zip(pictures[0], picture):
                np.testing.assert_array_equal(a, b)


if __name__ == "__main__":
    unittest.main()
