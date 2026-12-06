"""Regressions for the user-approved stationary white / travelling red Dragon."""

import base64
import os
import unittest

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np

from car_dsp_lab.controllers.embedded_engine import MemoryInput
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.dpx9000 import State9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_dragon import DragonFlow
from car_dsp_lab.processing.dpx9000_modes import Patterns9000
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum


class DragonMotionTests(unittest.TestCase):
    """Check the requested independent motions, including real FFT integration."""

    def update(self, dragon, values, seconds, fps=60):
        """Supply current spectral columns without a sound device."""
        target = np.full(11, np.max(values))
        for _ in range(round(seconds * fps)):
            dragon.advance(target, np.zeros(4), 1 / fps, surface=values)

    def test_white_keeps_its_columns_while_only_red_moves_right(self):
        dragon = DragonFlow()
        values = .1 + .45 * np.exp(-((np.arange(64) - 20) / 7) ** 2)
        self.update(dragon, values, .6)
        white = dragon.render(2)
        first_red = np.flatnonzero(dragon.render(1).any(axis=0))
        self.update(dragon, values, 1)
        np.testing.assert_array_equal(dragon.render(2), white)
        later_red = np.flatnonzero(dragon.render(1).any(axis=0))
        self.assertAlmostEqual(later_red.max() - first_red.max(), dragon.speed, delta=1)
        self.assertTrue((first_red >= 0).all())
        self.assertTrue((later_red < 64).all())
        edge = dragon.upper_edge()
        self.assertAlmostEqual(np.flatnonzero(edge <= edge.min() + 1).mean(), 20, delta=1)

    def test_23_separate_strokes_keep_b_width_height_and_measured_gaps(self):
        edges = []
        for amplitude in (.02, .05, .1, .2, .3):
            dragon = DragonFlow()
            self.update(dragon, np.full(64, amplitude), (dragon.passage_columns - .5) / dragon.speed)
            red, white = dragon.render(1), dragon.render(2)
            columns = dragon.red_columns()
            self.assertEqual(len(dragon.starts), 23)
            self.assertEqual(columns.sum(), 23)
            self.assertEqual(dragon.stroke_width, 1)
            self.assertEqual(dragon.passage_columns, dragon.starts[-1] + 1)
            gaps = np.diff(dragon.starts) - dragon.pitch_reference
            self.assertTrue(np.isin(gaps, (0, 1, 2)).all())
            self.assertIn(1, gaps)
            self.assertIn(2, gaps)
            np.testing.assert_array_equal(red.sum(axis=0)[columns], np.full(23, 9))
            self.assertFalse(red[:, ~columns].any())
            if amplitude < .03:
                # Very weak input can put the entire white stroke below the
                # glass. It must not be painted back onto the floor.
                self.assertFalse(white.any())
            edges.append(float(dragon.upper_edge().mean()))
        self.assertGreater(edges[0], edges[-1])

    def test_white_does_not_fill_unmeasured_columns_or_join_separate_peaks(self):
        dragon = DragonFlow()
        values = np.zeros(64)
        values[[10, 45]] = [.8, .5]
        self.update(dragon, values, .1)
        white = dragon.render(2)
        np.testing.assert_array_equal(np.flatnonzero(white.any(axis=0)), [10, 45])
        top = dragon.upper_edge()
        rows, cols = np.indices((32, 64))
        expected = ((rows >= top) & (rows < top + 3) & ((rows + cols) % 2 == 0))
        np.testing.assert_array_equal(white, expected)

    def test_white_uses_this_frame_for_both_rising_and_falling_sound(self):
        dragon = DragonFlow()
        for amplitude in (.2, .9, .1, .6, 0):
            values = np.full(64, amplitude)
            dragon.advance(np.full(11, amplitude), np.zeros(4), 1 / 120, surface=values)
            np.testing.assert_array_equal(dragon.level, values)
            fresh = DragonFlow()
            fresh.advance(np.full(11, amplitude), np.zeros(4), 1 / 120, surface=values)
            np.testing.assert_array_equal(dragon.render(2), fresh.render(2))

    def test_controller_uses_current_dragon_bands_without_temporal_memory(self):
        config, _ = load_reference()
        input_ = MemoryInput()
        now = [0.]
        controller = ReferenceController(config, no_audio=True, live_input=input_,
                                         clock=lambda: now[0])
        controller.mode = "system"
        controller.display.effect = ""
        controller.display.state.analyzer = 5
        controller.display.state.custom = False
        pcm = np.column_stack([.1 * np.sin(2 * np.pi * 1000 * np.arange(4096) / 48000)] * 2)
        try:
            input_.accept(base64.b64encode(pcm.astype("<f4").tobytes()).decode(), 48000)
            now[0] = .1
            controller.tick()
            self.assertTrue(controller.visual.white.any())
            high_top = np.nonzero(controller.visual.white)[0].min()
            quiet = (pcm * .02).astype("<f4")
            input_.accept(base64.b64encode(quiet.tobytes()).decode(), 48000)
            now[0] += 1 / 60
            controller.tick()
            low_top = np.nonzero(controller.visual.white)[0].min()
            self.assertGreater(low_top, high_top + 5, "A quieter next frame falls immediately")
            input_.accept(base64.b64encode(np.zeros_like(pcm, dtype="<f4").tobytes()).decode(), 48000)
            now[0] += 1 / 60
            controller.tick()
            self.assertTrue(controller.analyzer.surface.any(), "Other modes keep their smoothing")
            self.assertFalse(controller.visual.white.any(), "Dragon has no retained high value")
        finally:
            controller.close()

    def test_silence_has_no_new_passage_and_existing_red_finishes(self):
        dragon = DragonFlow()
        self.update(dragon, np.full(64, .4), .3)
        self.assertTrue(dragon.render(2).any())
        self.update(dragon, np.zeros(64), .6)
        self.assertFalse(dragon.render(2).any())
        self.assertTrue(dragon.render(1).any())
        self.update(dragon, np.zeros(64), 5)
        self.assertFalse(dragon.render(1).any())
        self.assertFalse(dragon.heads)
        self.update(dragon, np.full(64, .4), .1)
        self.assertLess(np.flatnonzero(dragon.render(1).any(axis=0)).max(), 5)

    def test_new_selection_uses_current_spectrum_without_an_old_passage(self):
        dragon = DragonFlow()
        self.update(dragon, np.linspace(1, 0, 64), 2)
        dragon.select(False)
        self.update(dragon, np.linspace(0, 1, 64), 1)
        dragon.select(True)
        self.assertEqual(dragon.heads, [0])
        self.assertGreater(dragon.upper_edge()[0], dragon.upper_edge()[-1])

    def test_shape_and_transport_are_consistent_at_30_60_and_120_fps(self):
        pictures = []
        for fps in (30, 60, 120):
            dragon = DragonFlow()
            self.update(dragon, np.linspace(.1, .6, 64), 3, fps)
            pictures.append((dragon.render(1), dragon.render(2)))
        for picture in pictures[1:]:
            for a, b in zip(pictures[0], picture):
                np.testing.assert_array_equal(a, b)

    def test_real_low_mid_and_high_tones_peak_at_fixed_increasing_positions(self):
        config, _ = load_reference()
        positions = []
        for hz in (60, 1000, 16000):
            patterns = Patterns9000(config)
            analysis = ReferenceSpectrum(config)
            mono = .1 * np.sin(2 * np.pi * hz * np.arange(config.fft_size) / config.sample_rate)
            target = analysis.targets(np.column_stack((mono, -mono)))
            for _ in range(90):
                patterns.advance(target * config.steps, target, 1 / 60,
                                 surface=analysis.surface_target * config.steps,
                                 dragon_targets=analysis.dragon_target,
                                 atlas_targets=analysis.atlas_target)
            white = patterns.render(State9000(analyzer=5, custom=False), 1.5,
                                    target * config.steps, 0, target)[1]
            rows, cols = np.nonzero(white)
            positions.append(float(cols[rows <= rows.min() + 1].mean()))
        self.assertLess(positions[0], positions[1])
        self.assertLess(positions[1], positions[2])
        self.assertLess(positions[0], 5)
        self.assertGreater(positions[2], 59)

    def test_narrow_harmonic_valleys_do_not_detach_single_white_columns(self):
        config, _ = load_reference()
        seconds = np.arange(config.fft_size) / config.sample_rate
        # A harmonic programme signal with one absent partial reproduces the
        # dangling-column defect without depending on the user's recording.
        mono = sum(.01 * np.sin(2 * np.pi * hz * seconds + phase)
                   for phase, hz in enumerate(np.arange(1, 36) * 210) if phase != 13)
        analysis = ReferenceSpectrum(config)
        target = analysis.targets(np.column_stack([mono] * 2))
        dragon = DragonFlow()

        def deep_dips(values):
            dragon.advance(target, analysis.atlas_target, 1 / 60, surface=values)
            top = dragon.upper_edge()
            return np.count_nonzero(top[1:-1] - np.maximum(top[:-2], top[2:]) >= 5)

        self.assertGreater(deep_dips(analysis.surface_target), 0, "Fixture reproduces the old defect")
        self.assertEqual(deep_dips(analysis.dragon_target), 0)

    def test_overlapping_frequency_responses_preserve_a_broad_quiet_region(self):
        config, _ = load_reference()
        seconds = np.arange(config.fft_size) / config.sample_rate
        mono = .1 * np.sin(2 * np.pi * 100 * seconds) + .1 * np.sin(2 * np.pi * 8000 * seconds)
        analysis = ReferenceSpectrum(config)
        target = analysis.targets(np.column_stack([mono] * 2))
        dragon = DragonFlow()
        dragon.advance(target, analysis.atlas_target, 1 / 60, surface=analysis.dragon_target)
        white = dragon.render(2)
        self.assertTrue(white[:, :15].any())
        self.assertTrue(white[:, 50:].any())
        self.assertFalse(white[:, 20:45].any(), "Do not join distant peaks across a quiet band")
        analysis.targets(np.zeros((config.fft_size, 2)))
        self.assertFalse(analysis.dragon_target.any(), "No previous spectrum is retained")

    def test_invalid_input_is_rejected_before_display_state_changes(self):
        dragon = DragonFlow()
        for target, dt, surface in ((np.zeros(10), .1, None), (np.zeros(11), -1, None),
                                    (np.zeros(11), float("nan"), None),
                                    (np.zeros(11), .1, np.full(64, np.nan))):
            with self.assertRaises(ValueError):
                dragon.advance(target, np.zeros(4), dt, surface=surface)
        self.assertEqual(dragon.elapsed, 0)


if __name__ == "__main__":
    unittest.main()
