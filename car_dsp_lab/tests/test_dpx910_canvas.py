"""Regression coverage for the selected artwork and independently changing fields."""

import hashlib
import unittest
from dataclasses import replace
from unittest.mock import Mock

import numpy as np
import pygame

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import Profile910
from car_dsp_lab.views.dpx910_skin import Skin910


class Canvas910Tests(unittest.TestCase):
    """Check real output pixels against the user's separately retained image."""

    @classmethod
    def setUpClass(cls):
        """Initialize silent offscreen rendering."""
        pygame.display.init()
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        cls.profile = Profile910()

    def setUp(self):
        """Use the same default view path as the settings launcher."""
        self.now = [0.0]
        self.c = Controller910(
            self.profile, no_audio=True, clock=lambda: self.now[0], output=Mock()
        )
        self.addCleanup(self.c.close)
        self.skin = Skin910(self.profile)
        self.data = self.skin.selected.data
        self.size = self.skin.selected.size

    def pixels(self, frame=None, **kwargs):
        """Read independent copies so frame caches cannot conceal changes."""
        return pygame.surfarray.array3d(
            self.skin.fitted(frame or self.c.tick(), self.size, **kwargs)
        ).copy()

    def test_selected_fixed_letters_are_literal_source_pixels(self):
        """A blurry intermediate or substituting the old logo must fail."""
        self.c.set_dsp_enabled(True)
        actual = self.pixels()
        source = PROJECT_ROOT / self.data["source"]
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), self.data["sha256"])
        expected = pygame.surfarray.array3d(pygame.image.load(str(source)))
        np.testing.assert_array_equal(actual[:, 160:], expected[:, 160:])
        for name, (x, y, w, h) in self.data["review_regions"].items():
            with self.subTest(region=name):
                np.testing.assert_array_equal(
                    actual[x : x + w, y : y + h], expected[x : x + w, y : y + h]
                )

    def test_all_468_segments_light_only_their_own_region(self):
        """Check every independently addressed row/column against rendered positions."""
        frame = self.c.tick()
        off = self.pixels(frame)
        for row, col, x, y, w, h in self.data["cells"]:
            mask = np.zeros((26, 18))
            mask[row, col] = 1
            on = self.pixels(replace(frame, main_cells=mask))
            delta = np.any(on != off, axis=2)
            self.assertTrue(delta[x : x + w, y : y + h].any(), (row, col))
            delta[x - 3 : x + w + 3, y - 3 : y + h + 3] = False
            self.assertFalse(delta.any(), (row, col))

    def test_dsp_and_att_lamps_change_independently_while_paused_and_overlaid(self):
        """Only the lamp attached to the live setting should change its pixels."""
        for name, state_attr, off_limit in (("dsp", "dsp_enabled", 30), ("att", "attenuated", 90)):
            x, y, w, h = self.data["lamps"][name]
            for overlay in (False, True):
                with self.subTest(lamp=name, overlay=overlay):
                    setattr(self.c.state, state_attr, True)
                    on = self.pixels(overlay=overlay)
                    self.c.display_paused = True
                    setattr(self.c.state, state_attr, False)
                    off = self.pixels(overlay=overlay)
                    self.assertGreater(on[x : x + w, y : y + h, 1].max(), 180)
                    self.assertLess(off[x : x + w, y : y + h, 1].max(), off_limit)
                    changed = np.any(on != off, axis=2)
                    changed[x : x + w, y : y + h] = False
                    self.assertFalse(changed.any())

    def test_each_side_can_go_dark_without_darkening_the_other(self):
        """Outer bar glow must not remain lit when its independent state is OFF."""
        on = self.pixels()
        self.c.state.side_left_override = (False,) * 17
        left_off = self.pixels()
        for x, y, w, h in self.data["sides"]["left"]:
            self.assertLess(left_off[x : x + w, y : y + h, 1].max(), 30)
        np.testing.assert_array_equal(left_off[1500:], on[1500:])
        self.c.state.side_right_override = (False,) * 17
        both_off = self.pixels()
        for x, y, w, h in self.data["sides"]["right"]:
            self.assertLess(both_off[x : x + w, y : y + h, 1].max(), 30)

    def test_clearing_information_removes_all_sample_letters(self):
        """No baked-in FM2 or 78.0 survives a blank/title/clock transition."""
        frame = self.c.tick()
        blank = replace(frame, info_pixels=np.zeros((21, 256)), numbers=())
        output = self.pixels(blank)
        self.assertLess(output[:, :160, 1].max(), 90)
        self.assertGreater(self.pixels(frame)[:, :160, 1].max(), 180)

    def test_resize_and_numeric_only_change_repaint_fitted_view(self):
        """Check resized surfaces, black margins and the numeric cache identity."""
        first = self.c.tick()
        for size in ((800, 600), (1280, 720), (1920, 1080)):
            output = self.skin.fitted(first, size)
            self.assertEqual(output.get_size(), size)
            self.assertEqual(tuple(output.get_at((0, 0)))[:3], (0, 0, 0))
            self.assertIs(output, self.skin.fitted(first, size))
        before = self.pixels(first)
        self.c.state.frequency_mhz = 79.0
        second = self.c.tick()
        np.testing.assert_array_equal(first.info_pixels, second.info_pixels)
        after = self.pixels(second)
        self.assertFalse(np.array_equal(before[:, :160], after[:, :160]))
        np.testing.assert_array_equal(before[:, 160:], after[:, 160:])


if __name__ == "__main__":
    unittest.main()
