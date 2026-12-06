"""Canonical artwork fidelity and numeric-only updates through the actual view."""

import hashlib
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import numpy as np
import pygame

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import PAGES, Numeric910, Profile910
from car_dsp_lab.processing.dpx910_text import Text910
from car_dsp_lab.views.dpx910_skin import Skin910


class Numeral910Tests(unittest.TestCase):
    """Use retained source PNGs as expectations, never the packaged atlas itself."""

    @classmethod
    def setUpClass(cls):
        """Load canonical files once without touching any playback device."""
        cls.profile = Profile910()
        cls.data = json.loads((cls.profile.folder / "glyphs.json").read_text(encoding="utf-8"))
        cls.references = PROJECT_ROOT / "docs/reference/dpx910/numerals"

    def test_all_fifty_output_sprites_match_the_image_master_exactly(self):
        """A recolor, missing dot, wrong crop or horizontal squeeze must fail."""
        numeric = self.data["numeric_atlas"]
        skin = Skin910(self.profile)
        sources = {
            name: pygame.image.load(str(self.references / name)).convert(32)
            for name in numeric["sources"]
        }
        for name, digest in numeric["sources"].items():
            self.assertEqual(
                hashlib.sha256((self.references / name).read_bytes()).hexdigest(), digest
            )
        for bank, role in numeric["roles"].items():
            for char, entry in role["digits"].items():
                with self.subTest(bank=bank, digit=char):
                    source = numeric["digits"][char]
                    expected_name = (
                        "digits_1_5_restored.png" if char in "12345" else "digits_6_0_restored.png"
                    )
                    self.assertEqual(source["source"], expected_name)
                    crop = sources[expected_name].subsurface(source["source_rect"])
                    _ax, _ay, w, h = entry["atlas"]
                    self.assertEqual(w, round(crop.get_width() * h / crop.get_height()))
                    expected = pygame.transform.smoothscale(crop, (w, h))
                    self.assertGreater(pygame.surfarray.array3d(expected)[..., 1].max(), 180)
                    field = skin.info(np.zeros((21, 256)), (Numeric910(bank, char, 4),))
                    x = round(4 * 1560 / 256) + skin.text_offset[0]
                    actual = field.subsurface((x, role["top_px"], w, h))
                    np.testing.assert_array_equal(
                        pygame.surfarray.array3d(actual), pygame.surfarray.array3d(expected)
                    )

    def test_numeric_only_clock_change_updates_cached_view_without_changing_letters(self):
        """12:00→12:01 must redraw even though the point grid is unchanged."""
        wall = [datetime(2026, 11, 6, 12, 0, tzinfo=timezone(timedelta(hours=9)))]
        c = Controller910(
            self.profile, no_audio=True, clock=lambda: 0, wall_clock=lambda: wall[0], output=Mock()
        )
        self.addCleanup(c.close)
        c.handle("source_CD")
        c.state.source_info_page = PAGES["CD"].index("Clock")
        skin = Skin910(self.profile)
        before = c.tick()
        a = pygame.image.tobytes(skin.render(before), "RGB")
        wall[0] = wall[0].replace(minute=1)
        after = c.tick()
        b = pygame.image.tobytes(skin.render(after), "RGB")
        np.testing.assert_array_equal(before.info_pixels, after.info_pixels)
        self.assertNotEqual(before.numbers, after.numbers)
        self.assertNotEqual(a, b)

    def test_mixed_title_digits_keep_reference_artwork_through_scroll_and_clip(self):
        """Do not turn title/EQ digits back into the fallback point font."""
        text = Text910(self.profile)
        points = text.render("A0123456789Z " * 5, 2)
        runs = tuple(text.numbers)
        self.assertTrue(runs)
        self.assertTrue(all(r.bank == "glyphs" and -32 < r.column < 256 for r in runs))
        skin = Skin910(self.profile)
        with_digits = pygame.image.tobytes(skin.info(points, runs), "RGB")
        without = pygame.image.tobytes(skin.info(points), "RGB")
        self.assertNotEqual(with_digits, without)

    def test_runtime_uses_generated_assets_without_loading_the_otf(self):
        """Moving the development font file must not break an installed app."""
        with patch.object(pygame.font, "Font", side_effect=AssertionError("Runtime OTF load")):
            c = Controller910(self.profile, no_audio=True, clock=lambda: 0, output=Mock())
            try:
                self.assertGreater(
                    pygame.surfarray.array3d(Skin910(self.profile).render(c.tick())).max(), 0
                )
            finally:
                c.close()

    def test_frame_rejects_invalid_numeric_payloads(self):
        """Bad glyph identifiers or non-finite positions must fail before blitting."""
        c = Controller910(self.profile, no_audio=True, clock=lambda: 0, output=Mock())
        self.addCleanup(c.close)
        for run in (
            Numeric910("other", "1", 0),
            Numeric910("glyphs", "10", 0),
            Numeric910("glyphs", None, 0),
            Numeric910("glyphs", "1", float("nan")),
        ):
            c.frame.numbers = (run,)
            with self.assertRaises(ValueError):
                c.frame.validate()


if __name__ == "__main__":
    unittest.main()
