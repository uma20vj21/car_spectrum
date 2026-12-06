import sys
import types
import unittest
from unittest.mock import patch

import numpy as np

from car_dsp_lab.audio.file_player import Player
from car_dsp_lab.processing.crossfade import Crossfade


class SeamlessPlaybackTests(unittest.TestCase):
    def test_ab_switch_does_not_advance_or_restart_position(self):
        player = Player()
        dry = np.zeros((7000, 2), dtype=np.float32)
        wet = np.ones_like(dry) * 0.8
        player.buffers = dry, wet
        first, done = player.pull(1000)
        self.assertFalse(done)
        self.assertTrue(np.all(first == 0.8))
        player.use_effect = False
        second, done = player.pull(1500)
        self.assertEqual(player.position, 2500)
        self.assertFalse(done)
        self.assertLess(abs(float(second[0, 0] - first[-1, 0])), 0.001)
        self.assertAlmostEqual(float(second[-1, 0]), 0, places=6)
        player.use_effect = True
        third, _ = player.pull(1500)
        self.assertLess(abs(float(third[0, 0] - second[-1, 0])), 0.001)
        self.assertAlmostEqual(float(third[-1, 0]), 0.8, places=6)

    def test_ab_fade_reversal_is_continuous(self):
        fade = Crossfade(True, frames=100)
        dry = np.zeros((40, 2), dtype=np.float32)
        wet = np.ones_like(dry)
        fade.set_wet(False)
        forward = fade.mix(dry, wet)
        fade.set_wet(True)
        reverse = fade.mix(dry, wet)
        self.assertLess(abs(float(reverse[0, 0] - forward[-1, 0])), 0.011)
        self.assertGreater(float(reverse[-1, 0]), float(reverse[0, 0]))

    def test_new_preview_fades_in_at_same_position(self):
        player = Player()
        player.buffers = (np.zeros((8000, 2), np.float32), np.ones((8000, 2), np.float32) * 0.2)
        player.stream = types.SimpleNamespace(active=True)
        before, _ = player.pull(1000)
        player.replace_buffers(
            np.zeros((8000, 2), np.float32), np.ones((8000, 2), np.float32) * 0.7
        )
        during, _ = player.pull(1024)
        self.assertEqual(player.position, 2024)
        self.assertLess(abs(float(during[0, 0] - before[-1, 0])), 0.001)
        self.assertGreater(float(during[-1, 0]), 0.2)
        after, _ = player.pull(2048)
        self.assertAlmostEqual(float(after[-1, 0]), 0.7, places=5)
        self.assertIsNone(player.previous_buffers)

    def test_repeated_preview_update_finishes_each_fade(self):
        player = Player()
        empty = np.zeros((10000, 2), np.float32)
        player.buffers = empty, empty + 0.1
        player.stream = types.SimpleNamespace(active=True)
        player.replace_buffers(empty, empty + 0.4)
        first, _ = player.pull(512)
        player.replace_buffers(empty, empty + 0.8)
        second, _ = player.pull(512)
        self.assertLess(abs(float(second[0, 0] - first[-1, 0])), 0.001)
        for _ in range(10):
            last, _ = player.pull(512)
        self.assertAlmostEqual(float(last[-1, 0]), 0.8, places=6)

    def test_sounddevice_callback_continues_across_ab_change(self):
        class FakeStream:
            def __init__(self, **kw):
                self.callback = kw["callback"]
                self.active = False

            def start(self):
                self.active = True

            def stop(self):
                self.active = False

            def close(self):
                pass

        class CallbackStop(Exception):
            pass

        fake_sd = types.SimpleNamespace(
            OutputStream=FakeStream, CallbackStop=CallbackStop, WasapiSettings=lambda **kw: kw
        )
        player = Player()
        original = np.full((4096, 2), 0.1, np.float32)
        endpoint = types.SimpleNamespace(id="windows-current-default")
        destination = types.SimpleNamespace(id=18, endpoint_id=endpoint.id)
        with (
            patch.dict(sys.modules, {"sounddevice": fake_sd}),
            patch("car_dsp_lab.windows.default_device.default_endpoint", return_value=endpoint),
            patch(
                "car_dsp_lab.audio.playback_devices.available_outputs", return_value=[destination]
            ),
        ):
            player.play(original, original * 2, True)
            stream = player.stream
            out = np.empty((1024, 2), np.float32)
            stream.callback(out, 1024, None, None)
            player.use_effect = False
            stream.callback(out, 1024, None, None)
            self.assertIs(player.stream, stream)
            self.assertEqual(player.position, 2048)
            self.assertTrue(player.playing)
            player.stop()
