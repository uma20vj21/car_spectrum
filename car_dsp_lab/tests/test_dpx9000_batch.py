"""Regressions for band-driven Atlas, sound-field visits and dot repairs."""

import json
import os
import unittest
from copy import deepcopy

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import EQ_EXAMPLES, SOUND_FIELDS
from car_dsp_lab.models.dpx9000_opening import DSP_RELEASE_TIME
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_atlas import ATLAS_MOTION_BANDS, AtlasMotion
from car_dsp_lab.processing.dpx9000_modes import ASSETS
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum
from car_dsp_lab.views.reference_view import ReferenceRenderer


def packet(key, enabled=True):
    """One parent snapshot; preview must never modify it."""
    return {
        "dsp_enabled": enabled,
        "sound_field": key,
        "eq": {"enabled": False, "name": "Flat", "gains": [0.0] * 9},
        "playback": {"known": False, "playing": False, "position_s": 0},
    }


class BatchDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.display.init()
        pygame.font.init()
        cls.config, _ = load_reference()

    def display(self):
        """Use the real controller without audio or preference writes."""
        display = Display9000(self.config)
        display.action("skip")
        return display

    def tick(self, display, t):
        return display.tick(t, [12] * 11, 4, np.ones(11))

    def test_all_fields_are_distinct_and_notifications_do_not_extend_visits(self):
        d = self.display()
        signatures = []
        for key, name in SOUND_FIELDS.items():
            d.receive_parent(packet(key))
            started = d.club_started
            frame = self.tick(d, started + 2.1)
            self.assertTrue(d.state.dsp_active, key)
            self.assertEqual(frame.info.text, name)
            signatures.append((frame.red.tobytes(), frame.white.tobytes()))
            p = packet(key)
            p["playback"]["position_s"] = 4
            d.receive_parent(p)
            d.action("volume_more")
            self.assertEqual(d.club_started, started)
            self.assertTrue(d.state.dsp_active)
            self.tick(d, started + 10)
            self.assertFalse(d.state.dsp_active)
            d.receive_parent(p)
            self.assertFalse(d.state.dsp_active)
        self.assertEqual(len(set(signatures)), 11)

    def test_every_dsp_visit_animates_in_silence_including_existing_club(self):
        for key in SOUND_FIELDS:
            d = self.display()
            d.begin_scene(key, preview=True)
            poses = set()
            for second in np.arange(0, 5, 1 / 60):
                frame = d.tick(second, [0] * 11, 0, np.zeros(11))
                if second > 2:
                    poses.add(frame.red.tobytes() + frame.white.tobytes())
            self.assertGreater(len(poses), 2, key)
            self.assertFalse(d.state.dsp_enabled)
            self.assertTrue(d.state.dsp_active)

    def test_opening_defers_latest_field_and_off_cancels_it(self):
        for off in (False, True):
            d = Display9000(self.config)
            d.receive_parent(packet("k_theater"))
            self.assertTrue(d.club_pending)
            d.receive_parent(packet("k_church"))
            if off:
                d.receive_parent(packet("k_church", False))
            frame = self.tick(d, DSP_RELEASE_TIME + 0.01)
            self.assertEqual(d.state.dsp_active, not off)
            if not off:
                self.assertEqual(frame.info.text, "Church")

    def test_bypass_is_separate_from_dsp_off_and_eq_preempts_scenes(self):
        d = self.display()
        d.receive_parent(packet("k_bypass"))
        self.assertEqual(self.tick(d, 1).info.text, "Bypass")
        d.receive_parent(packet("k_bypass", False))
        self.assertFalse(d.state.dsp_active)
        d.receive_parent(packet("k_bypass"))
        self.assertTrue(d.state.dsp_active)
        p = packet("k_bypass")
        p["eq"].update(name="User", gains=[0, 1.5] + [0] * 7)
        d.receive_parent(p)
        self.assertFalse(d.state.dsp_active)
        self.assertEqual(self.tick(d, 2).info.kind, "eq_entry")

    def test_preview_cycles_every_field_without_writing_parent_and_all_off_blocks_it(self):
        d = self.display()
        p = packet("k_studio", False)
        d.receive_parent(p)
        before = deepcopy(p)
        seen = []
        for _ in SOUND_FIELDS:
            d.action("dsp_next")
            seen.append(d.state.dsp_scene)
            self.assertTrue(d.club_preview)
        self.assertEqual(set(seen), set(SOUND_FIELDS))
        self.assertEqual(d.parent, before)
        self.assertEqual(p, before)
        self.assertFalse(d.state.dsp_enabled)
        d.action("clock")
        self.assertFalse(d.state.dsp_active)
        d.action("source_ALL_OFF")
        d.action("dsp_preview")
        self.assertFalse(d.state.dsp_active)

    def test_legacy_packets_do_not_invent_an_unknown_sound_field(self):
        d = self.display()
        p = packet("k_disco")
        del p["sound_field"]
        d.receive_parent(p)
        self.assertFalse(d.state.dsp_active)

    def test_photo_dsp_legend_follows_effective_parent_state_during_preview(self):
        d = self.display()
        config, photo = load_reference()
        scene = load_character_scene(photo.parent / config.character_grid, strict=True)
        renderer = ReferenceRenderer(config, photo, character_scene=scene)
        images = []
        for enabled in (True, False):
            d.receive_parent(packet("k_theater", enabled))
            d.action("dsp_preview")
            frame = self.tick(d, d.elapsed + 1)
            self.assertEqual(frame.dsp_enabled, enabled)
            canvas = renderer.canvas([12] * 11, visual=frame)
            pixels = pygame.surfarray.array3d(canvas.subsurface(renderer.dsp_roi)).astype(float)
            images.append(
                int(((pixels[..., 1] > 90) & (pixels[..., 1] > pixels[..., 0] * 2)).sum())
            )
        self.assertGreater(images[0], 100)
        self.assertEqual(images[1], 0)

    def test_eq_fronts_reveal_from_centre_instead_of_replacing_the_whole_curve(self):
        d = self.display()
        d.state.eq_gains = EQ_EXAMPLES["Pops"]
        d.state.eq_name = "Pops"
        d.action("eq_preset")
        frame = self.tick(d, 1 / 30)
        old = d.patterns.eq_curve(EQ_EXAMPLES["Pops"])
        new = d.patterns.eq_curve(EQ_EXAMPLES["Dance"])
        for bit, mask in enumerate((frame.red, frame.white)):
            np.testing.assert_array_equal(mask[:, :5], old[bit][:, :5])
            if bit == 1:
                np.testing.assert_array_equal(mask[:, 28:35], new[bit][:, 28:35])
        self.assertGreater(frame.red[12:14, 29:35].sum(), 0)
        self.assertEqual(
            np.flatnonzero((frame.white > 0).sum(0) > 10).tolist(), [22, 23, 24, 38, 39, 40]
        )
        later = self.tick(d, 0.18)
        np.testing.assert_array_equal(later.red, new[0])
        np.testing.assert_array_equal(later.white, new[1])

    def test_band_fields_use_khz_keep_fractional_db_and_do_not_sweep_on_every_edit(self):
        d = self.display()
        for band, frequency in ((0, "60Hz"), (4, "1kHz"), (6, "4kHz"), (7, "8kHz"), (8, "16kHz")):
            d.state.eq_band = band
            d.state.eq_gains = tuple(1.5 if i == band else 0 for i in range(9))
            d.begin_eq(band=True)
            info = self.tick(d, d.elapsed + 0.2).info
            self.assertEqual((info.kind, info.text, info.value), ("eq_band", frequency, "+1.5"))
            self.assertIsNone(d.eq_sweep_started)
            d.action("eq_more")
            self.assertIsNone(d.eq_sweep_started)
            self.assertEqual(self.tick(d, d.elapsed + 0.1).info.value, "+2.5")

    def test_known_thin_frames_and_red_planes_neither_collapse_nor_inflate(self):
        patterns = self.display().patterns
        for name, index, bit in (
            ("white_3", 51, 2),
            ("white_5", 34, 2),
            ("white_7", 10, 2),
            ("white_8", 17, 2),
            ("red_4", 15, 1),
            ("driving", 30, 1),
        ):
            motion = patterns.motion[name]
            fps = motion.sequence.fps
            a = motion.at(index / fps, bit).sum()
            b = motion.at((index + 1) / fps, bit).sum()
            for fraction in (0.25, 0.5, 0.75):
                mid = motion.at((index + fraction) / fps, bit)
                self.assertTrue(min(a, b) <= mid.sum() <= max(a, b), (name, fraction))
                self.assertTrue(np.isin(mid, [0, 1]).all())

    def test_repaired_layers_obey_colour_lattice_and_preserve_source_timing(self):
        d = self.display()
        white = np.indices((32, 64)).sum(0) % 2 == 0
        batch = json.loads((ASSETS / "batch_art.json").read_text(encoding="utf-8"))
        seqs = [d.patterns.sequences[name] for name in batch["sequences"]]
        seqs += [engine.motion for key, engine in d.sound_fields.items() if key != "k_club"]
        for sequence in seqs:
            self.assertFalse((sequence.frames[:, white] & 1).any())
            self.assertFalse((sequence.frames[:, ~white] & 2).any())
        self.assertEqual(len(d.patterns.sequences["source_tuner"].frames), 42)
        self.assertEqual(len(d.patterns.sequences["source_aux"].frames), 30)
        self.assertEqual(EQ_EXAMPLES["Rock"], (6, 6, 2, -2, 0, 0, 0, 0, 2))


