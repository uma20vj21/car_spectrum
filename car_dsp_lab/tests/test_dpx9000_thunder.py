"""Regressions for Thunder's red gaps and complete white flashes."""

import unittest

import numpy as np

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_geometry import WHITE


class ThunderTests(unittest.TestCase):
    """Use the regular display path for the named and separate colours."""

    def setUp(self):
        self.display = Display9000(load_reference()[0])
        self.display.action("skip")
        self.display.state.custom = False
        self.display.state.analyzer = 7

    def frame(self, age, *, audible=True):
        """Draw a Thunder pose with or without a current audio input."""
        targets = np.full(11, float(audible))
        return self.display.tick(age, [12 * int(audible)] * 11, 3, targets)

    def test_red_gap_goes_inward_without_leaving_isolated_emitters(self):
        rest = self.frame(0).red
        self.assertEqual(rest.sum(), 568)
        at_edge = self.frame(0.20).red
        self.assertFalse(at_edge[[0, 1, 31]].any())
        np.testing.assert_array_equal(at_edge[2:31], rest[2:31])

        crossing = self.frame(0.904).red
        self.assertFalse(crossing[[8, 24]].any())
        np.testing.assert_array_equal(np.flatnonzero(crossing[7]), np.arange(10, 53, 4))
        np.testing.assert_array_equal(np.flatnonzero(crossing[25]), np.arange(10, 53, 4))
        self.assertFalse(crossing[WHITE].any())
        cycle = self.display.patterns.sequences["red_8"].duration
        np.testing.assert_array_equal(self.frame(cycle).red, rest)

    def test_white_sweep_reaches_both_edges_and_shares_the_independent_colour(self):
        left = self.frame(0.904).white
        self.assertTrue(left[22, [0, 2, 4]].all())
        self.assertFalse(left[22, 62])
        right = self.frame(3.90).white
        self.assertTrue(right[22, [58, 60, 62]].all())
        self.assertFalse(right[22, 0])

        flash = self.frame(6.669)
        self.assertGreaterEqual(flash.white[:, 43].sum(), 14)
        self.assertGreaterEqual(flash.white[:, 56].sum(), 8)
        self.assertTrue(flash.white[22, 0])
        self.assertFalse(flash.white[~WHITE].any())

        state = self.display.state
        state.custom = True
        state.red = state.white = 7
        mixed = self.frame(6.669)
        np.testing.assert_array_equal(mixed.red, flash.red)
        np.testing.assert_array_equal(mixed.white, flash.white)
        state.red = 11
        white_only = self.frame(6.669)
        self.assertFalse(white_only.red.any())
        np.testing.assert_array_equal(white_only.white, flash.white)

    def test_silent_start_and_audio_changes_keep_the_sweeps_at_their_current_phase(self):
        start = self.frame(0, audible=False)
        self.assertTrue(start.red.any())
        np.testing.assert_array_equal(np.argwhere(start.white), [[17, 11]])
        left = self.frame(0.904, audible=False)
        self.assertTrue(left.white[22, [0, 2, 4]].all())
        self.assertFalse(np.array_equal(left.red, start.red))

        age = 1.603
        with_sound = self.frame(age)
        silent = self.frame(age, audible=False)
        self.assertTrue(self.display.patterns.active)  # Other effects still have their hold.
        self.assertEqual(with_sound.white[:, 14].sum(), 10)
        np.testing.assert_array_equal(np.flatnonzero(silent.white[:, 14]), [16, 22])
        np.testing.assert_array_equal(silent.red, with_sound.red)

        age = 3.90
        later = self.frame(age, audible=False)
        self.assertTrue(later.white[22, [58, 60, 62]].all())
        self.assertFalse(later.white[22, 0])
        resumed = self.frame(age)
        np.testing.assert_array_equal(later.red, resumed.red)
        expected = self.display.patterns.motion["white_8"].at(age, 2)
        np.testing.assert_array_equal(resumed.white, expected)

    def test_independent_thunder_colors_in_silence(self):
        age = 6.669
        named = self.frame(age, audible=False)
        state = self.display.state
        state.custom = True
        state.red = state.white = 7
        selected = self.frame(age, audible=False)
        np.testing.assert_array_equal(selected.red, named.red)
        np.testing.assert_array_equal(selected.white, named.white)
        self.assertFalse(selected.white[:, [43, 56]].any())
        self.assertTrue(selected.white[22, 0])

        state.white = 11
        red_only = self.frame(age, audible=False)
        self.assertFalse(red_only.white.any())
        np.testing.assert_array_equal(red_only.red, named.red)
