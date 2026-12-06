"""Regression tests for the named entrance and both Spider's Net colour layers."""

import unittest

import numpy as np

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_geometry import WHITE
from car_dsp_lab.processing.dpx9000_spiders_net import SpidersNet, _white_pass
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum

HEIGHTS = np.full(11, 12)
TARGETS = np.full(11, 0.5)


def left_band_width(mask):
    """Count the lit columns halfway down the left red band."""
    return np.count_nonzero(mask[12:20, :32].any(axis=0))


class SpidersNetTests(unittest.TestCase):
    """Exercise the display routes and audio-based positions of the red bands."""

    @classmethod
    def setUpClass(cls):
        cls.config, _ = load_reference()

    def test_entrance_follows_the_diagonal_and_runs_once(self):
        display = Display9000(self.config)
        display.action("skip")
        display.state.custom, display.state.analyzer = False, 5
        display.action("mode_next")
        wipe = display.patterns.sequences["colour_wipe"].duration
        special = display.patterns.spiders.entry_duration
        self.assertEqual(display.tick(wipe / 2, HEIGHTS, 0, TARGETS).effect, "colour_wipe")
        first = display.tick(wipe, HEIGHTS, 0, TARGETS)
        self.assertEqual(first.effect, "spiders_entry")
        self.assertTrue(first.red[:6].any())
        self.assertFalse(first.red[6:].any() or first.white.any())
        past = display.tick(wipe + 1.0, HEIGHTS, 0, TARGETS)
        self.assertEqual(past.effect, "spiders_entry")
        self.assertTrue(past.red.any() and past.white.any())
        steady = display.tick(wipe + special, HEIGHTS, 5, TARGETS)
        self.assertEqual(steady.effect, "")
        np.testing.assert_array_equal(steady.red, display.patterns.spiders.red_at(5))
        self.assertEqual(display.tick(8.0, HEIGHTS, 5, TARGETS).effect, "")

    def test_skip_and_new_mode_cancel_the_in_progress_entrance(self):
        display = Display9000(self.config)
        display.action("skip")
        display.state.custom, display.state.analyzer = False, 5
        display.action("mode_next")
        display.action("skip")
        live = display.tick(0.2, HEIGHTS, 4, TARGETS)
        self.assertEqual(live.effect, "")
        self.assertTrue(live.white.any())
        display.action("mode_previous")
        display.action("mode_next")
        self.assertEqual(display.tick(0.85, HEIGHTS, 0, TARGETS).effect, "spiders_entry")
        display.action("mode_next")
        self.assertEqual(display.tick(2, HEIGHTS, 0, TARGETS).effect, "")
        self.assertIsNone(display.patterns.spiders_started)

    def test_inner_edges_expand_from_the_same_four_outer_edges(self):
        effect = SpidersNet()
        self.assertEqual(len(effect.red_frames), 8)
        for depth, frame in enumerate(effect.red_frames, start=2):
            self.assertFalse(frame[WHITE].any())
            rows = np.flatnonzero(frame[:, 28:36].any(axis=1))
            cols = np.flatnonzero(frame[12:20, :].any(axis=0))
            self.assertEqual(rows.tolist(), [*range(depth), *range(31 - depth, 31)])
            side = depth + 3
            self.assertEqual(cols.tolist(), [*range(1, 1 + side), *range(64 - side, 64)])
        for narrow, wide in zip(effect.red_frames, effect.red_frames[1:]):
            self.assertTrue(np.all(narrow <= wide))
        self.assertEqual(effect.red_frames[3].sum(), 444)  # User's second screenshot.
        widest = effect.red_frames[-1]
        for row, side_end, top_start in ((2, 7, 11), (3, 8, 14), (7, 12, 22)):
            self.assertTrue(widest[row, side_end] and widest[row, top_start])
            self.assertFalse(widest[row, side_end + 2 : top_start].any())

    def test_bass_attack_can_reach_the_last_row_then_release_through_the_steps(self):
        effect = SpidersNet()
        bass = np.array([0.8, 1.0, 0.0, 0.0, 0.0])
        widths = []
        for _ in range(120):
            effect.advance(bass, 1 / 30, bass_detail=0.85)
            widths.append(left_band_width(effect.red_at(0)))
        self.assertEqual(max(widths), 12)
        self.assertLess(widths[-1], 12)
        for dt in (0.3, *(1 / 30 for _ in range(24))):
            effect.advance(np.zeros(5), dt, bass_detail=0.0)
            widths.append(left_band_width(effect.red_at(0)))
        self.assertLessEqual(np.abs(np.diff(widths)).max(), 2)
        self.assertEqual(widths[-1], 5)
        effect.advance(None, 1 / 30)
        self.assertEqual(left_band_width(effect.red_at(8)), 12)

    def test_recorded_path_accepts_weak_bass_pulses_and_releases_between_them(self):
        def level_run(amplitude, width=0.18):
            spectrum = ReferenceSpectrum(self.config)
            spider = SpidersNet()
            t = np.arange(64000) / 48000
            tone = amplitude * np.sin(2 * np.pi * 100 * t)
            tone *= ((t > 0.26) & (t < 0.26 + width)) | ((t > 0.55) & (t < 0.55 + width))
            samples = np.concatenate((np.zeros(self.config.fft_size), tone))
            sizes = []
            for index in range(76):
                start = index * 800
                spectrum.targets(samples[start : start + self.config.fft_size])
                spider.advance(spectrum.atlas_motion_target, 1 / 60)
                sizes.append(left_band_width(spider.red_at(0)))
            return sizes

        weak, strong = level_run(0.009), level_run(0.13)
        self.assertGreater(max(weak[16:32]), weak[0])
        self.assertGreater(max(weak[33:49]), weak[0])
        self.assertGreater(max(strong), max(weak))
        self.assertEqual(weak[-1], weak[0])
        self.assertEqual(strong[-1], strong[0])
        short = level_run(0.009, 0.045)
        self.assertGreater(max(short[16:27]), short[0])
        self.assertGreater(max(short[33:44]), short[0])
        self.assertEqual(short[32], short[0])

    def test_red_frame_keeps_following_changes_in_a_loud_passage(self):
        spider = SpidersNet()
        offsets = np.array([0, 0.16, 0.36, 0.43, 0.47])

        def position(level, ticks):
            """Vary the shared FFT levels above the normal visual ceiling."""
            for _ in range(ticks):
                spider.advance(np.maximum(0, level - offsets), 1 / 60)
            return left_band_width(spider.red_at(0))

        steady = position(1.5, 120)
        lower = position(1.36, 8)
        louder = position(1.58, 8)
        self.assertLess(lower, steady)
        self.assertLess(steady, louder)
        self.assertLess(position(1.39, 8), louder)
        self.assertEqual(position(0, 45), 5)

    def test_white_flows_outward_on_its_grid_and_shares_the_independent_mode(self):
        effect = SpidersNet()
        first = effect.white_at(39 / 30, selected=True)
        later = effect.white_at(49 / 30, selected=True)
        self.assertLess(np.nonzero(later)[1].mean(), np.nonzero(first)[1].mean())
        self.assertGreater(np.nonzero(effect.right[98])[1].mean(),
                           np.nonzero(effect.right[89])[1].mean())
        self.assertFalse(effect.white_at(0.5)[~WHITE].any())
        display = Display9000(self.config)
        display.action("skip")
        display.state.custom, display.state.analyzer = False, 6
        current = display.tick(0.4, HEIGHTS, 4, TARGETS)
        display.state.custom = True
        display.state.red = display.state.white = 6
        separate = display.tick(0.4, HEIGHTS, 4, TARGETS)
        np.testing.assert_array_equal(current.red, separate.red)
        np.testing.assert_array_equal(current.white, separate.white)
        display.state.red = 10  # RED scan selects RED-7 in its 24–28 second slot.
        np.testing.assert_array_equal(display.tick(24, HEIGHTS, 4, TARGETS).red, current.red)

    def test_adjacent_white_positions_overlap_briefly_on_the_existing_grid(self):
        effect = SpidersNet()
        left = _white_pass(15, 29, 2)
        run = [effect.white_at(tick / 30, selected=True) for tick in (52, 53, 54, 55)]
        np.testing.assert_array_equal(run[0], left[18])
        for mask in run[1:3]:
            np.testing.assert_array_equal(mask, np.maximum(left[18], left[19]))
            self.assertFalse(mask[~WHITE].any())
        np.testing.assert_array_equal(run[3], left[20])
        np.testing.assert_array_equal(effect.white_at(19 / 30), run[1])

        right = _white_pass(14, 28, 2, right=True)
        np.testing.assert_array_equal(effect.right[220], np.maximum(right[5], right[6]))
        np.testing.assert_array_equal(effect.right[222], right[7])

    def test_normal_white_sweeps_follow_tempo_in_named_and_independent_modes(self):
        def bands(elapsed, bpm):
            """Make a brief bass attack each beat with a steady middle band."""
            age = (elapsed - 0.12) % (60 / bpm)
            return np.array([0.05, np.exp(-age / 0.04), 0.4, 0.0, 0.0])

        def display_at_tempo(bpm, *, custom=False):
            display = Display9000(self.config)
            display.action("skip")
            display.state.custom = custom
            display.state.analyzer = display.state.red = display.state.white = 6
            for index in range(480):
                elapsed = (index + 1) / 60
                frame = display.tick(
                    elapsed, HEIGHTS, 0, TARGETS, atlas_motion_targets=bands(elapsed, bpm)
                )
                self.assertEqual(frame.effect, "")
            self.assertFalse(display.patterns.beat_enabled)
            self.assertAlmostEqual(display.patterns.spiders.beat.bpm, bpm, delta=2)
            return display, frame.white

        slow, slow_white = display_at_tempo(90)
        near, near_white = display_at_tempo(124)
        fast, fast_white = display_at_tempo(150)
        custom, custom_white = display_at_tempo(150, custom=True)
        self.assertLess(slow.patterns.spiders.white_rate, 0.85)
        self.assertEqual(near.patterns.spiders.white_offset, 0.0)
        self.assertGreater(fast.patterns.spiders.white_rate, 1.14)
        self.assertEqual(fast.patterns.spiders.white_offset, custom.patterns.spiders.white_offset)
        np.testing.assert_array_equal(fast_white, custom_white)
        self.assertFalse(np.array_equal(slow_white, fast_white))
        self.assertFalse(np.array_equal(near_white, fast_white))

        previous = fast.patterns.spiders.white_offset
        fast.patterns.configure_beat(False, ("AUX", "different track"))
        self.assertIsNone(fast.patterns.spiders.beat.bpm)
        self.assertEqual(fast.patterns.spiders.white_offset, previous)
        for index in range(120):
            frame = slow.tick(8 + (index + 1) / 60, np.zeros(11), 0, np.zeros(11),
                              atlas_motion_targets=np.zeros(5))
        self.assertFalse(frame.white.any())
        self.assertIsNone(slow.patterns.spiders.beat.bpm)
        self.assertAlmostEqual(slow.patterns.spiders.white_rate, 1.0, delta=0.02)
        for index in range(300):
            time = (index + 1) / 60
            frame = slow.tick(10 + time, HEIGHTS, 0, TARGETS, atlas_motion_targets=bands(time, 150))
            self.assertEqual(frame.effect, "")
        self.assertAlmostEqual(slow.patterns.spiders.beat.bpm, 150, delta=2)
        self.assertGreater(slow.patterns.spiders.white_rate, 1.14)
