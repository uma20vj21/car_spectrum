"""Regressions for sensitivity, complete instrument geometry and entry ordering."""

import base64
import os
import time
import unittest
from dataclasses import asdict
from itertools import pairwise
from types import SimpleNamespace

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np

from car_dsp_lab.audio.display_pcm import DisplayPcm
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.controllers.embedded_engine import MemoryInput
from car_dsp_lab.controllers.lab_controller import LabController
from car_dsp_lab.models.display_settings import DisplaySettings
from car_dsp_lab.models.dpx9000 import State9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_drum_motion import DrumPose
from car_dsp_lab.processing.dpx9000_geometry import WHITE, XX, YY
from car_dsp_lab.processing.dpx9000_modes import Patterns9000
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum
from car_dsp_lab.processing.spectrum import Spectrum


class SensitivityTests(unittest.TestCase):
    """Check shared settings and real PCM, including the original capture size bug."""

    def test_follow_speed_persists_across_models_independently_of_gain(self):
        """Old sessions open at four; the selected speed survives saving and switching decks."""
        self.assertEqual(DisplaySettings.load({"model": "dpx910"}).spectrum_response, 4)
        selected = DisplaySettings().update({"spectrum_response": 5, "spectrum_gain_db": -3})
        for model in ("dpx770", "dpx9000", "dpx910"):
            restored = DisplaySettings.load(asdict(selected.update({"model": model})))
            self.assertEqual((restored.spectrum_response, restored.spectrum_gain_db), (5, -3))
        for invalid in (0, 6, False, 2.0, "4"):
            with self.assertRaises(ValueError):
                selected.update({"spectrum_response": invalid})

    def test_short_audio_and_steady_gain_on_all_five_steps(self):
        """Faster response follows the same hit sooner and also reaches silence sooner."""
        from car_dsp_lab.models.dpx910 import Profile910

        for config in (load_reference()[0], Profile910()):
            rising, falling = [], []
            for speed in range(1, 6):
                spectrum = ReferenceSpectrum(config, response=speed)
                target = np.full(config.band_count, 0.8)
                spectrum.follow(target, 1 / 60)
                rising.append(spectrum.values[0])
                for _ in range(120):
                    spectrum.follow(target, 1 / 60)
                self.assertAlmostEqual(spectrum.values[0], 0.8, places=6)
                spectrum.follow(target * 0, 1 / 60)
                falling.append(spectrum.values[0])
            self.assertTrue(np.all(np.diff(rising) > 0))
            self.assertTrue(np.all(np.diff(falling) < 0))

    def test_saved_values_defaults_and_invalid_requests(self):
        self.assertEqual(DisplaySettings.load({"model": "dpx9000"}).spectrum_gain_db, 12)
        for gain in (-12, 0, 12, 30):
            value = DisplaySettings().update({"spectrum_gain_db": gain})
            self.assertEqual(DisplaySettings.load(asdict(value)), value)
            self.assertEqual(value.update({"model": "dpx910"}).spectrum_gain_db, gain)
        for value in (-13, 31, True, 12.5, float("nan"), float("inf"), "12"):
            with self.assertRaises((ValueError, TypeError)):
                DisplaySettings().update({"spectrum_gain_db": value})

    def test_gain_reaches_both_analysis_paths_without_changing_pcm_or_peak(self):
        config, _ = load_reference()
        pcm = np.column_stack([0.01 * np.sin(2 * np.pi * 1000 * np.arange(4096) / 48000)] * 2)
        pcm = pcm.astype("<f4")
        saved = pcm.copy()
        input_ = MemoryInput()
        input_.accept(base64.b64encode(pcm.tobytes()).decode(), 48000)
        result = []
        for gain in (0, 12, 30):
            input_.gain_db = gain
            reference = ReferenceSpectrum(config).targets(input_.window(4096))
            levels, peak = Spectrum(bands=9, size=4096, paired=True).levels(pcm, 48000, gain_db=gain)
            result.append((reference.max(), max(levels)))
            self.assertAlmostEqual(peak, float(abs(pcm).max()))
            np.testing.assert_array_equal(pcm, saved)
            np.testing.assert_array_equal(input_.pcm, saved)
        for column in (0, 1):
            self.assertAlmostEqual(result[1][column] - result[0][column], 12 / 60, places=5)
            self.assertGreater(result[2][column], result[1][column])
        input_.accept(base64.b64encode(np.zeros_like(pcm).tobytes()).decode(), 48000)
        self.assertFalse(ReferenceSpectrum(config).targets(input_.window(4096)).any())
        self.assertEqual(max(Spectrum().levels(np.zeros_like(pcm), 48000, gain_db=30)[0]), 0)

    def test_short_capture_blocks_use_the_complete_window_on_770(self):
        pcm = np.column_stack([0.1 * np.sin(2 * np.pi * 1000 * np.arange(4096) / 48000)] * 2)
        history = DisplayPcm()
        for block in np.split(pcm, 32):
            history.push(block, 48000)
        controller = SimpleNamespace(
            live=None, monitor=SimpleNamespace(last_block=pcm[-128:],
                endpoint=SimpleNamespace(rate=48000), last_capture_time=time.monotonic()),
            display_pcm=history, spectrum=Spectrum(bands=9, size=4096, paired=True),
            display=DisplaySettings(spectrum_gain_db=0),
        )
        observed = LabController.spectrum_frame(controller)
        expected, _ = controller.spectrum.levels(pcm, 48000)
        np.testing.assert_allclose(observed["levels"], expected, atol=1e-7)
        short, _ = controller.spectrum.levels(pcm[-128:], 48000)
        self.assertGreater(max(observed["levels"]) - max(short), 0.25)