class AtlasBandTests(unittest.TestCase):
    def test_real_stereo_pcm_separates_four_bands_without_phase_cancellation(self):
        config, _ = load_reference()
        analyzer = ReferenceSpectrum(config)
        for band, freq in enumerate((110, 330, 1100, 8000)):
            bin_ = round(freq * config.fft_size / config.sample_rate)
            pcm = 0.3 * np.sin(2 * np.pi * bin_ * np.arange(config.fft_size) / config.fft_size)
            analyzer.targets(np.column_stack((pcm, -pcm)))
            self.assertEqual(int(analyzer.atlas_target.argmax()), band)
            self.assertGreater(analyzer.atlas_target[band], 0.7)
            self.assertLess(np.delete(analyzer.atlas_target, band).max(), 0.02)

    def test_each_continent_moves_towards_centre_on_its_pcm_accent(self):
        """An accent translates a coastline and leaves the other coastlines in place."""
        config, _ = load_reference()
        analyzer = ReferenceSpectrum(config)
        for band, hz in enumerate((70, 141, 328, 1102, 8004)):
            with self.subTest(hz=hz):
                atlas = AtlasMotion()
                region = next(i for i, item in enumerate(atlas.regions)
                              if item["name"] == ATLAS_MOTION_BANDS[band])
                t = np.arange(config.fft_size) / config.sample_rate
                wave = 0.12 * np.sin(2 * np.pi * hz * t)
                analyzer.targets(np.column_stack((wave, -wave)))
                for _ in range(6):
                    atlas.advance(analyzer.atlas_motion_target, 1 / 60)
                mask = atlas.render()

                coast = atlas.points[region]
                moved = atlas.poses[region][2]
                centre, half = (15.5, 31.5), (16, 32)
                self.assertEqual(len(coast), len(moved), "Keep the whole coastline")
                self.assertLess(np.linalg.norm((moved.mean(axis=0) - centre) / half),
                                np.linalg.norm((coast.mean(axis=0) - centre) / half))
                self.assertTrue(mask[tuple(moved.T)].all())
                self.assertTrue((mask[tuple(coast.T)] == 0).any(), "The old coastline must move")
                expected = atlas.base.copy()
                expected[tuple(coast.T)] = 0
                expected[tuple(moved.T)] = 1
                np.testing.assert_array_equal(mask, expected)
                for i, points in enumerate(atlas.points):
                    if i != region:
                        self.assertTrue(mask[tuple(points.T)].all(), atlas.regions[i]["name"])
                yy, xx = np.indices(mask.shape)
                self.assertFalse(mask[(xx + yy) % 2 != 0].any())
                self.assertTrue(np.isin(mask, [0, 1]).all())

                for _ in range(60):
                    atlas.advance(np.zeros(5), 1 / 60)
                np.testing.assert_array_equal(atlas.render(), atlas.base)

    def test_atlas_detects_an_accent_above_the_shared_band_ceiling(self):
        """Preserve dynamics at ordinary music levels even when old band values clip."""
        config, _ = load_reference()
        analyzer = ReferenceSpectrum(config)
        atlas = AtlasMotion()
        t = np.arange(config.fft_size) / config.sample_rate
        carrier = np.sin(2 * np.pi * 1102 * t)
        analyzer.targets(0.16 * carrier)
        self.assertEqual(analyzer.atlas_target[2], 1)
        baseline = analyzer.atlas_motion_target.copy()
        for _ in range(90):
            atlas.advance(baseline, 1 / 60)
        standing = atlas.render().copy()
        analyzer.targets(0.64 * carrier)
        self.assertEqual(analyzer.atlas_target[2], 1)
        for _ in range(4):
            atlas.advance(analyzer.atlas_motion_target, 1 / 60)
        self.assertGreater(atlas.steps_now[0], 0)
        self.assertFalse(np.array_equal(atlas.render(), standing))

    def test_south_america_moves_its_upper_coast_and_leaves_the_floor_endpoint(self):
        """Prevent the detached foot-dot seen in the moving screenshot."""
        atlas = AtlasMotion()
        for _ in range(6):
            atlas.advance([0, 1, 0, 0, 0], 1 / 60)
        white = atlas.render()
        self.assertEqual(atlas.steps_now, (0, 0, 0, 0, 2))
        self.assertTrue(white[31, 21:44:2].all())
        self.assertEqual(white[29, 45], 0, "The rightmost floor dot must not travel with South America")
        self.assertTrue(white[17, 51:60:2].all(), "The upper edge of South America moves too")
        self.assertFalse(white[19, 49], "No remnant of the old coastline")

    def test_combined_poses_only_light_fixed_or_translated_coastline_sites(self):
        """Exercise simultaneous accents, including two outlines crossing a site."""
        atlas = AtlasMotion()
        from itertools import product

        self.assertEqual(int(atlas.base.sum()), 239)
        for steps in product(range(3), repeat=5):
            atlas.steps_now = steps
            white = atlas.render()
            sites = {tuple(p) for p in np.argwhere(atlas.fixed)}
            for index, step in enumerate(steps):
                sites.update(map(tuple, atlas.poses[index][step]))
            self.assertEqual({tuple(p) for p in np.argwhere(white)}, sites, steps)
            self.assertTrue(white[31, 21:44:2].all(), steps)


if __name__ == "__main__":
    unittest.main()
