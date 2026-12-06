"""770 display migration, transport capability gates and strengthened DSP safety."""

import json
import time
import unittest
from unittest.mock import patch

import numpy as np

from car_dsp_lab.models.display_settings import MODES, DisplaySettings
from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.bass_boost import bass_impulse
from car_dsp_lab.processing.file_renderer import render_audio
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse
from car_dsp_lab.windows.media import MediaMonitor


class Dpx770Tests(unittest.TestCase):
    def test_old_deck_display_numbers_are_migrated_without_audio_changes(self):
        display = DisplaySettings.load({"mode": "custom", "blue_pattern": 8,
                                        "white_pattern": 9, "brightness": 5, "dimmed": True})
        self.assertEqual(MODES, ("crossWave", "blueCurtain", "peakHold", "boomerang",
                                 "plasma", "custom"))
        self.assertEqual((display.mode, display.blue_pattern, display.white_pattern),
                         ("peakHold", 2, 2))
        self.assertEqual(display.brightness, 5)
        self.assertTrue(display.dimmed)
        self.assertEqual(display.top_mode, "track")
        self.assertEqual(DisplaySettings.load({"model": "dpx770", "top_mode": "alternate"}).top_mode,
                         "track")
        self.assertEqual(DisplaySettings.load({"model": "dpx770", "top_mode": "dolphin"}).top_mode,
                         "dolphin")
        with self.assertRaises(ValueError):
            display.update({"top_mode": "alternate"})
        with self.assertRaises(ValueError):
            display.update({"mode": "heartAttack"})
        with self.assertRaises(ValueError):
            display.update({"white_pattern": 7})

    def test_transport_is_capability_gated_and_never_uses_global_media_keys(self):
        media = MediaMonitor()
        media.control_thread = object()
        media.received = time.monotonic()
        media.value = {"available": False, "volume_available": True}
        for action in ("toggle", "next", "previous", "unknown"):
            with self.assertRaises(ValueError):
                media.request(action)
        media.request("volume_down")
        self.assertEqual(media.commands.get_nowait(), "volume_down")
        self.assertTrue(media.state()["busy"])
        media.request("volume_up")
        self.assertTrue(media.commands.empty())
        media.control_thread = None
        media.close()

    def test_transport_timeout_kills_child_and_reports_failure(self):
        import subprocess

        media = MediaMonitor()
        media.commands.put("next")
        with patch("car_dsp_lab.windows.media.subprocess.Popen") as factory:
            process = factory.return_value.__enter__.return_value
            process.communicate.side_effect = [subprocess.TimeoutExpired("helper", 6), ("", "")]
            process.kill.side_effect = lambda: media.closed.set()
            media._control()
            process.kill.assert_called_once()
            self.assertEqual(media.results.get_nowait()[0], "next")
            self.assertFalse(media.pending.is_set())

    def test_volume_feedback_uses_acknowledged_value_instead_of_stale_watch_value(self):
        for accepted in (True, False):
            with self.subTest(accepted=accepted):
                media = MediaMonitor()
                media.received = time.monotonic()
                media.value = {"volume": 0.4, "volume_available": True}
                media.commands.put("volume_up")
                def reply(*args, media=media, accepted=accepted, **kwargs):
                    media.closed.set()
                    return json.dumps({"ok": accepted, "volume_available": True, "volume": 0.55}), ""
                with patch("car_dsp_lab.windows.media.subprocess.Popen") as factory:
                    factory.return_value.__enter__.return_value.communicate.side_effect = reply
                    media._control()
                feedback = media.state()["volume_feedback"]
                self.assertEqual(feedback["serial"], int(accepted))
                if accepted:
                    self.assertEqual(feedback["volume"], 0.55)
                    self.assertEqual(feedback["action"], "volume_up")
                    self.assertGreater(feedback["confirmed_at"], 0)
                    self.assertEqual(media.state()["volume"], 0.55 if accepted else 0.4)
                else:
                    self.assertNotIn("volume", feedback)

    def test_stronger_effect_is_silent_for_silent_input_and_has_linear_headroom(self):
        for key in PRESETS:
            with self.subTest(key=key):
                h, gain = matrix_impulse(Settings(preset_key=key), 48000)
                expected = gain * (1 + (bass_impulse(2, 48000)[0] if key != "k_bypass" else 0))
                np.testing.assert_allclose(h[0], [expected, expected, 0, 0], atol=5e-8)
                _, rendered = render_audio(np.zeros((4096, 2), np.float32),
                                            Settings(preset_key=key, nuance="High"))
                np.testing.assert_array_equal(rendered, 0)


if __name__ == "__main__":
    unittest.main()
