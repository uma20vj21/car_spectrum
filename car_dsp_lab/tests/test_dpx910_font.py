"""Regression checks for baseline, fixed information fields and A-TIME semantics."""

import unittest
from unittest.mock import Mock

import numpy as np
import pygame

from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import Profile910
from car_dsp_lab.processing.dpx910_text import Text910
from car_dsp_lab.views.dpx910_skin import Skin910


def ink_rows(glyph):
    return np.where(glyph.any(1))[0]


class Font910Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = Profile910()
        cls.text = Text910(cls.profile)

    def test_lowercase_keeps_x_height_baseline_and_descender(self):
        for bank in (self.text.glyphs, self.text.volume_glyphs):
            cap = ink_rows(bank["V"])
            lower = ink_rows(bank["o"])
            ascender = ink_rows(bank["l"])
            self.assertLess(len(lower), len(cap))
            self.assertGreater(lower[0], cap[0])
            self.assertEqual(lower[-1], cap[-1])
            self.assertEqual(ascender[-1], cap[-1])
        self.assertGreater(ink_rows(self.text.glyphs["g"])[-1], ink_rows(self.text.glyphs["o"])[-1])

    def test_hyphen_is_a_short_horizontal_stroke_not_a_full_height_block(self):
        for bank in (self.text.glyphs, self.text.volume_glyphs, self.text.main_glyphs):
            glyph = bank["-"]
            self.assertLessEqual(len(ink_rows(glyph)), 2)
            self.assertGreater(glyph.shape[1], len(ink_rows(glyph)))

    def test_chaparral_cap_and_crossbar_stay_straight_after_dot_conversion(self):
        """Catch the visible F/H distortion caused by thinning a tiny raster."""
        for bank in (self.text.glyphs, self.text.photo_glyphs):
            cap = bank["F"]
            top = np.flatnonzero(cap[ink_rows(cap)[0]])
            self.assertGreater(len(top), 3)
            self.assertTrue(np.all(np.diff(top) == 1), "F's cap broke into a curved hook")
            h = bank["H"]
            rows = ink_rows(h)[2:-2]
            crossbar_row = max(rows, key=lambda row: int(h[row].sum()))
            crossbar = np.flatnonzero(h[crossbar_row])
            self.assertGreater(len(crossbar), h.shape[1] // 2)
            self.assertTrue(np.all(np.diff(crossbar) == 1), "H's crossbar became a staircase")

    def test_unseen_digits_and_md_prefix_keep_the_measured_cap_height(self):
        bank = self.text.main_glyphs
        for char in "MD":
            ink = ink_rows(bank[char])
            self.assertGreaterEqual(ink[0], 1, char)
            self.assertEqual(ink[-1], 15, char)
            self.assertLessEqual(len(ink), 14, char)
        role = self.text.numeric["roles"]["main_glyphs"]
        self.assertEqual({entry["atlas"][3] for entry in role["digits"].values()}, {100})

    def test_volume_word_and_right_value_remain_separate_at_every_valid_level(self):
        reference = self.text.volume(-32)
        skin = Skin910(self.profile)
        before = pygame.image.tobytes(skin.info(reference, tuple(self.text.numbers)), "RGB")
        for level in range(-80, 1):
            pixels = self.text.volume(level)
            np.testing.assert_array_equal(pixels[:, :120], reference[:, :120])
            self.assertEqual(pixels[:, 101:160].sum(), 0)
            self.assertEqual(pixels[:, 252:].sum(), 0)
            self.assertGreater(pixels[:, 166:252].sum(), 0)
        changed = self.text.volume(-24)
        after = pygame.image.tobytes(skin.info(changed, tuple(self.text.numbers)), "RGB")
        self.assertNotEqual(before, after, "A numeric-only change must invalidate the text cache")

    def controller(self):
        now = [0.0]
        c = Controller910(self.profile, no_audio=True, clock=lambda: now[0], output=Mock())
        self.addCleanup(c.close)
        c.handle("source_CD")
        c.state.track = 5
        c.state.elapsed_s = 5
        c.state.disc_elapsed_s = 1192
        return c, now

    def test_atime_uses_disc_elapsed_and_ptime_uses_track_elapsed(self):
        c, now = self.controller()
        p = c.tick()
        self.assertIn("P-TIME  0:05", p.info_text)
        c.handle("disp")
        a = c.tick()
        self.assertIn("A-TIME  19:52", a.info_text)
        x = c.text.layout["badge_column"]
        width = c.text.time_badges["A-TIME"].shape[1]
        self.assertFalse(
            np.array_equal(p.info_pixels[:, x : x + width], a.info_pixels[:, x : x + width])
        )
        unchanged = a.info_pixels[:, :176].copy()
        now[0] = 1
        c.tick()
        self.assertIn("19:53", c.frame.info_text)
        np.testing.assert_array_equal(c.frame.info_pixels[:, :176], unchanged)

    def test_pause_blinks_only_time_with_source_track_and_badge_held(self):
        c, now = self.controller()
        c.handle("disp")
        c.handle("info_pause")
        a = c.tick().info_pixels.copy()
        now[0] = 0.51
        b = c.tick().info_pixels.copy()
        np.testing.assert_array_equal(a[:, :176], b[:, :176])
        self.assertGreater(a[:, 176:].sum(), 0)
        self.assertEqual(b[:, 176:].sum(), 0)
        self.assertEqual(c.state.disc_elapsed_s, 1192)

    def test_time_labels_share_clean_border_and_have_no_text_touching_it(self):
        a = self.text.time_badges["A-TIME"]
        p = self.text.time_badges["P-TIME"]
        self.assertEqual(a.shape, (21, 85))
        border = np.zeros_like(a, dtype=bool)
        border[0] = border[18] = True
        border[:, 0] = border[:, -1] = True
        np.testing.assert_array_equal(a[border], p[border])
        self.assertFalse(a[1, 3:-3].any())
        self.assertFalse(a[17, 3:-3].any())
        self.assertGreater(a[2:16, 3:16].sum(), 0)

    def test_font_change_touches_no_pixels_outside_information_rectangle(self):
        c, _now = self.controller()
        skin = Skin910(self.profile)
        a = pygame.surfarray.array3d(skin.render(c.tick())).copy()
        c.state.volume_db = -32
        c.state.volume_until = 1
        b = pygame.surfarray.array3d(skin.render(c.tick()))
        x, y, w, h = skin.selected.prepare((1600, 744))["info_rect"]
        mask = np.ones(a.shape[:2], bool)
        mask[x : x + w, y : y + h] = False
        self.assertFalse(np.any(a[mask] != b[mask]))
        self.assertTrue(np.any(a[~mask] != b[~mask]))


if __name__ == "__main__":
    unittest.main()
