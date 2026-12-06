"""Prevent mode-dependent sizes, squeezed labels and overlap after font unification."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import numpy as np
import pygame

from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import PAGES, Profile910
from car_dsp_lab.processing.dpx910_text import Text910
from car_dsp_lab.views.dpx910_skin import Skin910


class UniformText910Tests(unittest.TestCase):
    """Exercise the actual word banks, rendered sprites and fixed page layouts."""

    @classmethod
    def setUpClass(cls):
        """Initialize the real generated font once, with no audio devices."""
        pygame.display.init()
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        cls.profile = Profile910()
        cls.text = Text910(cls.profile)
        cls.skin = Skin910(cls.profile)

    def test_every_mode_uses_identical_glyphs_and_full_size_numerals(self):
        """The same character must never revert to the small clock or EQ bank."""
        for name in ("main_glyphs", "clock_glyphs", "volume_glyphs", "photo_glyphs"):
            bank = getattr(self.text, name)
            for char in self.text.glyphs:
                if char.isascii():
                    np.testing.assert_array_equal(
                        bank[char], self.text.glyphs[char], err_msg=name + char
                    )
            for char in "0123456789":
                expected, top = self.skin.numeric["photo_glyphs", char]
                actual, offset = self.skin.numeric[name, char]
                self.assertEqual(actual.get_height(), 100)
                self.assertEqual(top, offset)
                self.assertEqual(
                    pygame.image.tobytes(actual, "RGB"), pygame.image.tobytes(expected, "RGB")
                )
        for char in "ACDFHIMNV":
            rows = np.flatnonzero(self.text.glyphs[char].any(1))
            self.assertEqual((int(rows[0]), int(rows[-1])), (2, 15), char)

    def test_time_frames_and_clock_periods_use_the_common_letters_without_shrinking(self):
        """Keeping the badge frame must not silently restore tiny inner text."""
        for word in ("A-TIME", "P-TIME", "AM", "PM"):
            expected = []
            for char in word:
                if expected:
                    expected.append(np.zeros((21, 1), bool))
                expected.append(self.text.glyphs[char])
            expected = np.concatenate(expected, axis=1)
            if "TIME" in word:
                actual = self.text.time_badges[word]
                start = (actual.shape[1] - expected.shape[1]) // 2
                np.testing.assert_array_equal(
                    actual[1:18, start : start + expected.shape[1]], expected[1:18]
                )
                self.assertTrue(actual[0, 2:-2].all())
                self.assertTrue(actual[18, 2:-2].all())
            else:
                np.testing.assert_array_equal(self.text.clock_periods[word], expected)

    def test_long_fixed_pages_keep_digits_inside_and_clear_of_labels(self):
        """Check actual sprite widths rather than assuming fixed advances fit."""
        c = Controller910(
            self.profile,
            no_audio=True,
            clock=lambda: 0,
            output=Mock(),
            wall_clock=lambda: datetime(2026, 11, 7, 23, 59, tzinfo=timezone(timedelta(hours=9))),
        )
        self.addCleanup(c.close)
        frames = []
        for source in PAGES:
            c.handle("source_" + source)
            for i, page in enumerate(PAGES[source]):
                if page in ("Clock", "P-TIME", "A-TIME", "Frequency"):
                    c.state.source_info_page = i
                    c.state.track = 99
                    c.state.disc_elapsed_s = c.state.elapsed_s = 999 * 60 + 59
                    frames.append(c.tick())
        for db in range(-80, 1):
            c.state.volume_db = db
            c.state.volume_until = 1
            frames.append(c.tick())
        for frame in frames:
            occupied = []
            for run in frame.numbers:
                image, _top = self.skin.numeric[run.bank, run.digit]
                left = round(run.column * 1560 / 256) + self.skin.text_offset[0]
                right = left + image.get_width()
                self.assertGreaterEqual(left, 0, frame.info_text)
                self.assertLessEqual(right, 1560, frame.info_text)
                for old_left, old_right in occupied:
                    self.assertTrue(right <= old_left or left >= old_right, frame.info_text)
                occupied.append((left, right))
                first = run.column
                last = first + int(np.ceil(image.get_width() / (1560 / 256)))
                self.assertFalse(frame.info_pixels[:, first:last].any(), frame.info_text)


if __name__ == "__main__":
    unittest.main()
