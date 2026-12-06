"""Exercise the Driving display across silence, overlays and playback restarts."""

import unittest

import numpy as np

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_volume import HOLD_SECONDS


class DrivingSilenceTests(unittest.TestCase):
    """Use the normal display controls and compare the actual red and white dot arrays."""

    @classmethod
    def setUpClass(cls):
        """Load the same panel configuration as the Windows display worker."""
        cls.config, _ = load_reference()

    def driving(self, beat=False):
        """Select Driving through the analyzer control while the input is silent."""
        display = Display9000(self.config)
        display.action("skip")
        display.patterns.configure_beat(beat, "AUX")
        display.action("mode_previous")
        self.tick(display, 1.0, 0)
        return display

    def tick(self, display, seconds, strength):
        """Keep residual bar heights high so only the current input can stop the road."""
        kick = np.exp(-((seconds % 0.4) / 0.04))
        bands = strength * np.array([0.05, kick, 0.4, 0.0, 0.0])
        return display.tick(
            seconds, [12] * 11, 0, np.full(11, strength), atlas_motion_targets=bands
        )

    def assert_car_only(self, frame):
        """All 33 white dots fit the car at the bottom centre of screenshot 2."""
        self.assertEqual(np.count_nonzero(frame.white), 33)
        self.assertEqual(np.count_nonzero(frame.white[25:32, 25:38]), 33)

    def test_first_silent_selection_uses_initial_road_after_another_mode_played(self):
        """Silently entering Driving after other music still starts on its first grid."""
        display = Display9000(self.config)
        display.action("skip")
        self.tick(display, 8.0, 0.7)
        display.action("mode_previous")
        initial = display.patterns.sequences["driving"].frames[0] & 1
        self.assertTrue(initial.any())
        for seconds in (10.0, 11.0, 50.0):
            frame = self.tick(display, seconds, 0)
            np.testing.assert_array_equal(frame.red, initial)
            self.assert_car_only(frame)

    def test_stop_and_resume_at_several_road_positions_with_and_without_beat_sync(self):
        """Hold native and intermediate frames exactly, through short and long gaps."""
        for beat in (False, True):
            with self.subTest(beat=beat):
                display = self.driving(beat)
                now = 1.0
                for index in range(1, 182):
                    now = 1.0 + index / 60
                    self.tick(display, now, 0.8)
                if beat:
                    self.assertIsNotNone(display.patterns.beat.bpm)
                positions = set()
                for gap in (0.12, 2.0, 45.0):
                    # The recording intentionally repeats some poses. Stop on a distinct grid.
                    for _ in range(60):
                        now += 1 / 60
                        before = self.tick(display, now, 0.8)
                        if before.red.tobytes() not in positions and before.white.sum() > 33:
                            break
                    else:
                        self.fail("Driving did not reach another visible road position with rings")
                    road = before.red.copy()
                    playing_white = before.white.copy()
                    positions.add(road.tobytes())
                    self.assertTrue(road.any())
                    for offset in (1 / 60, gap / 2, gap):
                        still = self.tick(display, now + offset, 0.0)
                        np.testing.assert_array_equal(still.red, road)
                        self.assert_car_only(still)
                    now += gap + 1 / 60
                    resumed = self.tick(display, now, 0.8)
                    np.testing.assert_array_equal(resumed.red, road)
                    np.testing.assert_array_equal(resumed.white, playing_white)
                    self.assertGreater(resumed.white.sum(), 33)
                    for _ in range(60):
                        now += 1 / 60
                        if not np.array_equal(self.tick(display, now, 0.8).red, road):
                            break
                    else:
                        self.fail("The road stayed frozen after sound returned")
                self.assertEqual(len(positions), 3)

    def test_volume_overlay_returns_to_the_last_visible_road_in_silence(self):
        """Keep the volume display until it expires, then reveal the same road and car."""
        display = self.driving()
        self.tick(display, 1.1, 0.8)
        pressed_at = 1.55
        road = self.tick(display, pressed_at, 0.8).red.copy()
        display.action("volume_more")
        overlay = self.tick(display, pressed_at + 0.1, 0.8)
        self.assertEqual(overlay.effect, "volume")
        self.tick(display, pressed_at + 0.25, 0)
        expires_at = pressed_at + HOLD_SECONDS
        self.assertEqual(self.tick(display, expires_at - 1 / 60, 0).effect, "volume")
        returned = self.tick(display, expires_at, 0)
        self.assertEqual(returned.effect, "")
        np.testing.assert_array_equal(returned.red, road)
        self.assert_car_only(returned)

    def test_all_off_blanks_the_panel_and_restores_the_last_road_in_silence(self):
        """Switch sources while the road is moving, then return to AUX with no sound."""
        display = self.driving()
        self.tick(display, 1.1, 0.8)
        road = self.tick(display, 1.55, 0.8).red.copy()
        display.action("source_ALL_OFF")
        for strength in (0, 0.8):
            blank = self.tick(display, display.elapsed + 1.0, strength)
            self.assertFalse(blank.red.any() or blank.white.any())
        display.action("source_AUX")
        display.action("skip")
        back = self.tick(display, display.elapsed + 1.0, 0)
        np.testing.assert_array_equal(back.red, road)
        self.assert_car_only(back)
