"""Acceptance checks for upper-only one-dot text and photographic body labels."""

import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import numpy as np
from scipy.ndimage import label

from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import PAGES, Profile910


def squares(mask):
    """Find solid 2x2 text blocks without depending on the font builder."""
    return mask[:-1, :-1] & mask[1:, :-1] & mask[:-1, 1:] & mask[1:, 1:]


def pixels(rows):
    """Read the point grid stored in the generated font data."""
    return np.array([[v == "1" for v in row] for row in rows], bool)


class Stroke910Tests(unittest.TestCase):
    """Check the visible data used by the application, not a parallel font."""

    @classmethod
    def setUpClass(cls):
        """Load the actual packaged glyphs once."""
        cls.profile = Profile910()
        cls.data = json.loads((cls.profile.folder / "glyphs.json").read_text(encoding="utf-8"))

    def controller(self):
        """Provide a silent display controller with fixed clocks."""
        c = Controller910(
            self.profile,
            no_audio=True,
            clock=lambda: 0,
            wall_clock=lambda: datetime(2026, 11, 6, 11, 43, tzinfo=timezone(timedelta(hours=9))),
            output=Mock(),
        )
        self.addCleanup(c.close)
        return c

    def test_all_font_banks_are_one_dot_wide_and_keep_visible_glyphs(self):
        """Include photo fonts, fallback/Japanese, badges and AM/PM."""
        self.assertEqual(self.data["stroke_width_dots"], 1)
        for name in (
            "glyphs",
            "photo_glyphs",
            "main_glyphs",
            "volume_glyphs",
            "time_badges",
            "clock_glyphs",
            "clock_periods",
        ):
            for char, rows in self.data[name].items():
                with self.subTest(bank=name, char=char):
                    mask = pixels(rows)
                    self.assertTrue(mask.any(), "A supported character disappeared")
                    self.assertFalse(squares(mask).any(), "A thick 2x2 text block remains")

    def test_every_source_page_uses_one_dot_strokes(self):
        """Check composed words as well as individual font-bank entries."""
        c = self.controller()
        for source, pages in PAGES.items():
            c.handle("source_" + source)
            for index, page in enumerate(pages):
                with self.subTest(source=source, page=page):
                    c.state.source_info_page = index
                    mask = c.tick().info_pixels.copy() > 0.1
                    if page == "Clock":
                        x = c.text.clock_layout["icon_column"]
                        mask[:, x : x + c.text.clock_icon.shape[1]] = False
                    self.assertFalse(squares(mask).any())

    def test_volume_range_and_alternate_information_stay_one_dot(self):
        """Catch width conversion and mode/title paths that could restore bold text."""
        c = self.controller()
        for db in range(-80, 1):
            self.assertFalse(squares(c.text.volume(db) > 0.1).any(), db)
        for text in (
            "Loading",
            "ADVANCED KENWOOD",
            "EQ Curve",
            "16000Hz +6",
            "No Name",
            "夜のドライブ 音楽曲名アーティスト",
        ):
            self.assertFalse(squares(c.text.render(text, 2) > 0.1).any(), text)

    def test_body_labels_are_not_part_of_the_one_dot_font(self):
        """Prevent the previous mistaken conversion of fixed photographic text."""
        self.assertEqual(self.data["stroke_scope"], "upper_information_only")
        self.assertNotIn("fixed_text", self.data)
        self.assertEqual(
            self.data["dsp_logo"]["style"], "Continuous illuminated logotype; no dot grid"
        )

    def test_clock_pedestal_is_one_row_and_dial_separator_stays_dark(self):
        """Treat the intentionally filled face separately from thin text."""
        icon = pixels(self.data["clock_icon"])[2:18]
        self.assertTrue(icon[14, 1:16].all())
        self.assertFalse(icon[13, 2:15].any(), "The pedestal became two rows thick")
        self.assertFalse(icon[15].any())
        self.assertFalse(icon[8, 2])
        self.assertTrue(icon[8, 1])
        self.assertTrue(icon[8, 4])
        self.assertFalse(icon[4:8, 8].any(), "Clock hands must remain dark")

    def test_numerals_use_the_image_master_without_approximate_point_glyphs(self):
        """Prevent reintroducing an approximation on top of the canonical artwork."""
        for name in ("main_glyphs", "clock_glyphs", "volume_glyphs", "photo_glyphs", "glyphs"):
            self.assertFalse(set("0123456789") & set(self.data[name]))
            self.assertEqual(
                set(self.data["numeric_atlas"]["roles"][name]["digits"]), set("0123456789")
            )

    def test_clock_separator_is_a_complete_one_dot_dark_path(self):
        """Check the whole circular gap, including its sloping sections."""
        ring = pixels(self.data["clock_separator"])
        icon = pixels(self.data["clock_icon"])
        self.assertFalse(squares(ring).any())
        self.assertEqual(label(ring, np.ones((3, 3), bool))[1], 1)
        self.assertFalse(icon[ring].any())
        background, _count = label(~np.pad(ring, 1))
        outside = background[0, 0]
        holes = {int(v) for v in np.unique(background) if v not in (0, outside)}
        self.assertEqual(len(holes), 1)


if __name__ == "__main__":
    unittest.main()
