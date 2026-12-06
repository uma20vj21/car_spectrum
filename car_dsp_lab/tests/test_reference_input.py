"""Playback capture stays read-only, contiguous, bounded and recoverable."""

import threading
import types
import unittest
from unittest.mock import Mock, patch

import numpy as np

from car_dsp_lab.audio.reference_audio import tone
from car_dsp_lab.audio.reference_input import PlaybackHistory, ReferenceInput
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.models.windows_output import DefaultEndpoint
from car_dsp_lab.windows.spectrum_monitor import SpectrumMonitor


class ReferenceInputTests(unittest.TestCase):
    def test_contiguous_windows_across_chunks_and_ring_wrap(self):
        history = PlaybackHistory(clock=lambda: 0.0)
        count = len(history.data) + 6000
        samples = np.column_stack((np.arange(count), -np.arange(count))).astype(np.float32)
        for offset in range(0, count, 2048):
            history.push(samples[offset : offset + 2048])
        np.testing.assert_array_equal(history.window(4096), samples[-4096:])
        np.testing.assert_array_equal(history.window(4096, 100), samples[-8896:-4800])
        self.assertEqual(history.count, len(history.data))
        # A block larger than the ring retains its tail without growing memory.
        history.push(samples)
        np.testing.assert_array_equal(history.window(4096), samples[-4096:])

    def test_startup_padding_stale_disconnect_and_invalid_pcm(self):
        now = [0.0]
        history = PlaybackHistory(clock=lambda: now[0])
        history.push(np.ones((100, 2), np.float32))
        self.assertFalse(history.window(4096)[:-100].any())
        self.assertTrue(history.window(4096)[-100:].all())
        self.assertFalse(history.window(4096, 100).any())
        now[0] = 0.26
        self.assertFalse(history.window(4096).any())
        history.push(np.ones((100, 2), np.float32))
        history.push(None)
        self.assertFalse(history.window(4096).any())
        for data in (np.ones((100, 1)), np.full((100, 2), np.nan)):
            with self.assertRaises(ValueError):
                history.push(data)
        for size, delay in ((0, 0), (4096, -1), (4096, 5001)):
            with self.assertRaises(ValueError):
                history.window(size, delay)

    def test_input_start_pause_reuse_and_shutdown(self):
        monitor = Mock(paused=threading.Event(), endpoint=None, monitor_error=None)
        factory = Mock(return_value=monitor)
        source = ReferenceInput(monitor_factory=factory)
        source.start()
        callback = factory.call_args.kwargs["on_block"]
        self.assertEqual(factory.call_args.kwargs["capture_rate"], 48000)
        callback(np.ones((4096, 2), np.float32))
        self.assertTrue(source.window(4096).all())
        source.stop()
        callback(np.ones((4096, 2), np.float32))
        self.assertFalse(source.window(4096).any())
        self.assertTrue(monitor.paused.is_set())
        source.start()
        monitor.start.assert_called_once()
        self.assertFalse(monitor.paused.is_set())
        source.close()
        monitor.stop.assert_called_once()

    def make_controller(self):
        config, _ = load_reference()
        now = [0.0]
        live = Mock(status="PC音声: test")
        live.window.return_value = np.repeat(tone("tone_100").window(48000, 4096), 2, axis=1)
        output = Mock(no_audio=False)
        controller = ReferenceController(
            config, clock=lambda: now[0], output=output, live_input=live
        )
        return controller, now, live, output

    def test_pc_input_drives_bars_and_frame_without_audio_replay(self):
        controller, now, live, output = self.make_controller()
        controller.select("system")
        for _ in range(90):
            now[0] += 1 / 60
            controller.tick()
        self.assertGreater(controller.analyzer.heights.max(), 20)
        self.assertEqual(controller.frame_step, 8)
        output.play.assert_not_called()
        live.window.return_value = np.zeros((4096, 2))
        for _ in range(180):
            now[0] += 1 / 60
            controller.tick()
        self.assertFalse(controller.analyzer.heights.any())
        self.assertEqual(controller.frame_step, 0)
        controller.select("wav")
        controller.tick()
        self.assertIn("WAV未指定", controller.notice)
        self.assertEqual(controller.mode, "system")
        controller.select("system")
        self.assertEqual(controller.notice, "")
        controller.close()
        live.close.assert_called_once()
        output.close.assert_called_once()

    def test_switch_pause_sync_and_resume_use_current_pcm(self):
        c, now, live, output = self.make_controller()
        c.sync_offset_ms = -100
        c.select("system")
        self.assertEqual(c.sync_offset_ms, 0)
        c.adjust_sync(-10)
        self.assertEqual(c.sync_offset_ms, 0)
        c.adjust_sync(100)
        now[0] += 0.1
        c.tick()
        live.window.assert_called_with(4096, 100)
        heights = c.analyzer.heights.copy()
        c.paused = True
        live.window.return_value = np.repeat(tone("tone_8000").window(48000, 4096), 2, axis=1)
        now[0] += 1
        np.testing.assert_array_equal(c.tick(), heights)
        c.paused = False
        now[0] += 0.1
        c.tick()
        expected_band = np.searchsorted(c.analyzer.edges, 8000, side="right") - 1
        self.assertEqual(c.target.argmax(), expected_band)
        c.select("tone_1000")
        output.play.assert_called_once()
        live.stop.assert_called()
        c.select("system")
        self.assertIsNone(c.clip)
        output.stop.assert_called()
        self.assertEqual(output.play.call_count, 1)

    def test_no_audio_mode_cannot_open_pc_capture(self):
        config, _ = load_reference()
        live = Mock()
        c = ReferenceController(config, no_audio=True, live_input=live)
        c.select("system")
        live.start.assert_not_called()
        self.assertEqual(c.mode, "silence")

    def test_default_device_changes_reopen_fixed_rate_and_clear_old_history(self):
        source = SpectrumMonitor(capture_rate=48000)
        blocks = []
        source.on_block = lambda data: blocks.append(None if data is None else data.copy())
        endpoints = iter(
            [
                DefaultEndpoint("a", "A", 44100, 2),
                DefaultEndpoint("b", "B", 96000, 2),
                DefaultEndpoint("b", "B", 16000, 1),
            ]
        )
        clock = [0.6]
        captures = []

        def make_recorder(**kwargs):
            recorder = Mock()
            recorder.__enter__ = Mock()
            recorder.__exit__ = Mock()

            def read(**kw):
                clock[0] += 0.6
                if len(captures) == 3:
                    source.stop_requested.set()
                return np.full((2048, 2), len(captures), np.float32)

            recorder.record.side_effect = read
            captures.append((kwargs, recorder))
            return recorder

        sc = types.SimpleNamespace(get_microphone=Mock())
        sc.get_microphone.return_value.recorder.side_effect = make_recorder
        ole = Mock()
        ole.CoInitializeEx.return_value = 0
        with (
            patch.dict("sys.modules", soundcard=sc),
            patch("car_dsp_lab.windows.spectrum_monitor.ctypes.WinDLL", return_value=ole),
            patch(
                "car_dsp_lab.windows.spectrum_monitor.time.monotonic", side_effect=lambda: clock[0]
            ),
            patch(
                "car_dsp_lab.windows.spectrum_monitor.default_endpoint",
                side_effect=lambda: next(endpoints),
            ),
        ):
            source._run()
        self.assertIsNone(source.monitor_error)
        self.assertEqual(len(captures), 3)
        for kwargs, recorder in captures:
            self.assertEqual(kwargs, {"samplerate": 48000, "channels": [0, 1], "blocksize": 2048})
            recorder.__exit__.assert_called_once()
        self.assertEqual(
            [None if b is None else int(b[0, 0]) for b in blocks], [None, 1, None, 2, None, 3, None]
        )
        ole.CoUninitialize.assert_called_once()


if __name__ == "__main__":
    unittest.main()