class DimensionRoomBarTests(unittest.TestCase):
    """Exercise the white meter using actual PCM and its named, independent and scan routes."""

    @classmethod
    def setUpClass(cls):
        cls.config, _ = load_reference()
        cls.phase = 2 * np.pi * np.arange(cls.config.fft_size) / cls.config.sample_rate

    def test_bass_stays_visible_as_the_peak_crosses_into_the_next_band(self):
        meter = ReferenceSpectrum(self.config)
        left = meter.targets(.25 * np.sin(96 * self.phase))
        for _ in range(60):
            meter.follow(left, 1 / 60)
        right = meter.targets(.25 * np.sin(104 * self.phase))
        self.assertEqual(right[0], 0)  # The isolated peak now belongs to the second band.
        for _ in range(60):
            meter.follow(right, 1 / 60)
            self.assertGreaterEqual(meter.white_bar_heights[0], 12)
        self.assertGreater(meter.white_bar_heights[1], meter.white_bar_heights[0])

    def test_a_cut_traverses_intermediate_rows_and_a_new_attack_interrupts_the_fall(self):
        for speed in (4, 5):
            for hz in (30, 60, 120):
                meter = ReferenceSpectrum(self.config, response=speed)
                tone = .5 * np.sin(1000 * self.phase)
                loud = meter.targets(tone)
                for _ in range(hz):
                    meter.follow(loud, 1 / hz)
                full = meter.white_bar_heights.max()
                silent = meter.targets(tone * 0)
                heights = [full]
                for _ in range(hz // 3):
                    meter.follow(silent, 1 / hz)
                    heights.append(meter.white_bar_heights.max())
                frames = heights[::hz // 30]
                self.assertGreater(full, 20)
                self.assertEqual(heights[-1], 0)
                self.assertGreaterEqual(len(set(frames)), 6)
                self.assertTrue(np.all((np.diff(frames) <= 0) & (np.diff(frames) >= -4)))
                meter.follow(meter.targets(tone), 1 / 30)
                meter.follow(meter.targets(tone * 0), 1 / 30)
                remaining = meter.white_bar_heights.max()
                meter.follow(meter.targets(tone), 1 / 30)
                self.assertGreater(meter.white_bar_heights.max(), remaining)

    def test_named_white_and_scan_keep_bass_energy_with_no_in_band_local_peak(self):
        meter = ReferenceSpectrum(self.config)
        target = meter.targets(.5 * np.sin(58 * self.phase))
        self.assertFalse(target.any())
        display = Display9000(self.config)
        display.action("skip")
        for tick in range(1, 61):
            meter.follow(target, 1 / 60)
            display.tick(tick / 60, meter.heights, 0, target)
        routed = []
        for custom, white, time_s in ((False, 9, 37.0), (True, 9, 37.01), (True, 10, 37.02)):
            display.state.custom = custom
            display.state.analyzer = 9
            display.state.white = white
            picture = display.tick(time_s, meter.heights, 0, target, white_bar_heights=meter.white_bar_heights,
                                   white_bar_quiet_s=meter.room_bars.quiet_s)
            routed.append(picture.white.copy())
        self.assertGreater(routed[0][:, 5:9].sum(), 20)
        for picture in routed[1:]:
            np.testing.assert_array_equal(picture, routed[0])


class MusicalMotionTests(unittest.TestCase):
    """Check input causality, silence and spatial invariants through public routing."""

    @classmethod
    def setUpClass(cls):
        cls.config, _ = load_reference()

    def render(self, patterns, mode, bands, elapsed):
        target = np.full(11, float(np.max(bands)))
        patterns.advance(target * 26, target, 1 / 60, atlas_targets=bands)
        return patterns.render(State9000(analyzer=mode, custom=False), elapsed,
                               target * 26, 0, target)

    def test_instruments_hold_on_steady_input_and_differ_with_audio(self):
        for mode in (10, 11):
            a, b = Patterns9000(self.config), Patterns9000(self.config)
            rest = self.render(a, mode, np.zeros(4), 0)
            poses = set()
            different_inputs = False
            for tick in range(240):
                low = self.render(a, mode, np.array([0.9, 0.3, 0, 0]), tick / 60)
                high = self.render(b, mode, np.array([0, 0, 0.5, 0.9]), tick / 60)
                if tick < 12:
                    different_inputs |= not np.array_equal(low, high)
                if tick > 180:
                    poses.add(np.stack(low).tobytes())
            self.assertTrue(different_inputs, mode)
            self.assertEqual(len(poses), 1, mode)
            if mode == 10:
                np.testing.assert_array_equal(low, rest)
                np.testing.assert_array_equal(high, rest)
            else:
                self.assertFalse(np.array_equal(low, high))
            for tick in range(180):
                quiet = self.render(a, mode, np.zeros(4), 4 + tick / 60)
            np.testing.assert_array_equal(quiet, rest)
            self.assertTrue(rest[1].any())
            self.assertEqual(bool(rest[0].any()), mode == 10)

    def test_dynamics_uses_whole_white_poses_and_returns_to_white_only(self):
        patterns = Patterns9000(self.config)
        state = State9000(analyzer=11, custom=False)
        heights = np.zeros(11)

        def playback(bands, ticks):
            """Feed the four display bands and five unclipped motion bands."""
            target = np.full(11, min(1, max(bands)))
            for _ in range(ticks):
                patterns.advance(
                    heights, target, 1 / 60, atlas_targets=np.clip(bands[1:], 0, 1),
                    atlas_motion_targets=bands,
                )
            return patterns.render(state, patterns.white_phase, heights, 0, target)

        idle = playback((0, 0, 0, 0, 0), 120)
        weak = playback((0, 0.65, 0, 0, 0), 60)
        middle = playback((0, 1.08, 0.60, 0.60, 0.28), 60)
        accent = playback((0, 1.08, 1.14, 0.60, 0.28), 2)
        self.assertLess(accent[0].sum(), middle[0].sum())
        np.testing.assert_array_equal(playback((0, 1.08, 0.60, 0.60, 0.28), 60), middle)
        loud = playback((0, 1.57, 0.80, 1.27, 0.76), 60)
        self.assertFalse(idle[0].any())
        self.assertEqual([np.where(w)[0].max() for _, w in (idle, middle, loud)], [27, 28, 29])
        np.testing.assert_array_equal(weak[1], idle[1])
        counts = [red.sum() for red, _ in (idle, weak, middle, loud)]
        self.assertTrue(all(a < b for a, b in pairwise(counts)))
        for red, white in (idle, weak, middle, loud):
            self.assertFalse(red[WHITE].any())
            self.assertFalse(white[~WHITE].any())
        self.assertEqual(loud[0][15, 30], 0)
        self.assertGreater(loud[0][15, 22], 0)
        np.testing.assert_array_equal(playback((0, 0, 0, 0, 0), 36), idle)
        self.assertTrue(playback((0, 0, 0.75, 0, 0), 12)[0].any())

        playback((0, 1.48, 0.98, 0.92, 0.70), 96)
        dip = (0, 1.24, 0.85, 0.82, 0.55)
        hit = (0, 1.76, 1.01, 1.05, 0.92)
        for _ in range(2):
            quieter = playback(dip, 6)
            stronger = playback(hit, 6)
            self.assertLess(np.where(quieter[1])[0].max(), np.where(stronger[1])[0].max())
            self.assertGreater(stronger[0].sum() - quieter[0].sum(), 200)

    def test_white_drum_rim_remains_circular_in_every_pose(self):
        music = Patterns9000(self.config).music
        x, y = 33, 23
        holes = set()
        for red, white in music.drum_poses.values():
            # A quarter turn detects flattened holes as well as asymmetry.
            hole = white[y - 4:y + 5, x - 4:x + 5]
            np.testing.assert_array_equal(hole, np.rot90(hole))
            self.assertEqual(red[y, x] + white[y, x], 0)
            holes.add(hole.tobytes())
        self.assertEqual(len(holes), 2)

    def test_drumming_restores_the_center_red_note_during_the_right_strike(self):
        patterns = Patterns9000(self.config)
        inside = (XX - 33) ** 2 + (YY - 23) ** 2 <= 3.5**2
        # These cores stay red in the repeated exposures of the right strike.
        note = [
            [21, 32], [22, 31], [23, 30], [23, 32], [23, 36],
            [24, 31], [24, 35], [25, 34], [26, 33],
        ]
        seen = set()
        for tick in range(25):
            bands = [0, 0, 0, 1] if tick == 1 else [0, 0, 0, 0]
            red, white = self.render(patterns, 10, bands, tick / 60)
            pose = patterns.music.drum_motion.pose()
            seen.add(pose)
            actual = np.argwhere((red > 0) & inside).tolist()
            self.assertEqual(actual, note if pose == DrumPose.RIGHT_STRIKE else [])
            self.assertFalse(white[inside].any())
        self.assertEqual(seen, {DrumPose.REST, DrumPose.RIGHT_STRIKE, DrumPose.RIGHT_CYMBAL})

    def test_drumming_draws_distinct_note_and_kit_poses(self):
        quiet = np.zeros(4)
        rest = self.render(Patterns9000(self.config), 10, quiet, 0)
        self.assertTrue(rest[0].any() and rest[1].any())
        self.assertTrue(rest[1][10:23:2, 54].all())
        audible = (
            ([1, 0, 0, 0], DrumPose.KICK, ((0, 6), (18, 62))),
            ([0, 1, 0, 0], DrumPose.LEFT_CYMBAL, ()),
            ([0, 0, 1, 0], DrumPose.TOMS, ((9, 3), (19, 49))),
            ([0, 0, 0, 1], DrumPose.RIGHT_STRIKE, ((12, 58), (16, 58))),
        )
        for bands, pose, note_points in audible:
            with self.subTest(bands=bands):
                patterns = Patterns9000(self.config)
                red, white = self.render(patterns, 10, bands, 1 / 60)
                self.assertEqual(patterns.music.drum_motion.pose(), pose)
                self.assertFalse(red[WHITE].any())
                self.assertFalse(white[~WHITE].any())
                self.assertTrue(white[10:23:2, 54].all())
                for y, x in note_points:
                    self.assertTrue(white[y, x])
                    self.assertFalse(rest[1][y, x])
                self.assertFalse(np.array_equal(white, rest[1]))

    def test_both_cymbals_replace_old_dots_and_return_to_rest(self):
        rest = self.render(Patterns9000(self.config), 10, np.zeros(4), 0)
        for bands, pose, region, step in (
            ([0, 1, 0, 0], DrumPose.LEFT_CYMBAL, np.s_[9:26, :20], 0),
            ([0, 0, 0, 1], DrumPose.RIGHT_CYMBAL, np.s_[4:9, 48:], 7),
        ):
            with self.subTest(pose=pose):
                patterns = Patterns9000(self.config)
                current = self.render(patterns, 10, bands, 0)
                for tick in range(1, step + 1):
                    current = self.render(patterns, 10, np.zeros(4), tick / 60)
                self.assertEqual(patterns.music.drum_motion.pose(), pose)
                before, after = rest[1][region] > 0, current[1][region] > 0
                self.assertTrue((before & ~after).any())
                self.assertTrue((after & ~before).any())
                if pose == DrumPose.RIGHT_CYMBAL:
                    np.testing.assert_array_equal(current[1][:, :10], rest[1][:, :10])
                for tick in range(step + 1, 30):
                    current = self.render(patterns, 10, np.zeros(4), tick / 60)
                np.testing.assert_array_equal(current, rest)

    def test_drumming_reacts_to_another_hit_above_the_meter_limit(self):
        music = Patterns9000(self.config).music
        for _ in range(45):
            music.advance([1, 0, 0, 0], 1 / 60, drum_bands=[1.14, 0, 0, 0])
        self.assertEqual(music.drum_motion.pose(), DrumPose.REST)
        music.advance([1, 0, 0, 0], 1 / 60, drum_bands=[1.39, 0, 0, 0])
        self.assertEqual(music.drum_motion.pose(), DrumPose.KICK)

    def test_drumming_does_not_queue_a_left_cymbal_on_a_bass_only_hit(self):
        music = Patterns9000(self.config).music
        music.advance([1, 0, 0, 0], 1 / 60)
        seen = {music.drum_motion.pose()}
        for _ in range(24):
            music.advance([0, 0, 0, 0], 1 / 60)
            seen.add(music.drum_motion.pose())
        self.assertEqual(seen, {DrumPose.KICK, DrumPose.REST})

    def test_room_seams_stay_empty_between_source_poses(self):
        p = Patterns9000(self.config)
        p.active = True
        for phase in np.linspace(0, 3.7, 223):
            p.red_phase = phase
            mask = p.colour("red", 9, phase, np.full(11, 20), 0, 1)
            self.assertFalse(mask[:19, 10:13].any())
            self.assertFalse(mask[:19, 52:55].any())
            self.assertFalse(mask[18, 10:55].any())

    def test_dimension_room_changes_height_around_a_continuously_lit_floor(self):
        display = Display9000(self.config)
        display.action("skip")
        display.state.custom, display.state.analyzer = False, 9

        def sample(second, level=0, height=0):
            return display.tick(second, [height] * 11, 0, np.full(11, level))

        idle = sample(0)
        floor = idle.red > 0
        np.testing.assert_array_equal(idle.red.sum(axis=1)[19:31], np.arange(21, 33))
        self.assertFalse(idle.red[:19].any() or idle.red[31:].any() or idle.white.any())
        self.assertFalse((floor & display.patterns.stagger).any())

        rising = sample(0.05, 0.9, 6)
        higher = sample(0.10, 0.9, 9)
        normal = sample(0.33, 0.9, 16)
        self.assertLess(idle.red.sum(), rising.red.sum())
        self.assertLess(rising.red.sum(), higher.red.sum())
        self.assertLess(higher.red.sum(), normal.red.sum())
        self.assertGreater(rising.white.sum(), 0)

        held = sample(0.4, height=8)
        np.testing.assert_array_equal(held.red, normal.red)
        self.assertLess(held.white.sum(), normal.white.sum())
        falling = sample(0.58, height=4)
        self.assertLess(falling.red.sum(), held.red.sum())
        resumed = sample(0.61, 0.9, 8)
        self.assertLess(falling.red.sum(), resumed.red.sum())
        self.assertLess(resumed.red.sum(), normal.red.sum())
        for frame in (rising, higher, normal, held, falling, resumed):
            self.assertTrue(np.all(frame.red[floor] == 1))
            self.assertFalse(frame.red[display.patterns.room_dark].any())
            self.assertTrue(np.isin(frame.red, (0, 1)).all())
            self.assertTrue(np.isin(frame.white, (0, 1)).all())

        for second in (1.45, 3):
            settled = sample(second)
            np.testing.assert_array_equal(settled.red, idle.red)
            self.assertFalse(settled.white.any())
        display.action("source_ALL_OFF")
        off = sample(3.1)
        self.assertFalse(off.red.any() or off.white.any())

    def test_dimension_room_red_moves_when_the_white_bars_reach_their_limit(self):
        display = Display9000(self.config)
        display.action("skip")
        display.state.custom, display.state.analyzer = False, 9
        spectrum = ReferenceSpectrum(self.config)
        samples = np.sin(2 * np.pi * 105 * np.arange(self.config.fft_size) / self.config.sample_rate)
        elapsed = 0.0

        def play(amplitude):
            """Pass a steady tone after display gain, allowing the frame to settle."""
            nonlocal elapsed
            target = spectrum.targets(amplitude * samples)
            for _ in range(45):
                elapsed += 1 / 60
                heights = spectrum.follow(target, 1 / 60)
                frame = display.tick(
                    elapsed, heights, 0, target, atlas_targets=spectrum.atlas_target,
                    atlas_motion_targets=spectrum.atlas_motion_target,
                )
            self.assertEqual(heights.max(), self.config.steps)
            return frame

        lower = play(1.5)
        higher = play(4.0)
        back = play(1.5)
        np.testing.assert_array_equal(lower.white, higher.white)
        self.assertGreater(higher.red.sum(), lower.red.sum())
        np.testing.assert_array_equal(back.red, lower.red)

    def test_shared_pcm_leaves_room_for_red_accents_and_moves_the_white_cone(self):
        """Cover regular playback levels through the same FFT used by the three effects."""
        spectrum = ReferenceSpectrum(self.config)
        patterns = Patterns9000(self.config)
        times = np.arange(self.config.fft_size) / self.config.sample_rate
        frequencies = (74, 122, 340, 1150, 3500)
        amplitudes = np.array((0.061, 0.040, 0.037, 0.020, 0.017))
        sample = amplitudes @ np.sin(2 * np.pi * np.outer(frequencies, times))

        def play(scale, ticks):
            """Return the visible sizes after holding a PCM level for the time specified."""
            target = spectrum.targets(scale * sample)
            for _ in range(ticks):
                heights = spectrum.follow(target, 1 / 60)
                patterns.advance(heights, target, 1 / 60, atlas_targets=spectrum.atlas_target,
                                 atlas_motion_targets=spectrum.atlas_motion_target)
            red, white = patterns.music.dynamics()
            left_band = patterns.spiders.red_at(0)[12:20, :32]
            red_width = np.count_nonzero(left_band.any(axis=0))
            return (red_width, round(patterns.room_height),
                    np.where(white)[0].max(), red.sum())

        ordinary = play(1.0, 120)
        quiet = play(0.64, 9)
        hit = play(1.42, 9)
        self.assertEqual((quiet[2], ordinary[2], hit[2]), (27, 28, 29))
        self.assertGreaterEqual(hit[1] - quiet[1], 3)
        self.assertLess(ordinary[0], 10)

        accent = play(3.2, 9)
        sustained = play(3.2, 90)
        self.assertGreater(accent[0], ordinary[0])
        self.assertGreater(accent[3] - sustained[3], 100)
        self.assertGreater(sustained[3], ordinary[3])
        # The meter may receive samples above full scale after display gain.
        high_gain = play(31.6, 150)
        self.assertLess(high_gain[3], accent[3])
        self.assertEqual(play(0.0, 80), (5, 0, 27, 0))

    def test_atlas_wipe_traversal_once_then_audio_and_interrupt(self):
        d = Display9000(self.config)
        d.action("skip")
        d.state.custom, d.state.analyzer = False, 12
        d.action("mode_next")
        def picture(t):
            return d.tick(t, np.zeros(11), 0, np.zeros(11), atlas_targets=np.zeros(4))
        self.assertEqual(picture(0.2).effect, "colour_wipe")
        middle = picture(1.15)
        self.assertEqual(middle.effect, "atlas_entry")
        outline = np.roll(d.patterns.atlas.base, -34, axis=1)
        self.assertTrue(middle.white[outline > 0].all())
        self.assertGreater(middle.white.sum(), outline.sum())
        for second in (1.71, 2, 4, 7):
            frame = picture(second)
            self.assertEqual(frame.effect, "")
            np.testing.assert_array_equal(frame.white, d.patterns.atlas.base)
            self.assertEqual(tuple(np.flatnonzero(frame.red.any(axis=1))),
                             (1, 3, 7, 11, 17, 23, 27, 29, 31))
            self.assertEqual(frame.red.sum(), 288)
        d.state.analyzer = 12
        d.action("mode_next")
        picture(7.7)
        d.action("mode_next")
        self.assertEqual(picture(7.8).effect, "colour_wipe")
        self.assertEqual(picture(8.4).effect, "")

    def test_atlas_steady_depth_does_not_wobble_with_time(self):
        atlas = Patterns9000(self.config).atlas
        for _ in range(6):
            atlas.advance(np.full(4, 0.7), 1 / 60)
        self.assertFalse(np.array_equal(atlas.render(), atlas.base))
        for _ in range(174):
            atlas.advance(np.full(4, 0.7), 1 / 60)
        pose = atlas.render().copy()
        for _ in range(120):
            atlas.advance(np.full(4, 0.7), 1 / 60)
            np.testing.assert_array_equal(atlas.render(), pose)
        np.testing.assert_array_equal(pose, atlas.base)

    def test_beams_finish_then_restart_on_the_next_sound(self):
        patterns = Patterns9000(self.config)
        sound = np.full(4, 0.6)
        silence = np.zeros(4)
        first = self.render(patterns, 8, sound, 0)[1]
        tail = [
            self.render(patterns, 8, silence, tick / 60)[1] for tick in range(1, 241)
        ]
        self.assertTrue(any(mask.any() for mask in tail[:90]))
        self.assertFalse(any(mask.any() for mask in tail[135:]))
        resumed = self.render(patterns, 8, sound, 241 / 60)[1]
        np.testing.assert_array_equal(resumed, first)

    def test_beams_show_both_lower_corners_before_the_rings_contract(self):
        p = Patterns9000(self.config)
        sound = np.full(4, 0.6)
        candidates = [self.render(p, 8, sound, tick / 60)[1] for tick in range(45)]
        first = candidates[0]
        self.assertGreater(first[:15, :32].sum(), 25)
        self.assertFalse(first[:, 32:].any())
        early = max(candidates, key=lambda mask: mask[19:, :27].sum())

        # Both lower arcs are present, even after excluding the central rows.
        self.assertGreater(early[19:, :27].sum(), 12)
        self.assertGreater(early[19:, 38:].sum(), 12)
        self.assertGreater(early[:12, :27].sum(), 12)
        self.assertGreater(early[:12, 38:].sum(), 12)
        self.assertFalse(np.array_equal(early[:, 1:], early[:, :0:-1]))
        yy, xx = np.indices(early.shape)
        self.assertFalse(early[(xx + yy) % 2 == 1].any())

        # Once the input goes quiet, the active rings finish closer to centre.
        distance = np.hypot(xx - 32, yy - 15)
        extent = distance[early > 0].max()
        closing = [
            self.render(p, 8, np.zeros(4), (45 + tick) / 60)[1] for tick in range(150)
        ]
        late = next(mask for mask in reversed(closing) if mask.any())
        self.assertLess(distance[late > 0].max(), extent - 10)

    def test_beams_overlap_when_a_different_band_rises(self):
        early, late = (Patterns9000(self.config) for _ in range(2))
        bass = np.array((0.62, 0.0, 0.0, 0.0))
        bass_and_treble = np.array((0.62, 0.0, 0.0, 0.58))
        for tick in range(60):
            a = bass if tick < 16 else bass_and_treble
            b = bass if tick < 34 else bass_and_treble
            white_a = self.render(early, 8, a, tick / 60)[1]
            white_b = self.render(late, 8, b, tick / 60)[1]
            if tick == 25:
                self.assertGreater(white_a[19:, 38:].sum(), 12)
                self.assertFalse(white_b[19:, 38:].any())
                self.assertGreater(white_a[:13, :27].sum(), 12)
                np.testing.assert_array_equal(white_a[:, :30], white_b[:, :30])
        self.assertTrue(white_b[19:, 38:].any())

    def test_beams_overlapping_audio_leaves_gaps_between_curved_strokes(self):
        """Overlapping attacks must not join three quarters of a central row."""
        patterns = Patterns9000(self.config)
        periods = np.array([22, 25, 28, 31])
        delays = np.array([0, 4, 8, 12])
        for tick in range(180):
            bands = 0.73 * ((tick - delays) % periods < 5)
            white = self.render(patterns, 8, bands, tick / 60)[1]
            for y in (14, 15, 16):
                sites = white[y, y % 2::2] > 0
                spans = np.lib.stride_tricks.sliding_window_view(sites, 24)
                self.assertFalse(spans.all(axis=1).any(), (tick, y))

    def test_beams_last_small_ring_crosses_the_central_rows(self):
        """A single upper-right ring keeps its four measured tips as it closes."""
        patterns = Patterns9000(self.config)
        last_lit = np.zeros_like(WHITE)
        for tick in range(150):
            bands = [0, 0.28 if tick == 0 else 0, 0, 0]
            white = self.render(patterns, 8, bands, tick / 60)[1]
            if white.any():
                last_lit = white.copy()
        self.assertFalse(white.any())
        np.testing.assert_array_equal(
            np.argwhere(last_lit), [[14, 32], [15, 31], [15, 33], [16, 32]]
        )

    def test_beams_keep_optical_tips_when_top_and_bottom_meet(self):
        """Compare the shared contact rows to the 55 camera cores at 2.43 seconds."""
        patterns = Patterns9000(self.config)
        stages = (39, 36, 36, 36)
        mask = np.logical_or.reduce([t.frames[i] == 2 for t, i in zip(
            patterns.beams._tracks, stages, strict=True)])
        actual = np.array([mask[row, row % 2::2] for row in (14, 15, 16)])
        expected = np.array([[c == "1" for c in row] for row in (
            "00000000111111111111111110100000", "00000011111111110111111111000000",
            "00000010111111110111111110100000")])
        self.assertGreaterEqual(2 * (actual & expected).sum() / (actual.sum() + expected.sum()), .95)

    def test_beams_cooldown_rearms_after_a_short_rest(self):
        p = Patterns9000(self.config)
        sound = np.array((0.6, 0.0, 0.0, 0.0))
        silence = np.zeros(4)
        for tick in range(39):
            bands = sound if tick < 6 else silence
            self.render(p, 8, bands, tick / 60)
        previous = self.render(p, 8, silence, 39 / 60)[1]
        restarted = self.render(p, 8, sound, 40 / 60)[1]
        self.assertGreater(np.count_nonzero((restarted > 0) & (previous == 0)), 20)

    def test_beams_short_note_still_sends_both_lower_arcs(self):
        p = Patterns9000(self.config)
        self.render(p, 8, np.full(4, 0.6), 0)
        tails = [self.render(p, 8, np.zeros(4), tick / 60)[1] for tick in range(1, 60)]
        self.assertGreater(max(mask[19:, :27].sum() for mask in tails), 12)
        self.assertGreater(max(mask[19:, 38:].sum() for mask in tails), 12)

    def test_dragon_red_passage_moves_right_and_clears_after_silence(self):
        p = Patterns9000(self.config)
        for tick in range(12):
            self.render(p, 5, np.array([0.8, 0.4, 0, 0]), tick / 60)
        first = p.dragon.render(1)
        first_x = np.nonzero(first)[1].max()
        for tick in range(60):
            flowing = self.render(p, 5, np.zeros(4), .2 + tick / 60)
        self.assertFalse(flowing[1].any())
        self.assertTrue(flowing[0].any())
        self.assertAlmostEqual(np.nonzero(flowing[0])[1].max() - first_x, p.dragon.speed, delta=1)
        for tick in range(240):
            finished = self.render(p, 5, np.zeros(4), 1.2 + tick / 60)
        self.assertFalse(np.stack(finished).any())


if __name__ == "__main__":
    unittest.main()
