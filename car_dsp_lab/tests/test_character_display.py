"""Upper-display regressions: clocks, silent updates, clipping, fallback and asset integrity."""

import json
import os
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import map_coordinates

from car_dsp_lab.controllers.character_clock import CharacterClock
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.character_scene import CharacterState, load_character_scene
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.character_panel import CharacterPanel
from car_dsp_lab.views.reference_view import ReferenceRenderer


class CharacterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, cls.photo = load_reference()
        cls.path = cls.photo.parent / cls.config.character_grid
        cls.scene = load_character_scene(cls.path, strict=True)

    def controller(self, now):
        return ReferenceController(
            self.config,
            clock=lambda: now[0],
            output=Mock(no_audio=True),
            character_scene=self.scene,
        )

    def test_motion_uses_time_quantized_translation_and_separate_background_clock(self):
        states = [self.scene.sample(t) for t in (0, 0.5, 1, 1.5)]
        self.assertEqual(len({s.actors[0].shape for s in states}), 4)
        a, b = states[0].actors[0], self.scene.sample(1).actors[0]
        self.assertLess(b.x, a.x)
        self.assertAlmostEqual(a.x - b.x, self.scene.speed, delta=self.scene.pitch[0])
        p = self.scene.period
        self.assertEqual(self.scene.sample(0).scenery[:2], self.scene.sample(p).scenery[:2])
        self.assertNotEqual(self.scene.sample(0).actors, self.scene.sample(p).actors)
        self.assertEqual(
            self.scene.sample(0).actors[0].shape,
            self.scene.sample(self.scene.gait_period).actors[0].shape,
        )
        for fps in (30, 60, 144):
            now = [0.0]
            c = self.controller(now)
            for n in range(fps * 3):
                now[0] = (n + 1) / fps
                c.tick()
            self.assertEqual(c.character_state, self.scene.sample(3))
            c.close()

    def test_pause_survives_long_gap_without_tick_and_audio_changes_do_not_reset_it(self):
        now = [0.0]
        c = self.controller(now)
        now[0] = 0.75
        c.tick()
        frozen = c.character_state
        c.paused = True
        now[0] = 50
        c.tick()
        self.assertEqual(c.character_state, frozen)
        c.select("tone_1000")
        self.assertEqual(c.character_state, frozen)
        c.paused = False
        now[0] = 50.25
        c.tick()
        self.assertAlmostEqual(c.character_clock.elapsed, 1)
        self.assertEqual(c.character_state, self.scene.sample(1))
        self.assertGreater(c.analyzer.heights.max(), 0)
        before = c.character_clock.elapsed
        c.adjust_sync(500)
        c.select("silence")
        self.assertEqual(c.character_clock.elapsed, before)
        now[0] += 1
        c.tick()
        self.assertEqual(c.character_state, self.scene.sample(2))
        c.close()

    def test_clock_pause_is_idempotent(self):
        now = [100.0]
        clock = CharacterClock(lambda: now[0])
        now[0] += 2
        clock.pause(True)
        now[0] += 100
        clock.pause(True)
        self.assertEqual(clock.elapsed, 2)
        clock.pause(False)
        clock.pause(False)
        now[0] += 0.5
        self.assertEqual(clock.elapsed, 2.5)

    def test_silent_renderer_cache_changes_with_characters_and_freezes_at_same_state(self):
        r = ReferenceRenderer(self.config, self.photo, character_scene=self.scene)
        a = r.fitted(
            [0] * self.config.band_count, (1280, 640), character_state=self.scene.sample(0)
        )
        self.assertIs(
            a,
            r.fitted(
                [0] * self.config.band_count, (1280, 640), character_state=self.scene.sample(0)
            ),
        )
        b = r.fitted(
            [0] * self.config.band_count, (1280, 640), character_state=self.scene.sample(1)
        )
        self.assertNotEqual(pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(b, "RGB"))

    def test_old_photo_lights_are_removed_and_changes_cannot_escape_upper_roi(self):
        r = ReferenceRenderer(self.config, self.photo, character_scene=self.scene)
        blank = CharacterState((), ())
        rgb = pygame.surfarray.array3d(
            r.canvas([0] * self.config.band_count, character_state=blank)
        )
        static = pygame.surfarray.array3d(r.canvas([0] * self.config.band_count))
        x, y, w, h = self.scene.roi
        outside = np.ones(rgb.shape[:2], bool)
        outside[x : x + w, y : y + h] = False
        np.testing.assert_array_equal(rgb[outside], static[outside])
        self.assertLess(rgb[240:285, 40:90, 1].max(), 80)  # Original bright moon is gone.
        self.assertLess(rgb[550:600, 60:95, 1].max(), 80)  # Original camel's hump is gone.
        for t in (0, 3, 7, 14, 25, 26, 28, 300):
            frame = pygame.surfarray.array3d(
                r.canvas([0] * self.config.band_count, character_state=self.scene.sample(t))
            )
            np.testing.assert_array_equal(frame[outside], static[outside])
            self.assertFalse(frame[0].any())
            self.assertFalse(frame[:, 0].any())

    def test_foreground_never_erases_horizon_and_background_cache_is_bounded(self):
        panel = CharacterPanel(self.scene)
        ground = pygame.surfarray.array3d(panel.render(CharacterState((), ())))
        for t in np.linspace(0, 100, 240):
            state = self.scene.sample(float(t))
            frame = pygame.surfarray.array3d(panel.render(state))
            self.assertTrue(np.all(frame >= ground))
            self.assertLessEqual(len(state.actors), 5)
        self.assertLessEqual(len(panel.backgrounds), 12)

    def test_photo_reviewed_cells_match_the_source_and_unknown_is_not_off(self):
        photo = pygame.surfarray.array3d(pygame.image.load(str(self.photo))).transpose(1, 0, 2)
        light = np.minimum(photo[..., 1], photo[..., 2]).astype(float)
        raw = json.loads((self.photo.parent / "character_shapes.json").read_text(encoding="utf-8"))
        total = 0
        for name in ("walk_a", "walk_c"):
            shape = self.scene.shapes[name]
            x, y = raw["shapes"][name]["photo_origin"]
            mask = np.array([[v == "1" for v in row] for row in shape.rows])
            known = np.array([[v == "2" for v in row] for row in shape.confidence])
            yy, xx = np.indices(mask.shape)
            sampled = map_coordinates(
                light, [y + yy * self.scene.pitch[1], x + xx * self.scene.pitch[0]], order=1
            )
            self.assertFalse(np.any(known & mask & (sampled < 180)))
            self.assertFalse(np.any(known & ~mask & (sampled > 180)))
            self.assertTrue(any("0" in row for row in shape.confidence))
            total += int((known & mask).sum())
        self.assertGreater(total, 150)
        self.assertTrue(
            all(
                set("".join(self.scene.shapes[n].confidence)) == {"1"} for n in ("walk_b", "walk_d")
            )
        )

    def copy_bundle(self, folder):
        for name in (
            "character_grid.json",
            "character_shapes.json",
            "character_motion.json",
            "character_texture.png",
        ):
            shutil.copyfile(self.photo.parent / name, folder / name)
        return folder / self.path.name

    def test_missing_and_malformed_assets_fall_back_instead_of_breaking_spectrum(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            p = self.copy_bundle(folder)
            baseline = json.loads(p.read_text(encoding="utf-8"))
            for patch in (
                {"roi": [-1, 0, 1752, 158]},
                {"pitch": [float("nan"), 6.7]},
                {"shapes": "../other.json"},
                {"x_centers": [0, 0]},
                {"rows": True},
            ):
                p.write_text(json.dumps({**baseline, **patch}), encoding="utf-8")
                with self.assertLogs("car_dsp_lab.models.character_scene", "WARNING"):
                    self.assertIsNone(load_character_scene(p))
            p.write_text(json.dumps(baseline), encoding="utf-8")
            art = folder / "character_shapes.json"
            art.write_text('{"version":1,"shapes":{"broken":{}}}', encoding="utf-8")
            with self.assertLogs("car_dsp_lab.models.character_scene", "WARNING"):
                self.assertIsNone(load_character_scene(p))
                art.write_text("{", encoding="utf-8")
                self.assertIsNone(load_character_scene(p))
                self.assertIsNone(load_character_scene(folder / "missing.json"))
            with self.assertRaises(ValueError):
                load_character_scene(p, strict=True)

    def test_texture_corruption_falls_back_to_photo_and_spectrum_remains_drawable(self):
        with tempfile.TemporaryDirectory() as directory:
            p = self.copy_bundle(Path(directory))
            scene = load_character_scene(p, strict=True)
            scene.texture_path.write_bytes(b"broken texture")
            with self.assertLogs("car_dsp_lab.views.reference_view", "WARNING"):
                renderer = ReferenceRenderer(self.config, self.photo, character_scene=scene)
            self.assertIsNone(renderer.characters)
            frame = renderer.fitted(
                [10] * self.config.band_count, (960, 720), character_state=scene.sample(1)
            )
            self.assertEqual(frame.get_size(), (960, 720))
            normal = ReferenceRenderer(self.config, self.photo).fitted(
                [10] * self.config.band_count, (960, 720)
            )
            self.assertEqual(
                pygame.image.tobytes(frame, "RGB"), pygame.image.tobytes(normal, "RGB")
            )

    def test_calibration_clips_upper_grid_and_preserves_central_overlay(self):
        r = ReferenceRenderer(self.config, self.photo, character_scene=self.scene)
        baseline = pygame.surfarray.array3d(
            r.canvas([0] * self.config.band_count, calibration=True)
        )
        x, y, w, h = self.scene.roi
        outside = np.ones(baseline.shape[:2], bool)
        outside[x : x + w, y : y + h] = False
        for t in (3, 6, 28):
            frame = pygame.surfarray.array3d(
                r.canvas(
                    [0] * self.config.band_count,
                    calibration=True,
                    character_state=self.scene.sample(t),
                )
            )
            np.testing.assert_array_equal(frame[outside], baseline[outside])
        for size in ((640, 308), (960, 548), (1920, 948)):
            fitted = r.fitted(
                [0] * self.config.band_count, size, character_state=self.scene.sample(2)
            )
            self.assertEqual(fitted.get_size(), size)

    def test_invalid_runtime_state_is_contained(self):
        r = ReferenceRenderer(self.config, self.photo, character_scene=self.scene)
        bad = replace(
            self.scene.sample(1), actors=(replace(self.scene.sample(1).actors[0], shape="missing"),)
        )
        with self.assertLogs("car_dsp_lab.views.reference_view", "ERROR"):
            frame = r.canvas([0] * self.config.band_count, character_state=bad)
        self.assertIsNone(r.characters)
        self.assertEqual(frame.get_size(), (1774, 887))
        with self.assertRaises(ValueError):
            self.scene.sample(float("inf"))


if __name__ == "__main__":
    unittest.main()
