"""Photographic letter preservation and state updates in the actual HD window path."""

import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import numpy as np
import pygame

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import PAGES, Profile910
from car_dsp_lab.views.dpx910_skin import Skin910


class Photo910Tests(unittest.TestCase):
    """Check rendered pixels and real source-photo silhouettes, without audio output."""

    @classmethod
    def setUpClass(cls):
        """Use installed assets and the retained source photograph."""
        pygame.display.init()
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        cls.profile = Profile910()
        cls.meta = json.loads(
            (cls.profile.folder / "photo_quality.json").read_text(encoding="utf-8")
        )
        cls.regions = json.loads(
            (PROJECT_ROOT / "docs/reference/dpx910/fixed_regions.json").read_text(encoding="utf-8")
        )["regions"]
        cls.source = pygame.surfarray.array3d(
            pygame.image.load(str(PROJECT_ROOT / cls.meta["source"]))
        ).transpose(1, 0, 2)

    def controller(self, **kwargs):
        """Return a silent controller with deterministic time."""
        controller = Controller910(
            self.profile, no_audio=True, clock=lambda: 0, output=Mock(), **kwargs
        )
        self.addCleanup(controller.close)
        return controller

    def test_fixed_letters_keep_the_photo_silhouette_in_the_hd_window(self):
        """Detect retyped lettering, white-core holes, or filled negative letters."""
        controller = self.controller()
        frame = controller.tick()
        actual = pygame.surfarray.array3d(
            Skin910(self.profile, appearance="photo").fitted(frame, (2400, 1116))
        ).transpose(1, 0, 2)
        for region in self.regions:
            if region["always_dim"] or region["name"] == "dsp":
                continue
            with self.subTest(region=region["name"]):
                name = "frequency" if region["name"].startswith("frequency_") else region["name"]
                low, high = self.meta["calibrations"][name]["green_levels"]
                x, y, w, h = [round(v * 1.5) for v in region["rect"]]
                expected = self.source[y : y + h, x : x + w, 1] > (low + high) / 2
                visible = actual[y : y + h, x : x + w, 1] > 118
                np.testing.assert_array_equal(visible, expected)

    def test_numeric_only_change_updates_the_fitted_clock(self):
        """Do not reuse an old fitted frame when only the minute changes."""
        wall = [datetime(2026, 11, 7, 12, 0, tzinfo=timezone(timedelta(hours=9)))]
        controller = self.controller(wall_clock=lambda: wall[0])
        controller.handle("source_CD")
        controller.state.source_info_page = PAGES["CD"].index("Clock")
        skin = Skin910(self.profile, appearance="photo")
        before = controller.tick()
        a = pygame.surfarray.array3d(skin.fitted(before, (1280, 595))).copy()
        wall[0] = wall[0].replace(minute=1)
        after = controller.tick()
        b = pygame.surfarray.array3d(skin.fitted(after, (1280, 595))).copy()
        np.testing.assert_array_equal(before.info_pixels, after.info_pixels)
        self.assertNotEqual(before.numbers, after.numbers)
        self.assertFalse(np.array_equal(a, b))
        x, y, w, h = skin._prepared["info_rect"]
        outside = np.ones(a.shape[:2], bool)
        outside[x : x + w, y : y + h] = False
        np.testing.assert_array_equal(a[outside], b[outside])

    def test_dsp_lamp_turns_off_in_hd_while_display_is_paused(self):
        """All HD DSP light must follow the real state, even with a frozen analyzer."""
        controller = self.controller()
        skin = Skin910(self.profile, appearance="photo")
        controller.set_dsp_enabled(True)
        on = pygame.surfarray.array3d(skin.fitted(controller.tick(), (2400, 1116))).copy()
        controller.handle("display_pause")
        controller.set_dsp_enabled(False)
        off = pygame.surfarray.array3d(skin.fitted(controller.tick(), (2400, 1116))).copy()
        x, y, w, h = self.meta["symbols"]["dsp"]["rect"]
        outside = np.ones(on.shape[:2], bool)
        outside[x : x + w, y : y + h] = False
        np.testing.assert_array_equal(on[outside], off[outside])
        self.assertGreater(on[x : x + w, y : y + h, 1].max(), 180)
        self.assertLess(off[x : x + w, y : y + h, 1].max(), 40)

    def test_window_resize_preserves_frame_and_black_letterbox(self):
        """Resizing must not modify the analyzer or reuse the previous output size."""
        controller = self.controller()
        frame = controller.tick()
        original = frame.main_cells.copy()
        skin = Skin910(self.profile, appearance="photo")
        for size in ((800, 600), (1920, 1080), (1280, 595)):
            with self.subTest(size=size):
                output = skin.fitted(frame, size)
                self.assertEqual(output.get_size(), size)
                self.assertIs(output, skin.fitted(frame, size))
                self.assertEqual(tuple(output.get_at((0, 0)))[:3], (0, 0, 0))
                np.testing.assert_array_equal(frame.main_cells, original)


if __name__ == "__main__":
    unittest.main()
