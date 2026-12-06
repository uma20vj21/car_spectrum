"""Regressions for DPX-9000MJ volume geometry, timing and display priority."""

import unittest

import numpy as np

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.dpx9000 import VOLUME_MAX
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_geometry import WHITE
from car_dsp_lab.processing.dpx9000_volume import HOLD_SECONDS, volume_frame

HEIGHTS = np.zeros(11, dtype=int)
TARGETS = np.zeros(11)


class VolumeTests(unittest.TestCase):
    """Use the display-only preview controls and known playback times."""

    @classmethod
    def setUpClass(cls):
        cls.config, _ = load_reference()

    def setUp(self):
        self.display = Display9000(self.config)
        self.display.action("skip")

    def tick(self, elapsed):
        """Advance the same display state used by both runtimes."""
        return self.display.tick(elapsed, HEIGHTS, 0, TARGETS)

    def test_x_widens_without_losing_white_dots_throughout_the_level_range(self):
        previous = volume_frame(0, ())[1]
        self.assertTrue(previous[0].any() and previous[-1].any())
        for level in range(1, VOLUME_MAX + 1):
            _, white = volume_frame(level, ())
            self.assertFalse(white[~WHITE].any())
            self.assertFalse((previous > white).any())
            self.assertGreater(white.sum(), previous.sum())
            previous = white

    def test_measured_x_clears_extra_lower_dots_and_draws_contiguous_arms(self):
        _, white = volume_frame(16, ())
        self.assertFalse(white[28, [6, 28, 34, 56]].any())
        self.assertFalse(white[30, [4, 24, 38, 58]].any())
        for level in range(16, 22):
            _, white = volume_frame(level, ())
            for half in np.split(white, 2, axis=1):
                for row in half:
                    np.testing.assert_array_equal(np.diff(np.flatnonzero(row)), 2)

    def test_x_tips_progress_one_white_cell_at_a_time(self):
        self.assertFalse(volume_frame(16, ())[1][2, 0])
        self.assertFalse(volume_frame(17, ())[1][3, 63])
        for level in range(VOLUME_MAX + 1):
            _, white = volume_frame(level, ())
            for half in (white[:, :32][:, ::-1], white[:, 32:]):
                outer = np.where(half > 0, np.arange(32) // 2, -1).max(axis=1)
                for arm in (outer[16::-1], outer[16:]):
                    self.assertTrue(np.isin(np.diff(arm), (0, 1)).all())

    def test_ripples_leave_the_screen_and_new_taps_do_not_erase_older_ripples(self):
        axes, _ = volume_frame(20, ())
        early, _ = volume_frame(20, (0.13,))
        late, _ = volume_frame(20, (0.47,))
        both, _ = volume_frame(20, (0.13, 0.47))
        self.assertFalse(both[WHITE].any())
        np.testing.assert_array_equal(both, np.maximum(early, late))
        self.assertGreater(both.sum(), late.sum())
        yy, xx = np.indices(WHITE.shape)
        radius = np.hypot(xx - 31, yy - 16)
        self.assertLess(radius[early > axes].max(), radius[late > axes].max())
        np.testing.assert_array_equal(volume_frame(20, (0.9,))[0], axes)

    def test_ripple_holds_measured_poses_and_clears_the_final_edge(self):
        axes, _ = volume_frame(21, ())
        settled, _ = volume_frame(21, (8 / 30,))
        for frame in (9, 10):
            np.testing.assert_array_equal(volume_frame(21, (frame / 30,))[0], settled)
        self.assertFalse(np.array_equal(volume_frame(21, (11 / 30,))[0], settled))
        edge, _ = volume_frame(21, (21 / 30,))
        self.assertFalse((edge > axes)[:, 12:-12].any())
        np.testing.assert_array_equal(volume_frame(21, (22 / 30,))[0], axes)

    def test_each_ripple_uses_two_grid_cells_of_radial_width(self):
        axes, _ = volume_frame(21, ())
        y, x = np.indices(WHITE.shape)
        distance = np.hypot(x - 31, y - 16)
        for frame, (inner, outer) in ((4, (2, 9)), (8, (9, 17)), (16, (23, 31))):
            with self.subTest(frame=frame):
                output, _ = volume_frame(21, (frame / 30,))
                width_two = (
                    ((distance >= inner - 1) & (distance < inner + 1))
                    | ((distance >= outer - 1) & (distance < outer + 1))
                )
                np.testing.assert_array_equal(output > axes, width_two & ~WHITE & (axes == 0))

    def test_volume_steps_and_returns_to_selected_analyzer_after_the_last_press(self):
        self.display.state.custom = False
        self.display.state.analyzer = 4
        self.tick(1.0)
        self.display.action("volume_more")
        raised = self.tick(1.14)
        self.assertEqual((raised.effect, raised.info.text, raised.info.value),
                         ("volume", "Volume", "23"))
        self.assertEqual(raised.text_brightness, 255)
        self.display.action("volume_less")
        lowered = self.tick(1.3)
        self.assertEqual(lowered.info.value, "22")
        self.assertLess(lowered.white.sum(), raised.white.sum())
        self.assertEqual(self.display.state.analyzer, 4)
        self.assertEqual(self.tick(1.0 + HOLD_SECONDS).effect, "volume")
        self.assertEqual(self.tick(1.14 + HOLD_SECONDS).effect, "")

    def test_limits_still_emit_a_ripple_for_an_accepted_press(self):
        for level, action in ((0, "volume_less"), (VOLUME_MAX, "volume_more")):
            with self.subTest(level=level):
                self.display.state.volume = level
                self.display.action(action)
                frame = self.tick(self.display.elapsed + 0.2)
                self.assertEqual(frame.info.value, f"{level:02d}")
                self.assertGreater(frame.red.sum(), volume_frame(level, ())[0].sum())
