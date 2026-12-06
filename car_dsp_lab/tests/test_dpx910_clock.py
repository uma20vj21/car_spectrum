"""Clock-mode icon, AM/PM rollover, source isolation and popup restoration."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import numpy as np
import pygame

from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import PAGES, Profile910
from car_dsp_lab.views.dpx910_skin import Skin910

JST = timezone(timedelta(hours=9))


class Clock910Tests(unittest.TestCase):
    """Exercise the visible clock behavior without opening an audio device."""

    def setUp(self):
        """Keep both clocks controllable and replace audio output with a mock."""
        self.now = [0.0]
        self.wall = [datetime(2026, 11, 6, 11, 43, tzinfo=JST)]
        self.output = Mock()
        self.c = Controller910(
            Profile910(),
            no_audio=True,
            clock=lambda: self.now[0],
            wall_clock=lambda: self.wall[0],
            output=self.output,
        )
        self.addCleanup(self.c.close)
        self.skin = Skin910(self.c.profile)
        self.c.handle("source_CD")
        self.c.state.source_info_page = PAGES["CD"].index("Clock")

    def test_12_hour_midnight_noon_and_pm_render_differently(self):
        cases = [
            (0, 0, "AM12:00"),
            (1, 5, "AM1:05"),
            (11, 43, "AM11:43"),
            (12, 0, "PM12:00"),
            (23, 59, "PM11:59"),
        ]
        seen = set()
        for hour, minute, expected in cases:
            self.wall[0] = datetime(2026, 11, 6, hour, minute, tzinfo=JST)
            frame = self.c.tick()
            self.assertEqual(frame.info_text, "CD  " + expected)
            frame.validate()
            seen.add(pygame.image.tobytes(self.skin.info(frame.info_pixels, frame.numbers), "RGB"))
        self.assertEqual(len(seen), len(cases))

    def test_icon_is_static_when_time_changes_and_period_rolls_over(self):
        a = self.c.tick().info_pixels.copy()
        layout = self.c.text.clock_layout
        x = layout["icon_column"]
        w = self.c.text.clock_icon.shape[1]
        self.wall[0] = datetime(2026, 11, 6, 12, 0, tzinfo=JST)
        b = self.c.tick().info_pixels.copy()
        np.testing.assert_array_equal(a[:, x : x + w], b[:, x : x + w])
        np.testing.assert_array_equal(a[:, :100], b[:, :100])
        p = layout["period_column"]
        pw = self.c.text.clock_periods["AM"].shape[1]
        self.assertFalse(np.array_equal(a[:, p : p + pw], b[:, p : p + pw]))
        self.assertGreater(a[:, x : x + w].sum(), 0)

    def test_every_source_clock_has_the_icon_and_all_off_has_no_source_label(self):
        for source in PAGES:
            self.c.handle("source_" + source)
            self.c.state.source_info_page = PAGES[source].index("Clock")
            frame = self.c.tick()
            x = self.c.text.clock_layout["icon_column"]
            icon = self.c.text.clock_icon
            np.testing.assert_array_equal(frame.info_pixels[:, x : x + icon.shape[1]], icon)
            if source == "ALL_OFF":
                self.assertEqual(frame.info_pixels[:, :100].sum(), 0)
            else:
                self.assertGreater(frame.info_pixels[:, :100].sum(), 0)

    def test_disp_enters_clock_and_leaving_restores_playback_badge(self):
        self.c.state.source_info_page = 4
        self.c.handle("disp")
        clock = self.c.tick().info_pixels.copy()
        self.assertEqual(self.c.state.page, "Clock")
        self.c.handle("disp")
        playback = self.c.tick().info_pixels.copy()
        self.assertEqual(self.c.state.page, "P-TIME")
        self.assertFalse(np.array_equal(clock[:, 117:164], playback[:, 117:164]))
        self.assertIn("P-TIME", self.c.frame.info_text)

    def test_volume_popup_hides_clock_then_returns_without_audio_changes(self):
        clock = self.c.tick().info_pixels.copy()
        self.c.handle("volume_more")
        popup = self.c.tick().info_pixels
        x = self.c.text.clock_layout["icon_column"]
        w = self.c.text.clock_icon.shape[1]
        self.assertEqual(popup[:, x : x + w].sum(), 0)
        self.now[0] = 2
        np.testing.assert_array_equal(self.c.tick().info_pixels, clock)
        self.output.play.assert_not_called()

    def test_clock_update_leaves_the_analyzer_and_other_pixels_unchanged(self):
        skin = Skin910(self.c.profile)
        a = pygame.surfarray.array3d(skin.render(self.c.tick())).copy()
        self.wall[0] = datetime(2026, 11, 6, 23, 59, tzinfo=JST)
        b = pygame.surfarray.array3d(skin.render(self.c.tick()))
        x, y, w, h = self.c.profile.data["info_roi"]
        outside = np.ones(a.shape[:2], bool)
        outside[x : x + w, y : y + h] = False
        self.assertFalse(np.any(a[outside] != b[outside]))
        self.assertTrue(np.any(a[~outside] != b[~outside]))

    def test_all_clock_digits_share_the_fm_height_and_baseline(self):
        """Clock changes must never restore the previous smaller lettering."""
        role = self.c.text.numeric["roles"]["clock_glyphs"]
        for char in "0123456789":
            self.assertEqual(role["digits"][char]["atlas"][3], 100, char)
            self.assertEqual(role["top_px"], 6)
        for char in "CDMTUNER":
            ink = np.where(self.c.text.clock_glyphs[char].any(1))[0]
            self.assertEqual((int(ink[0]), int(ink[-1])), (2, 15), char)

    def test_single_digit_hour_has_no_leading_zero_or_stray_tens_pixels(self):
        """The empty hour-tens cell stays empty on a one-digit hour."""
        self.wall[0] = datetime(2026, 11, 6, 1, 5, tzinfo=JST)
        frame = self.c.tick()
        self.assertEqual(frame.info_text, "CD  AM1:05")
        tens, ones = self.c.text.clock_layout["time_columns"][:2]
        self.assertEqual(frame.info_pixels[:, tens:ones].sum(), 0)
        self.assertFalse(any(run.column == tens for run in frame.numbers))
        self.assertTrue(any(run.column == ones and run.digit == "1" for run in frame.numbers))

    def test_colon_remains_two_separate_dots_above_the_number_baseline(self):
        """Keep the photographed separation between the two colon dots."""
        colon = self.c.text.clock_glyphs[":"]
        active_rows = np.where(colon.any(1))[0]
        groups = np.split(active_rows, np.where(np.diff(active_rows) > 1)[0] + 1)
        self.assertEqual(len(groups), 2)
        self.assertEqual([len(group) for group in groups], [1, 1])
        self.assertEqual(int(colon.sum()), 2)
        self.assertEqual(active_rows[-1], 14)


if __name__ == "__main__":
    unittest.main()
