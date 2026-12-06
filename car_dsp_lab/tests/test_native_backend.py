import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from car_dsp_lab.controllers.lab_controller import LabController
from car_dsp_lab.models.display_settings import DisplaySettings
from car_dsp_lab.models.settings_validation import validate_settings
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.processing.spectrum import Spectrum


class BackendTests(unittest.TestCase):
    def test_display_settings_are_independent_and_limited_to_hardware_choices(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("car_dsp_lab.controllers.lab_controller.PROJECT_ROOT", Path(folder)),
        ):
            controller = LabController(capture=False)
            try:
                old_audio = controller.settings
                controller.update_display({"mode": "crossWave", "red_enabled": False, "brightness": 5})
                self.assertEqual(controller.settings, old_audio)
                self.assertEqual(controller.render_generation, 0)
                self.assertEqual(controller.display.brightness, 5)
                self.assertFalse(controller.display.red_enabled)
                controller.update_display({"beat_sync_9000": True})
                reloaded = LabController(capture=False)
                try:
                    self.assertTrue(reloaded.display.beat_sync_9000)
                    self.assertEqual(controller.settings, old_audio)
                finally:
                    reloaded.close()
                with self.assertRaises(ValueError):
                    DisplaySettings().update({"brightness": 14})
            finally:
                controller.close()

    def test_stereo_spectrum_is_from_signal_and_silence_clears(self):
        analyzer = Spectrum()
        t = np.arange(2048) / 48000
        signal = np.column_stack((0.1 * np.sin(2 * np.pi * 100 * t), np.zeros(2048)))
        levels, peak = analyzer.levels(signal, 48000)
        self.assertGreater(max(levels[:7]), 0.5)
        self.assertEqual(max(levels[7:]), 0)
        self.assertAlmostEqual(peak, 0.1, places=4)
        self.assertEqual(analyzer.levels(np.zeros((2048, 2)), 48000)[0], [0] * 14)

    def test_capture_stall_does_not_keep_last_spectrum_on_screen(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("car_dsp_lab.controllers.lab_controller.PROJECT_ROOT", Path(folder)),
        ):
            controller = LabController(capture=False)
            try:
                controller.monitor.endpoint = types.SimpleNamespace(rate=48000)
                controller.monitor.last_block = np.ones((2048, 2), np.float32) * 0.1
                controller.monitor.last_capture_time = time.monotonic() - 1
                self.assertEqual(controller.spectrum_frame()["levels"], [0] * 18)
            finally:
                controller.close()

    def test_invalid_ipc_settings_do_not_enter_dsp(self):
        for values in (
            {"late_pct": float("nan")},
            {"eq_gains": [0.5] * 9},
            {"eq_gains": [0] * 7},
            {"compression": 4},
            {"unknown": 0},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_settings(Settings(), values)

    def test_latest_preview_wins_and_stale_error_is_ignored(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("car_dsp_lab.controllers.lab_controller.PROJECT_ROOT", Path(folder)),
        ):
            controller = LabController(capture=False)
            started, release = threading.Event(), threading.Event()
            calls = []

            def renderer(samples, settings):
                calls.append(settings.late_pct)
                if len(calls) == 1:
                    started.set()
                    release.wait(2)
                    raise RuntimeError("stale preview")
                return samples, samples + settings.late_pct

            try:
                with (
                    patch(
                        "car_dsp_lab.controllers.lab_controller.read_source",
                        return_value=np.zeros((100, 2)),
                    ),
                    patch(
                        "car_dsp_lab.controllers.lab_controller.render_audio", side_effect=renderer
                    ),
                ):
                    controller.use_demo()
                    self.assertTrue(started.wait(1))
                    controller.update_settings({"late_pct": 35})
                    release.set()
                    deadline = time.monotonic() + 3
                    while controller.busy and time.monotonic() < deadline:
                        controller.poll()
                        time.sleep(0.01)
                    self.assertFalse(controller.busy)
                    self.assertIsNone(controller.error)
                    self.assertTrue(np.all(controller.effect == 35))
                    self.assertEqual(calls[-1], 35)
            finally:
                release.set()
                controller.close()

    def test_eq_preserves_soundfield_and_rejects_removed_models(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("car_dsp_lab.controllers.lab_controller.PROJECT_ROOT", Path(folder)),
        ):
            controller = LabController(capture=False)
            try:
                controller.update_settings({"preset_key": "k_studio"})
                for removed in ("pioneer", "dpx7000"):
                    with self.assertRaises(ValueError):
                        controller.update_settings({"eq_model": removed})
                self.assertEqual(controller.settings.preset_key, "k_studio")
                self.assertEqual(len(controller.settings.eq_gains), 9)
                controller.update_settings({"eq_mode": "Vocal"})
                self.assertTrue(any(controller.settings.eq_gains))
                controller.eq_memory(1, save=True)
                controller.update_settings({"eq_mode": "Flat"})
                controller.eq_memory(1)
                self.assertEqual(controller.settings.eq_mode, "User")
                self.assertTrue(any(controller.settings.eq_gains))
            finally:
                controller.close()
