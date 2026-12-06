"""Regressions for live bubbles, wipe-free red playback and intact bold logos."""

import json
import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from scipy.ndimage import label

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_bubbles import LARGE, MEDIUM, SMALL, AquamarineBubbles, Bubble
from car_dsp_lab.processing.dpx9000_geometry import WHITE
from car_dsp_lab.processing.dpx9000_modes import ASSETS

TAIL_SECONDS = 11  # A slow dot takes about 10.3 seconds to clear the full panel.


class BubbleTests(unittest.TestCase):
    """Test sound-dependent lifetimes instead of testing a movie-table copy."""

    def test_loudness_sets_size_positions_vary_and_seed_reproduces_input(self):
        runs = []
        for strength, seed in ((0.18, 42), (0.8, 42), (0.8, 42), (0.8, 43)):
            bubbles = AquamarineBubbles(seed)
            for _ in range(60):
                bubbles.advance(strength, 1 / 60)
            runs.append(bubbles)
        self.assertLess(max(b.radius for b in runs[0].items), max(b.radius for b in runs[1].items))
        self.assertGreater(len({b.x for b in runs[1].items}), 3)
        self.assertEqual(runs[1].items, runs[2].items)
        self.assertNotEqual(runs[1].items, runs[3].items)

    def test_no_periodic_reset_at_old_loop_durations(self):
        bubbles = AquamarineBubbles(9005)
        snapshots = {}
        for frame in range(1, 445):
            bubbles.advance(0.7, 1 / 60)
            if frame in (102, 204, 222, 444):
                snapshots[frame] = bubbles.render().tobytes()
        self.assertNotEqual(snapshots[102], snapshots[204])
        self.assertNotEqual(snapshots[222], snapshots[444])

    def test_three_sizes_are_born_independently_during_steady_sound(self):
        """A steady loud input still produces the middle rim and small dots."""
        bubbles = AquamarineBubbles()
        for _ in range(360):
            bubbles.advance(0.8, 1 / 60)
        visible = [bubble for bubble in bubbles.items if 0 <= bubble.y < 32]
        self.assertEqual({b.radius for b in visible}, {size.radius for size in (SMALL, MEDIUM, LARGE)})
        for size in (SMALL, MEDIUM, LARGE):
            born = [b for b in visible if b.radius == size.radius]
            self.assertTrue(all(b.speed == size.speed and b.x in size.columns for b in born))
            self.assertTrue(all(b.stepped for b in born))
        self.assertGreater(len({b.born for b in visible}), 7)

    def test_live_rims_keep_the_same_hollow_shape_while_ascending(self):
        """Each regular upward step moves the rim by two physical rows."""
        bubbles = AquamarineBubbles()
        for size, count in ((SMALL, 1), (MEDIUM, 12), (LARGE, 28)):
            bubble = Bubble(30, 18, size.radius, size.speed, 0, size.thickness, stepped=True)
            bubbles.items = [bubble]
            first = bubbles.render()
            self.assertEqual(first.sum(), count)
            self.assertFalse(first[~WHITE].any())
            if count > 1:
                self.assertFalse(first[18, 30])
            bubble.y -= 2
            aged = bubbles.render()
            np.testing.assert_array_equal(first[2:], aged[:-2])
            self.assertFalse(aged[-2:].any())

    def test_each_circle_rises_without_wrapping_and_population_stays_bounded(self):
        bubbles = AquamarineBubbles()
        bubbles.items = [Bubble(23, 12, 7.25, 18, 0)]
        previous = bubbles.items[0]
        bubbles.advance(0, 0.1)
        self.assertAlmostEqual(previous.y, 10.2)
        for _ in range(240):
            bubbles.advance(0, 1 / 60)
        self.assertNotIn(previous, bubbles.items)
        for frame in range(7200):
            bubbles.advance(0.9 if frame % 12 < 6 else 0.1, 1 / 60)
            self.assertLessEqual(len(bubbles.items), bubbles.limit)
        self.assertTrue(np.isfinite(bubbles.render()).all())

    def test_silence_stall_and_repeated_draws_do_not_queue_births(self):
        bubbles = AquamarineBubbles()
        for _ in range(180):
            bubbles.advance(0, 1 / 60, active=False)
        self.assertFalse(bubbles.items)
        bubbles.advance(0.8, 100)
        self.assertLessEqual(len(bubbles.items), 4)
        before = [(b.x, b.y, b.born) for b in bubbles.items]
        a = bubbles.render()
        for _ in range(5):
            np.testing.assert_array_equal(bubbles.render(), a)
        self.assertEqual(before, [(b.x, b.y, b.born) for b in bubbles.items])
        bubbles.advance(0, 0.1, active=False)
        self.assertEqual(len(bubbles.items), len(before))
        self.assertTrue(all(b.y < y for b, (_, y, _) in zip(bubbles.items, before)))
        for _ in range(240):
            bubbles.advance(0, 1 / 60, active=False)
        self.assertFalse(bubbles.items)

    def test_rings_are_hollow_binary_and_only_use_white_emitters(self):
        bubbles = AquamarineBubbles()
        yy, xx = np.indices((32, 64))
        for radius in (3.05, 7.25):
            bubbles.items = [Bubble(31.4, 15.2, radius, 12, 0)]
            mask = bubbles.render()
            self.assertGreater(mask.sum(), 6)
            self.assertFalse(mask[(xx + yy) % 2 != 0].any())
            self.assertFalse(mask[np.hypot(xx - 31.4, yy - 15.2) < radius - 1].any())
            self.assertTrue(np.isin(mask, (0, 1)).all())

    def test_silent_bubble_keeps_ascending_until_its_rim_leaves_the_top(self):
        bubbles = AquamarineBubbles()
        circle = Bubble(31.4, 15.2, 7.25, 18, 0)
        bubbles.items = [circle]
        for _ in range(60):
            before = circle.y
            bubbles.advance(0, 1 / 60, active=False)
            self.assertAlmostEqual(circle.y, before - 18 / 60)
            self.assertIs(bubbles.items[0], circle)
            self.assertGreater(bubbles.render().sum(), 0)
        self.assertLess(circle.y, 0, "The visible lower rim survives past the centre exit")
        for _ in range(60):
            bubbles.advance(0, 1 / 60, active=False)
        self.assertFalse(bubbles.items)
        self.assertFalse(bubbles.render().any())

    def test_sound_return_does_not_reset_surviving_bubbles(self):
        bubbles = AquamarineBubbles()
        survivor = Bubble(31.4, 25, 7.25, 18, 0)
        bubbles.items = [survivor]
        for _ in range(45):
            bubbles.advance(0, 1 / 60, active=False)
        before = survivor.y
        bubbles.advance(0.8, 1 / 60, active=True)
        self.assertTrue(any(item is survivor for item in bubbles.items))
        self.assertLess(survivor.y, before)
        self.assertGreater(len(bubbles.items), 1)


class AquamarineIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Use the actual display with audio devices disabled."""
        pygame.display.init()
        pygame.font.init()
        cls.config, _ = load_reference()

    def test_named_and_independent_white_share_the_live_engine(self):
        display = Display9000(self.config)
        display.action("skip")
        display.state.analyzer = 4
        display.state.custom = False
        for second in np.arange(0, 2, 1 / 60):
            visual = display.tick(second, [10] * 11, 3, np.ones(11) * 0.8)
        expected = display.patterns.bubbles.render()
        np.testing.assert_array_equal(visual.white, expected)
        self.assertGreater(expected.sum(), 0)
        independent = display.patterns.colour("white", 4, display.elapsed, [10] * 11, 3, 0.8)
        np.testing.assert_array_equal(independent, expected)
        for second in np.arange(2, 3, 1 / 60):
            visual = display.tick(second, [0] * 11, 0, np.zeros(11))
        self.assertFalse(display.patterns.active)
        self.assertTrue(visual.white.any(), "Existing bubbles outlive the silence gate")
        for second in np.arange(3, 3 + TAIL_SECONDS, 1 / 60):
            visual = display.tick(second, [0] * 11, 0, np.zeros(11))
        self.assertFalse(visual.white.any())
        self.assertFalse(display.patterns.bubbles.items)

    def test_source_switch_and_pause_keep_sound_and_animation_clocks_separate(self):
        now = [0.0]
        controller = ReferenceController(
            self.config, no_audio=True, output=Mock(no_audio=True), clock=lambda: now[0]
        )
        try:
            controller.display.patterns.bubbles.advance(0.8, 0.1)
            self.assertTrue(controller.display.patterns.bubbles.items)
            before = list(controller.display.patterns.bubbles.items)
            controller.select("silence")
            self.assertEqual(controller.display.patterns.bubbles.items, before)
            controller.display.action("skip")
            controller.display.state.analyzer = 4
            controller.display.state.custom = False
            controller.paused = True
            before_elapsed = controller.display.patterns.bubbles.elapsed
            now[0] = 40
            controller.tick()
            self.assertEqual(controller.display.patterns.bubbles.elapsed, before_elapsed)
            controller.paused = False
            controller.tick()
            self.assertEqual(controller.display.patterns.bubbles.items, before)
        finally:
            controller.close()

    def test_named_custom_and_scanned_wht5_show_tail_without_changing_other_gates(self):
        display = Display9000(self.config)
        display.action("skip")
        display.state.analyzer = 4
        display.state.custom = False
        for second in np.arange(0, 2, 1 / 60):
            display.tick(second, [10] * 11, 3, np.ones(11) * 0.8)
        survivors = {id(item) for item in display.patterns.bubbles.items}
        for second in np.arange(2, 2.8, 1 / 60):
            visual = display.tick(second, [0] * 11, 0, np.zeros(11))
        self.assertFalse(display.patterns.active)
        self.assertGreater(visual.white.sum(), 0)
        self.assertFalse(visual.red.any())
        self.assertTrue(all(id(item) in survivors for item in display.patterns.bubbles.items))
        display.state.custom = True
        display.state.white, display.state.red = 4, 2
        custom = display.tick(display.elapsed, [0] * 11, 0, np.zeros(11))
        np.testing.assert_array_equal(custom.white, visual.white)
        patterns = display.patterns
        np.testing.assert_array_equal(
            patterns.colour("white", 10, 16.1, [0] * 11, 0, 0), visual.white
        )
        self.assertFalse(patterns.colour("white", 11, 16.1, [0] * 11, 0, 0).any())
        for choice in (1, 2, 3, 5, 6, 8, 9):
            self.assertFalse(patterns.colour("white", choice, 0, [0] * 11, 0, 0).any())
        for analyzer in (2, 3, 5, 6, 8, 12):
            display.state.custom, display.state.analyzer = False, analyzer
            red, white = patterns.render(display.state, display.elapsed, [0] * 11, 0, np.zeros(11))
            self.assertFalse(red.any() or white.any(), analyzer)

    def test_silence_button_keeps_existing_bubbles_but_starts_no_new_ones(self):
        now = [0.0]
        controller = ReferenceController(
            self.config, no_audio=True, output=Mock(no_audio=True), clock=lambda: now[0]
        )
        try:
            controller.display.action("skip")
            controller.display.state.analyzer = 4
            controller.display.state.custom = False
            controller.select("tone_1000")
            for frame in range(61):
                now[0] = frame / 60
                controller.tick()
            before = list(controller.display.patterns.bubbles.items)
            identities = {id(item) for item in before}
            self.assertTrue(before)
            controller.select("silence")
            self.assertEqual(controller.display.patterns.bubbles.items, before)
            for frame in range(1, 61):
                now[0] = 1 + frame / 60
                controller.tick()
                self.assertTrue(
                    all(
                        id(item) in identities for item in controller.display.patterns.bubbles.items
                    )
                )
            self.assertGreater(controller.visual.white.sum(), 0)
            self.assertFalse(controller.display.patterns.active)
            for frame in range(1, TAIL_SECONDS * 60 + 1):
                now[0] = 2 + frame / 60
                controller.tick()
            self.assertFalse(controller.display.patterns.bubbles.items)
            self.assertFalse(controller.visual.white.any())
        finally:
            controller.close()

    def test_natural_pcm_end_lets_bubbles_finish_after_the_silence_gate(self):
        from car_dsp_lab.audio.reference_audio import ReferenceClip, tone

        now = [0.0]
        controller = ReferenceController(
            self.config, no_audio=True, output=Mock(no_audio=True), clock=lambda: now[0]
        )
        try:
            controller.display.action("skip")
            controller.display.state.analyzer = 4
            controller.display.state.custom = False
            controller.clip = ReferenceClip(tone("tone_1000").samples[:28800], "0.6s tone", False)
            controller.mode = "wav"
            for frame in range(85):
                now[0] = frame / 60
                controller.tick()
            self.assertTrue(controller.finished)
            self.assertFalse(controller.display.patterns.active)
            self.assertGreater(controller.visual.white.sum(), 0)
            for frame in range(85, 85 + TAIL_SECONDS * 60):
                now[0] = frame / 60
                controller.tick()
            self.assertFalse(controller.visual.white.any())
            self.assertFalse(controller.display.patterns.bubbles.items)
        finally:
            controller.close()

    def test_red_normal_poses_do_not_return_to_fullscreen_diagonal_selection(self):
        display = Display9000(self.config)
        seq = display.patterns.sequences["red_5"]
        columns = np.arange(64)
        lanes = ((columns >= 7) & (columns <= 10) |
                 (columns >= 32) & (columns <= 34) |
                 (columns >= 54) & (columns <= 57))
        for second in np.arange(0, seq.duration * 3, 1 / 60):
            red = display.patterns.motion["red_5"].at(second, 1)
            self.assertEqual(int(red[:, ~lanes].sum()), 0, second)
        display.action("skip")
        display.action("mode_next")
        visual = display.tick(0.2, [10] * 11, 3, np.ones(11))
        self.assertEqual(visual.effect, "colour_wipe")
        self.assertGreater(visual.red[:, ~lanes].sum(), 0)

    def test_red_wave_enters_from_below_and_leaves_above(self):
        """The lit window traverses one fixed red path from bottom to top."""
        display = Display9000(self.config)
        wave = display.patterns.motion["red_5"]
        left = [wave.at(second, 1)[:, :16] for second in (0.02, 0.5, 2.4, 5.8, 7.5, 7.95)]
        empty, first, growing, tail, between, again = left
        self.assertFalse(empty.any() or between.any())
        self.assertGreaterEqual(np.nonzero(first)[0].min(), 23)
        self.assertLess(np.nonzero(growing)[0].min(), np.nonzero(first)[0].min())
        self.assertLess(np.nonzero(tail)[0].max(), 17)
        self.assertGreaterEqual(np.nonzero(again)[0].min(), 23)
        self.assertFalse(wave.at(3, 1)[WHITE].any())

    def test_bold_strokes_keep_their_counters_without_unintended_pinholes(self):
        bold = json.loads((ASSETS / "bold_eq.json").read_text(encoding="utf-8"))
        mask = np.array([[c == "1" for c in row] for row in bold["rows"]])
        self.assertTrue(mask[20:25, :4].all(), "E lower-left stroke is continuous")
        regions, n = label(~mask, np.ones((3, 3)))
        inner = [
            int((regions == i).sum())
            for i in range(1, n + 1)
            if not ((regions[[0, -1]] == i).any() or (regions[:, [0, -1]] == i).any())
        ]
        self.assertEqual(len(inner), 1, "Only Q's intended main counter remains")
        self.assertGreater(inner[0], 100)
        hall = json.loads((ASSETS / "hall_header.json").read_text(encoding="utf-8"))
        hall_mask = np.array([[c == "1" for c in row] for row in hall["hall_rows"]])
        objects, n = label(hall_mask, np.ones((3, 3)))
        self.assertEqual(n, 4, "H, a, l, l remain intact without detached specks")
        self.assertGreater(min(int((objects == i).sum()) for i in range(1, n + 1)), 100)


if __name__ == "__main__":
    unittest.main()
