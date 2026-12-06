"""Regression tests for Illusion geometry and the optional beat-driven clocks."""

import base64
import unittest
from dataclasses import asdict
from hashlib import sha256

import numpy as np

from car_dsp_lab.controllers.embedded_engine import EmbeddedEngine
from car_dsp_lab.models.aux_media import AuxMedia
from car_dsp_lab.models.display_settings import DisplaySettings
from car_dsp_lab.models.dpx9000 import State9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_geometry import WHITE
from car_dsp_lab.processing.dpx9000_modes import Patterns9000

DT = 1 / 60
HEIGHTS = np.full(11, 12)
TARGETS = np.full(11, 0.6)


def bands(seconds, period):
    """Return the shaped bass pulse and a continuous tone in a second band."""
    age = (seconds - 0.12) % period
    kick = np.exp(-age / 0.04) if seconds >= 0.12 else 0.0
    return np.array([0.05, kick, 0.4, 0.0, 0.0])


class BeatSyncTests(unittest.TestCase):
    """Check the masks and clocks at the ordinary analyzer selection."""

    @classmethod
    def setUpClass(cls):
        """Reuse the deck configuration across deterministic analyzer passes."""
        cls.config, _ = load_reference()

    def measure(self, bpm, *, enabled):
        """Hash the actual masks at both test tempos for each named mode."""
        patterns = Patterns9000(self.config)
        patterns.configure_beat(enabled, ("AUX", "test audio"))
        states = [State9000(custom=False, analyzer=index) for index in (3, 2, 12)]
        hashes = [sha256() for state in states]
        for frame in range(480):
            seconds = (frame + 1) * DT
            levels = bands(seconds, 60 / bpm)
            patterns.advance(HEIGHTS, TARGETS, DT, atlas_motion_targets=levels)
            if frame >= 300:
                for state, digest in zip(states, hashes):
                    for mask in patterns.render(state, seconds, HEIGHTS, 0, TARGETS):
                        digest.update(mask.tobytes())
        return patterns, [digest.hexdigest() for digest in hashes]

    def test_three_modes_follow_two_different_tempos_only_when_enabled(self):
        """All three modes keep their ordinary timing at the default OFF setting."""
        _, slow_off = self.measure(90, enabled=False)
        _, fast_off = self.measure(150, enabled=False)
        self.assertEqual(slow_off, fast_off)
        slow, slow_on = self.measure(90, enabled=True)
        fast, fast_on = self.measure(150, enabled=True)
        self.assertAlmostEqual(slow.beat.bpm, 90, delta=1)
        self.assertAlmostEqual(fast.beat.bpm, 150, delta=1)
        for index in range(3):
            self.assertNotEqual(slow_on[index], fast_on[index])
            self.assertNotEqual(slow_on[index], slow_off[index])
        for field in ("illusion_offset", "heart_offset", "driving_offset"):
            self.assertLess(getattr(slow, field), -0.65)
            self.assertGreater(getattr(fast, field), 0.65)

    def test_switch_and_silence_clear_the_estimate_without_resetting_the_picture(self):
        """A warm estimate holds through metadata refreshes and clears on real changes."""
        patterns, _ = self.measure(90, enabled=True)
        offset = patterns.illusion_offset
        patterns.configure_beat(True, ("AUX", "test audio"))
        self.assertIsNotNone(patterns.beat.bpm)
        patterns.configure_beat(True, ("AUX", "next track"))
        self.assertIsNone(patterns.beat.bpm)
        self.assertEqual(patterns.illusion_offset, offset)
        for frame in range(240):
            levels = bands(frame * DT, 0.4)
            patterns.advance(HEIGHTS, TARGETS, DT, atlas_motion_targets=levels)
        self.assertAlmostEqual(patterns.beat.bpm, 150, delta=1)
        for _ in range(90):
            patterns.advance(
                np.zeros(11), np.zeros(11), DT, atlas_motion_targets=np.zeros(5)
            )
        self.assertIsNone(patterns.beat.bpm)
        self.assertFalse(patterns.active)
        patterns.configure_beat(False, ("AUX", "next track"))
        offset = patterns.illusion_offset
        for frame in range(240):
            levels = bands(frame * DT, 0.4)
            patterns.advance(HEIGHTS, TARGETS, DT, atlas_motion_targets=levels)
        self.assertEqual(patterns.illusion_offset, offset)
        self.assertIsNone(patterns.beat.bpm)

    def test_shared_illusion_clock_keeps_seven_flashes_and_both_colour_lattices(self):
        """Verify the new stage timing and independent RED-4 and WHT-4 entry."""
        patterns = Patterns9000(self.config)
        motion = patterns.illusion
        named = State9000(custom=False, analyzer=3)
        custom = State9000(custom=True, red=3, white=3)
        patterns.active = True
        counts = []
        for stage in range(32):
            second = (stage + 0.5) * motion.step_s
            patterns.red_phase = patterns.white_phase = second
            red, white = patterns.render(named, second, HEIGHTS, 0, TARGETS)
            separate = patterns.render(custom, second, HEIGHTS, 0, TARGETS)
            np.testing.assert_array_equal(red, separate[0])
            np.testing.assert_array_equal(white, separate[1])
            self.assertFalse(red[WHITE].any())
            self.assertFalse(white[~WHITE].any())
            np.testing.assert_array_equal(red, motion.at(second + 16 * motion.step_s, 1))
            counts.append(int(np.count_nonzero(white)))
        self.assertAlmostEqual(16 * motion.step_s, 2.76, delta=0.015)
        self.assertEqual([i for i, count in enumerate(counts) if count], [3, 7, 11, 17, 21, 25, 31])
        self.assertGreater(counts[11], 780)
        self.assertGreater(counts[17], 300)
        self.assertGreater(counts[21], 350)

    def test_live_worker_accepts_settings_without_replaying_the_heart_entry(self):
        """Use the existing live display packet and exercise a known-track reset."""
        settings = asdict(DisplaySettings(model="dpx9000", analyzer_9000=2, custom_9000=False))
        settings.pop("beat_sync_9000")
        packet = {
            "model": "dpx9000",
            "epoch": 1,
            "play_opening": False,
            "source": "AUX",
            "display": settings,
            "pcm": base64.b64encode(np.zeros((4096, 2), "<f4").tobytes()).decode(),
            "pcm_rate": 48000,
            "parent": {
                "dsp_enabled": False,
                "sound_field": "k_bypass",
                "eq": {"name": "Flat", "gains": [0.0] * 9, "enabled": False},
            },
        }
        engine = EmbeddedEngine(packet)
        self.addCleanup(engine.controller.close)
        display = engine.controller.display
        self.assertFalse(display.patterns.beat_enabled)
        settings["beat_sync_9000"] = True
        engine.apply(packet)
        self.assertTrue(display.patterns.beat_enabled)
        self.assertIsNone(display.wipe_started)
        display.patterns.beat.period = 0.5
        packet["media"] = AuxMedia(title="Second track", title_known=True).wire()
        engine.apply(packet)
        self.assertIsNone(display.patterns.beat.bpm)
        self.assertIsNone(display.wipe_started)
