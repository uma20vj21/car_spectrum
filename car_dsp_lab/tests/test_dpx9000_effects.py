"""Display regressions for timing, independent controls, parent messages and fonts."""

import io
import json
import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.controllers.dpx9000_parent import Parent9000
from car_dsp_lab.models.aux_media import AuxMedia
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import MODE_NAMES, Info9000
from car_dsp_lab.models.dpx9000_opening import RETURN_TIME, RETURN_WIPE_DURATION
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.dpx9000_text import Text9000
from car_dsp_lab.views.reference_view import ReferenceRenderer, ReferenceView


class Display9000Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.display.init()
        pygame.font.init()
        cls.config, cls.photo = load_reference()
        cls.scene = load_character_scene(cls.photo.parent / cls.config.character_grid, strict=True)

    def display(self):
        d = Display9000(self.config)
        d.action("skip")
        return d

    def tick(self, d, time, strength=1):
        return d.tick(time, [15] * 11, 4, np.ones(11) * strength)

    def test_camel_holds_position_and_pose_then_jumps_eight_dots(self):
        a = self.scene.sample(0)
        for t in (0.01, 0.1, 0.233, 0.4, 0.494):
            self.assertEqual(a, self.scene.sample(t))
        b = self.scene.sample(0.495)
        self.assertNotEqual(a.actors[0].shape, b.actors[0].shape)
        self.assertAlmostEqual(a.actors[0].x - b.actors[0].x, 8 * self.scene.pitch[0], places=3)
        self.assertEqual(b, self.scene.sample(0.989))

    def test_camel_long_clip_retains_mean_speed_on_whole_dot_jumps(self):
        initial = sorted(a.x for a in self.scene.sample(0).actors)
        for tick in (14, 28, 42, 56):
            positions = sorted(a.x for a in self.scene.sample(tick * self.scene.hold_s).actors)
            self.assertEqual(len(initial), len(positions))
            self.assertLess(
                max(abs(a - b) for a, b in zip(initial, positions)), self.scene.pitch[0]
            )
        displacement = []
        for tick in range(40):
            displacement.append(round(tick * self.scene.mean_step_dots))
        self.assertEqual(set(np.diff(displacement)), {7, 8})

    def test_cd_md_and_fake_playback_pages_are_omitted(self):
        d = self.display()
        seen = []
        for _ in range(6):
            d.action("src")
            seen.append(d.state.source)
            for _ in range(4):
                d.action("disp")
                self.assertNotIn(d.state.page, ("P-TIME", "A-TIME"))
        self.assertEqual(seen, ["AUX", "ALL_OFF", "TUNER"] * 2)
        for source in ("CD", "MD", "DISC_CH"):
            with self.assertRaises(ValueError):
                d.action("source_" + source)
        d.action("external")
        seen = []
        for _ in range(4):
            d.action("src")
            seen.append(d.state.source)
        self.assertNotIn("AUX", seen)

    def test_clock_uses_wall_time_at_am_pm_and_midnight_boundaries(self):
        d = self.display()
        d.action("clock")
        for hour, minute, expected, period in (
            (0, 0, "12:00", "AM"),
            (11, 59, "11:59", "AM"),
            (12, 0, "12:00", "PM"),
            (23, 59, "11:59", "PM"),
        ):
            d.wall_clock = lambda h=hour, m=minute: datetime(2026, 11, 8, h, m, 59, tzinfo=UTC)
            info = self.tick(d, 1).info
            self.assertEqual(info.value, expected)
            self.assertEqual(info.period, period)

    def test_opening_replay_and_last_source_wins(self):
        d = self.display()
        d.action("opening")
        first = self.tick(d, 0)
        self.assertEqual(first.effect, "opening")
        self.assertEqual(first.upper.shape, (24, 265))
        self.assertEqual(self.tick(d, 8).effect, "")
        d.action("opening")
        replay = self.tick(d, 8)
        np.testing.assert_array_equal(first.upper, replay.upper)
        d.action("source_AUX")
        self.tick(d, 8.1)
        d.action("source_TUNER")
        self.assertEqual(self.tick(d, 8.2).effect, "source_tuner")
        self.assertEqual(self.tick(d, 20).effect, "")
        self.assertEqual(d.state.source, "TUNER")
        d.action("source_TUNER")
        self.assertEqual(d.effect, "")

    def test_opening_logo_holds_one_pose_and_releases_into_scatter(self):
        """Keep the finished glyphs stable through the hold at either display cadence."""
        d = self.display()
        d.action("opening")
        intro = self.tick(d, 46 / 30).upper
        master = self.tick(d, 47 / 30).upper
        y, x = np.nonzero(master)
        self.assertEqual((np.ptp(x) + 1, np.ptp(y) + 1), (112, 12))
        self.assertFalse(master[(15, 7, 9, 14, 13), (84, 114, 156, 180, 189)].any())
        self.assertFalse(np.array_equal(intro, master))
        for i in range(95, 166):
            np.testing.assert_array_equal(self.tick(d, i / 60).upper, master, err_msg=str(i))
        self.assertFalse(np.array_equal(self.tick(d, 83 / 30).upper, master))
        self.assertFalse(np.array_equal(self.tick(d, 88 / 30).upper, master))
        np.testing.assert_array_equal(self.tick(d, 89 / 30).upper, master)
        np.testing.assert_array_equal(
            self.tick(d, 90 / 30).upper, d.patterns.sequences["opening_upper"].frames[64]
        )

    def test_source_banner_holds_then_moves_left_at_measured_steps(self):
        d = self.display()
        d.action("source_AUX")
        d.action("source_TUNER")
        self.assertEqual(self.tick(d, 0.1).info.kind, "characters")
        a = self.tick(d, 0.3).info
        b = self.tick(d, 0.5).info
        c = self.tick(d, 0.9).info
        self.assertEqual(a.offset, -65)
        self.assertEqual(a, b)
        self.assertEqual(c.offset, -40)
        d.action("source_AUX")
        self.assertEqual(self.tick(d, 2.2).info.text, "Aux Mode")
        d.action("source_TUNER")
        self.assertEqual(self.tick(d, 2.5).info.offset, -65)
        self.assertEqual(self.tick(d, 2.9).info.offset, -65)
        self.assertEqual(self.tick(d, 3.1).info.offset, -40)

    def test_all_thirteen_presets_are_live_and_special_colours_are_coupled(self):
        d = self.display()
        signatures = []
        for index, name in enumerate(MODE_NAMES):
            d.state.analyzer = index
            d.state.custom = False
            frame = self.tick(d, index + 1)
            self.assertEqual(d.mode_label(), name)
            self.assertEqual(frame.red.shape, (32, 64))
            self.assertEqual(frame.white.shape, (32, 64))
            signatures.append((frame.red.tobytes(), frame.white.tobytes()))
            for colour in (frame.red, frame.white):
                self.assertTrue(np.isfinite(colour).all())
                self.assertGreaterEqual(colour.min(), 0)
                self.assertLessEqual(colour.max(), 1)
            if index >= 10:
                red, white = d.state.red, d.state.white
                d.action("red")
                d.action("white")
                self.assertEqual((red, white), (d.state.red, d.state.white))
                self.assertFalse(d.state.custom)
        self.assertEqual(len(set(signatures)), 13)
        d.state.analyzer = 2
        on = self.tick(d, 15, 1)
        off = self.tick(d, 16, 0)
        self.assertGreater(on.red.sum() + on.white.sum(), 0)
        self.assertEqual(off.red.sum() + off.white.sum(), 0)

    def test_colour_scan_off_and_four_dot_bars_keep_gaps(self):
        d = self.display()
        d.state.custom = True
        d.state.red = 11
        d.state.white = 1
        frame = self.tick(d, 1)
        self.assertEqual(frame.red.sum(), 0)
        c = self.config
        mask = d.patterns.bars([20] * 11, peaks=False)
        active = np.flatnonzero(mask.any(axis=0))
        self.assertEqual(len(active), 44)
        for i in range(11):
            col = c.band_column(i)
            self.assertTrue(mask[:, col : col + 4].any(axis=0).all())
            self.assertFalse(mask[:, col + 4].any())
        d.state.red = d.state.white = 10
        self.assertEqual(d.mode_label(), "RED-scn/WHT-scn")
        self.tick(d, 30)

    def test_wht2_is_a_continuous_surface_and_wht10_has_eleven_bars(self):
        d = self.display()
        s = d.state
        s.custom, s.red = True, 11
        s.white = 1
        mountain = self.tick(d, 1).white
        self.assertTrue(mountain.any(axis=0).all())
        s.white = 9
        bars = self.tick(d, 1).white
        self.assertEqual(np.count_nonzero(bars.any(axis=0)), 44)
        for col in range(9, 60, 5):
            self.assertFalse(bars[:, col].any())

    def test_peak_hold_draws_two_distinct_four_column_bands(self):
        d = self.display()
        d.state.custom, d.state.red, d.state.white = True, 11, 1
        surface = np.zeros(64)
        surface[29], surface[33] = 16, 12
        frame = d.tick(1, [0] * 11, 0, np.ones(11), surface=surface)
        self.assertTrue(frame.white[:, 28:36].any(axis=0).all())
        self.assertGreater(frame.white[:, 28:32].sum(), frame.white[:, 32:36].sum())
        self.assertFalse(frame.white[:, :28].any() or frame.white[:, 36:].any())

    def test_peak_hold_white_preserves_peaks_over_a_falling_surface(self):
        d = self.display()
        d.state.custom, d.state.red, d.state.white = True, 11, 1
        inputs = np.zeros(16)
        inputs[7] = 0.68
        for i in range(1, 16):
            high = d.tick(i / 60, [0] * 11, 0, np.ones(11), peak_hold_targets=inputs).white
        row = np.flatnonzero(high[:, 28:32].any(axis=1))[0]
        np.testing.assert_array_equal(np.flatnonzero(high[row]), [28, 30])
        self.assertFalse(high[row + 1 : row + 4, 28:32].any())
        inputs.fill(0)
        early = d.tick(16 / 60, [0] * 11, 0, np.zeros(11), peak_hold_targets=inputs).white
        self.assertEqual(np.flatnonzero(early[:, 28:32].any(axis=1))[0], row)
        for i in range(17, 60):
            mid = d.tick(i / 60, [0] * 11, 0, np.zeros(11), peak_hold_targets=inputs).white
        falling_row = np.flatnonzero(mid[:, 28:32].any(axis=1))[0]
        self.assertGreater(falling_row, row)
        self.assertEqual(falling_row % 2, 0)
        self.assertEqual(int(mid.sum()), 2)
        end = d.tick(4, [0] * 11, 0, np.zeros(11), peak_hold_targets=inputs)
        self.assertFalse(end.white.any())

    def test_peak_hold_raises_the_active_midrange_and_leaves_empty_bands_dark(self):
        from car_dsp_lab.processing.dpx9000_peak_hold import PeakHoldWhite

        weak = np.zeros(16)
        weak[6:11] = 0.32
        strong = weak.copy()
        strong[8:11] = 0.70
        low, high = PeakHoldWhite(), PeakHoldWhite()
        low.advance(weak, 0.3)
        high.advance(strong, 0.3)
        self.assertGreater(high.body[6], low.body[6] + 1)
        self.assertTrue((high.body[8:11] > low.body[8:11]).all())
        mask = high.render()
        self.assertFalse(mask[:, :24].any() or mask[:, 44:].any())

    def test_peak_hold_red_moves_pairs_in_opposite_directions(self):
        d = self.display()
        d.state.custom, d.state.red, d.state.white = True, 1, 11
        a = self.tick(d, 8 / 30).red
        b = self.tick(d, 12 / 30).red
        columns = np.arange(64)
        interior = (columns >= 12) & (columns < 56)
        np.testing.assert_array_equal(np.flatnonzero((a[1] > 0) & interior), [40, 42])
        np.testing.assert_array_equal(np.flatnonzero((b[1] > 0) & interior), [48, 50])
        np.testing.assert_array_equal(np.flatnonzero((a[3] > 0) & interior), [24, 26])
        np.testing.assert_array_equal(np.flatnonzero((b[3] > 0) & interior), [20, 22])
        np.testing.assert_array_equal(np.flatnonzero((a[9] > 0) & interior), [12, 14])
        self.assertFalse(self.tick(d, (8 + 51) / 30).red[9, interior].any())
        np.testing.assert_array_equal(
            np.flatnonzero((self.tick(d, (8 + 106) / 30).red[9] > 0) & interior), [12, 14]
        )

    def test_pcm_surface_and_bar_analysis_share_fft_without_stereo_cancellation(self):
        from car_dsp_lab.audio.reference_audio import tone
        from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum

        peaks = []
        for name in ("tone_100", "tone_1000", "tone_8000"):
            analyzer = ReferenceSpectrum(self.config)
            mono = tone(name).window(48000, self.config.fft_size)[:, 0]
            target = analyzer.targets(np.column_stack((mono, -mono)))
            self.assertGreater(target.max(), 0.1)
            self.assertEqual(analyzer.surface_target.shape, (64,))
            peaks.append(int(np.argmax(analyzer.surface_target)))
            analyzer.follow(target, 0.1)
            self.assertGreater(analyzer.surface.max(), 0)
            before = analyzer.surface.max()
            silence = analyzer.targets(np.zeros((self.config.fft_size, 2)))
            analyzer.follow(silence, 0.1)
            self.assertLess(analyzer.surface.max(), before)
        self.assertLess(peaks[0], peaks[1])
        self.assertLess(peaks[1], peaks[2])

    def test_audio_level_does_not_scale_lit_core_brightness_or_animation_rate(self):
        a, b = self.display(), self.display()
        for display in (a, b):
            display.state.custom = True
            # Atlas now deliberately responds to separate PCM bands. Use the
            # ordinary Illusion motif to retain the constant-clock regression.
            display.state.red, display.state.white = 3, 3
        for second in np.arange(0, 2, 1 / 60):
            weak, loud = self.tick(a, second, 0.04), self.tick(b, second, 1)
            np.testing.assert_array_equal(weak.red, loud.red)
            np.testing.assert_array_equal(weak.white, loud.white)
            self.assertTrue(set(np.unique(weak.red)).issubset({0, 1}))
            self.assertTrue(set(np.unique(weak.white)).issubset({0, 1}))
        self.assertAlmostEqual(a.patterns.red_phase, b.patterns.red_phase)

    def test_silence_hold_and_hysteresis_prevent_audio_threshold_chatter(self):
        d = self.display()
        self.tick(d, 1, 0.1)
        for t in (1.1, 1.2, 1.3, 1.4):
            self.tick(d, t, 0.001)
            self.assertTrue(d.patterns.active)
        self.tick(d, 1.51, 0)
        self.assertFalse(d.patterns.active)
        self.tick(d, 1.6, 0.005)
        self.assertFalse(d.patterns.active)
        self.tick(d, 1.7, 0.02)
        self.assertTrue(d.patterns.active)

    def test_colour_changes_wipe_and_latest_selection_wins(self):
        d = self.display()
        d.action("red")
        self.assertEqual(self.tick(d, 0).effect, "colour_wipe")
        self.tick(d, 0.6)
        d.action("white")
        self.assertEqual(self.tick(d, 0.7).effect, "colour_wipe")
        self.assertEqual(self.tick(d, 1.1).effect, "colour_wipe")
        self.assertEqual(self.tick(d, 1.21).effect, "")
        d.action("eq")
        self.assertEqual(d.wipe_started, None)

    def test_named_changes_use_short_stripes_then_the_selected_mode(self):
        d = self.display()
        d.state.custom = False
        for mode in range(13):
            d.state.analyzer = (mode - 1) % 13
            d.action("mode_next")
            started = d.elapsed
            self.assertEqual(d.state.analyzer, mode)
            for age in (0, 0.15, 0.3, 0.55):
                frame = self.tick(d, started + age)
                self.assertEqual(frame.effect, "colour_wipe")
                self.assertEqual(frame.info.text, MODE_NAMES[mode])
                # Every transition is the isolated stripe table, rather than
                # the normal WHT-1/world-map picture from the former tail.
                expected = d.patterns.sequences["colour_wipe"].at(age, loop=False)
                np.testing.assert_array_equal(frame.red, (expected & 1) > 0)
                np.testing.assert_array_equal(frame.white, (expected & 2) > 0)
            entry = {0: "atlas_entry", 2: "heart_entry", 6: "spiders_entry"}.get(mode, "")
            self.assertEqual(self.tick(d, started + 0.61).effect, entry)
            if mode == 0:
                self.assertEqual(self.tick(d, started + 1.71).effect, "")
            if mode == 6:
                self.assertEqual(self.tick(d, started + 1.88).effect, "")
        d.action("mode_next")
        self.tick(d, d.elapsed + 0.2)
        d.action("mode_previous")
        self.assertEqual(d.state.analyzer, 12)
        self.assertEqual(self.tick(d, d.elapsed + 0.59).effect, "colour_wipe")
        self.assertEqual(self.tick(d, d.elapsed + 0.02).effect, "")

    def test_heart_enlargement_plays_once_after_wipe_and_resets_on_reselection(self):
        d = self.display()
        d.state.custom, d.state.analyzer = False, 1
        d.action("mode_next")
        small = self.tick(d, 0.61, 0)
        grown = self.tick(d, 0.99, 0)
        flash = self.tick(d, 1.15, 0)
        split = self.tick(d, 1.18, 0)
        self.assertEqual(small.effect, "heart_entry")
        self.assertGreater(small.red.sum(), 0)
        self.assertGreater(grown.red.sum(), small.red.sum())
        self.assertEqual(flash.red.sum(), 1024)
        self.assertFalse(split.red[:, 29:41].any() or split.white.any())
        normal = self.tick(d, 1.21)
        self.assertEqual(normal.effect, "")
        self.assertTrue(normal.white[24:].any())
        self.assertFalse(normal.white[:, 24:].any())
        motion = d.patterns.motion["red_3"]
        repeated = motion.at(motion.sequence.duration + 1.1 / 30, 1)
        self.assertTrue(repeated[30:, 33:47].any())
        for age in np.arange(1.22, 9, 1 / 30):
            self.assertLess(self.tick(d, age).red.sum(), 512)
        d.action("mode_next")
        self.assertEqual(self.tick(d, d.elapsed + 0.65).effect, "")
        d.action("mode_previous")
        np.testing.assert_array_equal(self.tick(d, d.elapsed + 0.61, 0).red, small.red)

    def test_heart_independent_colours_share_the_complete_held_poses(self):
        named, custom = self.display(), self.display()
        named.state.custom, named.state.analyzer = False, 2
        custom.state.custom, custom.state.red, custom.state.white = True, 2, 11
        for step in (2, 3, 6, 10, 20, 22):
            time = (step + 0.5) / 30
            sample = self.tick(named, time)
            red = self.tick(custom, time)
            np.testing.assert_array_equal(red.red, sample.red)
            self.assertFalse(red.white.any())
            custom.state.red, custom.state.white = 11, 2
            white = self.tick(custom, time)
            np.testing.assert_array_equal(white.white, sample.white)
            self.assertFalse(white.red.any())
            custom.state.red, custom.state.white = 2, 11

    def test_right_heart_appears_in_both_colours_and_moves_toward_the_centre(self):
        from car_dsp_lab.processing.dpx9000_geometry import WHITE

        display = self.display()
        display.state.custom, display.state.analyzer = False, 2
        motion = display.patterns.motion["white_3"]
        measured = []
        for frame, bit in ((20, 1), (22, 2), (25, 1), (26, 2), (29, 1), (31, 2), (33, 1), (34, 2)):
            time = (frame + 0.5) / 30
            poses = motion.right.at(time)
            active = (poses & bit) != 0
            y, x = np.nonzero(active)
            measured.append((x.mean(), y.mean(), active.sum()))
            sample = self.tick(display, time)
            np.testing.assert_array_equal((sample.red if bit == 1 else sample.white)[active], 1)
            self.assertTrue(np.all(WHITE[active] == (bit == 2)))
            self.assertFalse((poses & (3 ^ bit)).any())
        positions = np.array(measured)
        self.assertTrue((np.diff(positions[:, 1]) < 0).all())
        self.assertTrue((np.diff(positions[1:, 0]) < 0).all())
        self.assertTrue((np.diff(positions[1:, 2]) < 0).all())
        self.assertEqual(motion.right.duration, 2)

    def test_wipe_is_cancelled_by_new_page_source_or_eq(self):
        for action in ("clock", "disp", "opening", "eq", "eq_preset", "src"):
            with self.subTest(action=action):
                d = self.display()
                d.action("mode_next")
                self.tick(d, 0.1)
                d.action(action)
                self.assertIsNone(d.wipe_started)
                self.assertNotEqual(self.tick(d, 0.2).effect, "colour_wipe")

    def test_central_opening_preserves_red_band_spacing_and_complete_flash(self):
        d = self.display()
        d.action("opening")
        for number, red_rows in (
            (33, (0, 1, 2, 6, 7, 8, 11, 13, 18, 20, 23, 24, 25, 29, 30, 31)),
            (49, (9, 10, 11, 14, 17, 20, 21, 22)),
        ):
            with self.subTest(frame=number):
                frame = self.tick(d, number / 30)
                self.assertEqual(tuple(np.flatnonzero(frame.red.any(axis=1))), red_rows)
        frame = self.tick(d, 2)
        self.assertEqual(frame.effect, "opening")
        # The reference's 13.5s full-plane flash is intentional; JPEG loss
        # must not leave holes, and white/red cannot occupy the same emitter.
        self.assertEqual(int((frame.red > 0).sum()), 1024)
        self.assertEqual(int((frame.white > 0).sum()), 1024)
        self.assertTrue(((frame.red > 0) ^ (frame.white > 0)).all())

    def test_opening_fade_reaches_every_region_and_returns_to_current_page(self):
        """Check the actual pixels including fixed legends, letterboxing and replay."""
        d = self.display()
        d.action("source_AUX")
        d.action("opening")
        renderer = ReferenceRenderer(self.config, self.photo, character_scene=self.scene)
        heights = [15] * 11

        def pixels(age):
            visual = self.tick(d, age)
            return pygame.surfarray.array3d(renderer.fitted(heights, (900, 540), visual=visual))

        self.assertFalse(pixels(0.9).any())
        self.assertGreater(pixels(0.94).max(), 0)
        lit = pixels(4.0)
        dim = pixels(4.47)
        for region in (
            (slice(0, 900), slice(45, 130)),
            (slice(0, 160), slice(160, 475)),
            (slice(175, 740), slice(160, 440)),
            (slice(770, 900), slice(160, 475)),
            (slice(175, 740), slice(452, 475)),
        ):
            self.assertGreater(dim[region].max(), 0)
            self.assertLess(dim[region].max(), lit[region].max())
        self.assertFalse(pixels(4.8).any())
        self.assertTrue(pixels(RETURN_TIME).any())
        self.assertEqual(d.frame.info.text, "Aux Mode")
        self.assertEqual(d.frame.text_brightness, 0)
        self.assertEqual(d.frame.effect, "colour_wipe")
        self.assertIsNone(d.frame.opening_lights)
        middle = pixels(RETURN_TIME + 0.2)
        level = d.frame.text_brightness
        self.assertGreater(level, 0)
        self.assertLess(level, 255)
        full = pixels(RETURN_TIME + 0.41)
        self.assertEqual(d.frame.text_brightness, 255)
        self.assertGreater(full[:, 45:130].sum(), middle[:, 45:130].sum())
        pixels(RETURN_TIME + RETURN_WIPE_DURATION)
        self.assertEqual(d.frame.effect, "")
        d.action("opening")
        self.assertFalse(pixels(RETURN_TIME + 0.8).any())
        d.action("skip")
        self.assertTrue(pixels(RETURN_TIME + 0.81).any())

    def test_upper_text_fades_when_label_changes_without_restarting_the_timeline(self):
        d = self.display()
        d.action("source_AUX")
        d.action("skip")
        first = AuxMedia.read({"title": "First song", "position": 10, "timeline_available": True}, 1)
        d.receive_media(first, 1)
        self.assertEqual(self.tick(d, 1).text_brightness, 0)
        self.assertEqual(self.tick(d, 1.41).text_brightness, 255)
        d.receive_media(AuxMedia.read({"title": "First song", "position": 11,
                                     "timeline_available": True}, 2), 2)
        steady = self.tick(d, 2)
        self.assertEqual(steady.info.value, "0:11")
        self.assertEqual(steady.text_brightness, 255)
        next_song = AuxMedia.read({"title": "Next song"}, 3)
        d.receive_media(next_song, 3)
        self.assertEqual(self.tick(d, 3).text_brightness, 0)
        self.assertEqual(self.tick(d, 3.41).text_brightness, 255)

    def test_driving_rings_keep_hollow_interiors_and_red_rails(self):
        d = self.display()
        motion = d.patterns.motion["driving"]
        self.assertEqual(motion.sequence.fps, 30)
        a = motion.at(1, 2)
        # Large hollow left/right rings at IG 132.0s. The central bottom
        # mound and small intersecting contours are separate residual art.
        self.assertFalse(a[12:20, 12:22].any())
        self.assertFalse(a[12:20, 42:52].any())
        self.assertGreater(a.sum(), 150)
        red = motion.at(1, 1)
        self.assertGreater(red.sum(), 100)
        self.assertFalse(red[:15].any())
        for age in np.arange(0, 2.4, 1 / 60):
            for bit in (1, 2):
                cells = motion.at(age, bit)
                self.assertTrue(np.isin(cells, [0, 1]).all())

    def test_driving_intermediate_frames_do_not_double_or_lose_emitter_count(self):
        motion = self.display().patterns.motion["driving"]
        for index in range(len(motion.sequence.frames) - 1):
            a = motion.at(index / 30, 2).sum()
            b = motion.at((index + 1) / 30, 2).sum()
            for fraction in (0.25, 0.5, 0.75):
                count = motion.at((index + fraction) / 30, 2).sum()
                # Counts may change with the real pose. The interpolation
                # itself must neither brighten the display nor merge dots.
                self.assertGreaterEqual(count, min(a, b))
                self.assertLessEqual(count, max(a, b))

    def test_eq_entry_cheetah_runs_right_to_left_with_departing_text(self):
        d = self.display()
        d.action("eq")
        a = self.tick(d, 0.8)
        b = self.tick(d, 1.5)
        c = self.tick(d, 2.1)
        self.assertEqual(a.info.kind, "eq_entry")
        centres = [np.nonzero(v.upper)[1].mean() for v in (a, b, c)]
        self.assertGreater(centres[0], centres[1])
        self.assertGreater(centres[1], centres[2])
        self.assertEqual(a.info.offset, 0)
        self.assertGreater(c.info.offset, b.info.offset)
        self.assertEqual(self.tick(d, 2.6).info.kind, "eq")

    def test_hd_art_uses_distinct_colour_sites_and_readable_opening(self):
        d = self.display()
        s = d.patterns.sequences
        yy, xx = np.indices((32, 64))
        white = (xx + yy) % 2 == 0
        for i in range(1, 11):
            self.assertFalse((s[f"red_{i}"].frames[:, white] & 1).any())
            self.assertFalse((s[f"white_{i}"].frames[:, ~white] & 2).any())
            self.assertEqual(s[f"red_{i}"].fps, 30)
        logo = s["opening_upper"].frames[24]
        yy, xx = np.nonzero(logo)
        self.assertGreater(np.ptp(xx), 100)
        # Open counters/letter gaps must remain, unlike the old white blob.
        region = logo[yy.min() : yy.max() + 1, xx.min() : xx.max() + 1]
        self.assertLess(region.mean(), 0.45)

    def test_pcm_tones_impulse_and_broadband_drive_all_presets_without_output(self):
        from car_dsp_lab.audio.reference_audio import tone
        from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum

        analyzer = ReferenceSpectrum(self.config)
        rng = np.random.default_rng(9000)
        impulse = np.zeros((self.config.fft_size, 2))
        # A 1ms rectangular click has visible energy above the -60dB floor.
        # An isolated one-sample impulse is below that display's FFT floor;
        # check it separately for finite silence, not a fabricated response.
        impulse[len(impulse) // 2 : len(impulse) // 2 + 48] = 0.9
        one_sample = np.zeros_like(impulse)
        one_sample[len(impulse) // 2] = 0.9
        one_target = analyzer.targets(one_sample)
        self.assertTrue(np.isfinite(one_target).all())
        self.assertEqual(one_target.max(), 0)
        signals = [
            tone(name).window(48000, self.config.fft_size)
            for name in ("tone_100", "tone_1000", "tone_8000")
        ]
        signals.extend((impulse, rng.normal(0, 0.2, (self.config.fft_size, 2))))
        for pcm in signals:
            target = analyzer.targets(pcm)
            self.assertGreater(target.max(), 0.01)
            for mode in range(13):
                d = self.display()
                d.state.custom = False
                d.state.analyzer = mode
                heights = np.round(target * self.config.steps).astype(int)
                frame = d.tick(0.6, heights, 4, target)
                self.assertGreater(frame.red.sum() + frame.white.sum(), 0, (mode, pcm.shape))
                self.assertTrue(np.isfinite(frame.red).all())
                self.assertTrue(np.isfinite(frame.white).all())

    def test_eq_parent_notification_is_atomic_and_display_edits_do_not_write_back(self):
        d = self.display()
        first = {
            "dsp_enabled": False,
            "eq": {"enabled": False, "name": "Flat", "gains": [0.0] * 9},
            "playback": {"known": False, "playing": False, "position_s": 0},
        }
        d.receive_parent(first)
        self.assertFalse(d.state.eq_active)
        next_state = json.loads(json.dumps(first))
        next_state["eq"]["name"] = "User"
        next_state["eq"]["gains"][3] = 4.5
        d.receive_parent(next_state)
        self.assertTrue(d.state.eq_active)
        self.assertEqual(d.state.eq_band, 3)
        self.assertEqual(d.state.eq_gains[3], 4.5)
        self.assertEqual(self.tick(d, 1).info.kind, "eq_entry")
        self.assertEqual(self.tick(d, 2.6).info.value, "+4.5")
        d.action("eq_more")
        self.assertFalse(d.state.parent_linked)
        self.assertEqual(next_state["eq"]["gains"][3], 4.5)
        self.assertEqual(d.state.eq_gains[3], 5.5)
        self.assertFalse(self.tick(d, 13).info.kind == "eq")

    def test_analyzer_changes_do_not_show_an_unrelated_eq_curve(self):
        d = self.display()
        d.action("mode_next")
        frame = self.tick(d, 0)
        self.assertEqual(frame.info.text, "Atlas")
        self.assertEqual(frame.info.kind, "text")
        d.action("eq")
        d.action("eq")
        self.assertEqual(self.tick(d, 0).info.text, "EQ調整モード")

    def test_eq_marks_keep_measured_zero_line_and_selected_mark_blinks(self):
        d = self.display()
        red, white = d.patterns.eq_curve((0,) * 9)
        self.assertEqual(np.flatnonzero((red + white).any(1)).tolist(), [14, 15])
        self.assertFalse((red * white).any())
        self.assertEqual((red + white)[:, 5:11].sum(), 12)
        lit = d.patterns.eq_curve((0,) * 9, 1, pulse=True)
        dark = d.patterns.eq_curve((0,) * 9, 1, pulse=False)
        self.assertEqual((lit[0] + lit[1])[:, 5:11].sum(), 12)
        self.assertEqual((dark[0] + dark[1])[:, 5:11].sum(), 0)
        np.testing.assert_array_equal((lit[0] + lit[1])[:, 13:], (dark[0] + dark[1])[:, 13:])
        names = []
        for _ in range(6):
            d.action("eq_preset")
            names.append(d.state.eq_name)
        self.assertEqual(names, ["Rock", "Pops", "Dance", "Vocal", "Flat", "Rock"])

    def test_memory_save_recall_and_opening_preference_survive_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "display.json"
            d = Display9000(self.config, settings_path=path)
            d.action("eq_more")
            self.assertEqual(d.state.eq_gains[0], 1)
            d.action("memory_2")
            d.action("memory_save")
            d.action("eq_more")
            d.action("memory_2")
            self.assertEqual(d.state.eq_gains[0], 1)
            d.action("opening_setting")
            reopened = Display9000(self.config, settings_path=path)
            self.assertEqual(reopened.effect, "")
            reopened.action("memory_2")
            self.assertEqual(reopened.state.eq_gains[0], 1)

    def test_visible_controls_fit_all_tabs_after_resize(self):
        from car_dsp_lab.controllers.reference_controller import ReferenceController

        c = ReferenceController(
            self.config, no_audio=True, character_scene=self.scene, output=Mock(no_audio=True)
        )
        c.tick()
        renderer = ReferenceRenderer(self.config, self.photo, character_scene=self.scene)
        view = ReferenceView(renderer)
        for width, height in ((640, 480), (960, 720), (1280, 880)):
            for panel in ("display", "eq", "audio"):
                view.panel = panel
                view.draw(pygame.Surface((width, height)), c)
                for rect, action in view.buttons:
                    self.assertGreaterEqual(rect.left, 0, action)
                    self.assertLessEqual(rect.right, width, action)
                    self.assertLessEqual(rect.bottom, height - 25, action)
        c.close()

    def test_extinguished_visual_has_no_red_from_the_photographic_backdrop(self):
        from car_dsp_lab.models.dpx9000 import Visual9000

        renderer = ReferenceRenderer(self.config, self.photo, character_scene=self.scene)
        empty = np.zeros((32, 64), np.float32)
        canvas = renderer.canvas([0] * 11, visual=Visual9000(Info9000(), empty, empty))
        rgb = pygame.surfarray.array3d(canvas.subsurface(self.config.center_roi))
        r, g, b = [rgb[..., i].astype(float) for i in range(3)]
        self.assertFalse(((r > 115) & (r - g > 50) & (r - b > 50)).any())


class Parent9000Tests(unittest.TestCase):
    def packet(self):
        return {
            "event": "display_9000",
            "version": 1,
            "dsp_enabled": False,
            "eq": {"name": "User", "gains": [0, 1.5, -9, 0, 0, 0, 0, 0, 0], "enabled": True},
            "playback": {"known": True, "playing": True, "position_s": 60},
        }

    def test_duplicate_invalid_and_eof_messages(self):
        p = Parent9000()
        packet = self.packet()
        line = json.dumps(packet)
        self.assertTrue(p.receive(line))
        self.assertEqual(p.latest()[0], 1)
        self.assertTrue(p.receive(line))
        self.assertEqual(p.latest()[0], 1)
        for bad in ("null", "[]", "{}", "{", "false"):
            self.assertFalse(p.receive(bad))
        for key, value in (("version", True), ("version", 2), ("dsp_enabled", 1), ("eq", None)):
            self.assertFalse(p.receive(json.dumps({**packet, key: value})))
        for value in ([0] * 8, [float("nan")] * 9, [True] * 9, [13] * 9):
            bad = self.packet()
            bad["eq"]["gains"] = value
            self.assertFalse(p.receive(json.dumps(bad)))
        self.assertEqual(p.latest()[0], 1)
        worker = p.start(io.StringIO(line + "\n"))
        worker.join(1)
        self.assertTrue(p.closed.is_set())

    def test_sender_is_one_way_and_suppresses_duplicates(self):
        from car_dsp_lab.windows import reference_launcher as launcher

        child = Mock()
        child.poll.return_value = None
        settings = SimpleNamespace(eq_mode="Flat", eq_gains=(0.0,) * 9)
        with patch.object(launcher, "_child", child), patch.object(launcher, "_last_9000", None):
            launcher.sync_reference_9000(settings, False, False)
            launcher.sync_reference_9000(settings, False, False)
            self.assertEqual(child.stdin.write.call_count, 1)
            packet = json.loads(child.stdin.write.call_args.args[0])
            self.assertTrue(Parent9000().receive(json.dumps(packet)))
            child.stdin.write.side_effect = BrokenPipeError
            launcher.sync_reference_9000(settings, True, False)


class Font9000Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.font.init()
        cls.font = Text9000()

    def test_numbers_are_the_canonical_master_and_japanese_is_present(self):
        f = self.font
        for char, details in f.numerals.items():
            reference = pygame.surfarray.array3d(f.atlas.subsurface(details["atlas"]))
            drawn = pygame.surfarray.array3d(f.glyph(char))
            top = f.numeric_top
            np.testing.assert_array_equal(
                drawn[: reference.shape[0], top : top + reference.shape[1]], reference
            )
        for char in "調整モード":
            self.assertIn(char, f.bank)
            self.assertTrue(pygame.surfarray.array3d(f.glyph(char)).any())
            self.assertEqual(len(f.bank[char][0]), 16)
            self.assertEqual(f.glyph(char).get_width(), round(16 * 1560 / 256))
        for char in "調整":
            mask = np.array([[v == "1" for v in row] for row in f.bank[char]])
            self.assertGreater(np.ptp(np.flatnonzero(mask.any(1))), 11)

    def test_clock_replaces_only_the_last_changed_slot(self):
        f = self.font
        a = pygame.surfarray.array3d(f.render(Info9000("clock", source="CD", value="11:58")))
        b = pygame.surfarray.array3d(f.render(Info9000("clock", source="CD", value="11:59")))
        boundary = round(240 * 1560 / 256)
        np.testing.assert_array_equal(a[:boundary], b[:boundary])
        self.assertTrue((a[boundary:] != b[boundary:]).any())
        for page in ("A-TIME", "P-TIME"):
            self.assertEqual(
                f.render(
                    Info9000("playback", source="MD4", track=44, badge=page, value="999:59")
                ).get_size(),
                (1560, 131),
            )
            base = pygame.surfarray.array3d(
                f.render(Info9000("playback", source="MD4", track=44, badge=page, value="0:00"))
            )
            for value in ("99:59", "444:44", "999:59", "14400:00"):
                frame = pygame.surfarray.array3d(
                    f.render(
                        Info9000(
                            "playback", source="MD4", track=44, badge=page, value=value, offset=30
                        )
                    )
                )
                np.testing.assert_array_equal(
                    base[: round(174 * 1560 / 256)], frame[: round(174 * 1560 / 256)]
                )


if __name__ == "__main__":
    unittest.main()
