import io
import tempfile
import types
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from scipy.signal import freqz

from car_dsp_lab.audio.button_sound import beep_wav
from car_dsp_lab.controllers.backend import dispatch
from car_dsp_lab.controllers.lab_controller import LabController
from car_dsp_lab.models.audio_selection import DSP_CYCLE
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse


class FakeSession:
    def __init__(self, settings, report):
        self.settings = settings
        self.report = report
        self.endpoint = None
        self.connection_state = "connected"
        self.applied_generation = self.generation = 0
        self.monitor_error = None
        self.started = self.stopped = False

    def request_settings(self, settings):
        self.settings = settings
        self.generation += 1

    def set_effect(self, enabled):
        self.enabled = enabled

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


class IndependentAudioTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name)
        self.root = patch("car_dsp_lab.controllers.lab_controller.PROJECT_ROOT", self.path)
        self.root.start()
        self.sessions = patch(
            "car_dsp_lab.controllers.lab_controller.WindowsInsertSession", FakeSession
        )
        self.sessions.start()
        self.lab = LabController(capture=False)
        # Exercise the production auto-start path without real endpoint changes.
        self.lab.capture_enabled = True
        self.lab.button_sound = Mock()

    def tearDown(self):
        self.lab.close()
        self.sessions.stop()
        self.root.stop()
        self.folder.cleanup()

    def test_eq_selection_starts_only_eq_and_dsp_stop_keeps_same_insert(self):
        self.lab.update_settings({"eq_mode": "Rock"})
        session = self.lab.live
        self.assertTrue(session.started)
        self.assertFalse(self.lab.state()["dsp_enabled"])
        self.assertEqual(session.settings.preset_key, "k_bypass")
        self.assertEqual(session.settings.position, "All")
        gains = session.settings.eq_gains
        self.assertTrue(any(gains))
        self.lab.toggle_pc()
        self.assertTrue(self.lab.state()["dsp_enabled"])
        self.assertEqual(session.settings.preset_key, "k_hall")
        self.lab.toggle_pc()
        self.assertIs(self.lab.live, session)
        self.assertFalse(session.stopped)
        self.assertEqual(session.settings.preset_key, "k_bypass")
        self.assertEqual(session.settings.eq_gains, gains)
        self.lab.update_settings({"eq_mode": "Flat"})
        self.assertIs(self.lab.live, session)
        ir, _ = matrix_impulse(session.settings, 48000)
        np.testing.assert_array_equal(ir, [[1, 1, 0, 0]])

    def test_eq_without_soundfield_has_boost_and_no_stereo_crossfeed(self):
        self.lab.update_settings({"eq_gains": [6, 0, 0, 0, 0, 0, 0, 0, 0]})
        ir, _ = matrix_impulse(self.lab.live.settings, 48000)
        np.testing.assert_array_equal(ir[:, 2:], 0)
        _, response = freqz(ir[:, 0], worN=np.array([60, 8000]), fs=48000)
        self.assertGreater(20 * np.log10(abs(response[0])), 5)
        self.assertAlmostEqual(20 * np.log10(abs(response[1])), 0, delta=0.1)

    def test_dsp_cycle_wraps_and_does_not_modify_eq_or_restart(self):
        self.lab.update_settings({"eq_mode": "Dance"})
        session, gains = self.lab.live, self.lab.settings.eq_gains
        self.lab.update_settings({"preset_key": "k_bypass"})
        visited = []
        for _ in DSP_CYCLE:
            dispatch(self.lab, "dsp_cycle", {})
            visited.append(self.lab.settings.preset_key)
            self.assertEqual(self.lab.settings.eq_gains, gains)
            self.assertIs(self.lab.live, session)
        self.assertEqual(tuple(visited), DSP_CYCLE)
        self.assertTrue(self.lab.selection.dsp_enabled)
        dispatch(self.lab, "dsp_off", {})
        self.assertFalse(self.lab.selection.dsp_enabled)
        self.assertEqual(self.lab.settings.preset_key, "k_bypass")
        self.lab.cycle_dsp()
        self.assertEqual(self.lab.settings.preset_key, "k_bypass")
        self.lab.cycle_dsp()
        self.assertEqual(self.lab.settings.preset_key, DSP_CYCLE[0])

    def test_user_curve_survives_presets_and_restart(self):
        gains = [4.5, 1.5, 0, -1.5, 0, 0, 1.5, 0, 0]
        self.lab.update_settings({"eq_gains": gains})
        self.lab.update_settings({"eq_mode": "Rock"})
        self.lab.update_settings({"eq_mode": "User"})
        self.assertEqual(self.lab.settings.eq_gains, tuple(gains))
        restored = LabController(capture=False)
        restored.button_sound = Mock()
        try:
            restored.update_settings({"eq_mode": "Flat"})
            restored.update_settings({"eq_mode": "User"})
            self.assertEqual(restored.settings.eq_gains, tuple(gains))
        finally:
            restored.close()

    def test_beep_off_is_enforced_by_backend_and_persists(self):
        dispatch(self.lab, "key_sound", {})
        self.lab.button_sound.play.assert_called_once()
        dispatch(self.lab, "user_settings", {"key_sounds": False})
        dispatch(self.lab, "key_sound", {})
        self.lab.button_sound.play.assert_called_once()
        restored = LabController(capture=False)
        restored.button_sound = Mock()
        try:
            self.assertFalse(restored.user_settings.key_sounds)
            restored.key_sound()
            restored.button_sound.play.assert_not_called()
        finally:
            restored.close()
        with self.assertRaises(ValueError):
            self.lab.update_user_settings({"key_sounds": "false"})

    def test_short_beep_has_soft_edges_and_low_peak(self):
        with wave.open(io.BytesIO(beep_wav()), "rb") as wav:
            self.assertEqual(wav.getframerate(), 48000)
            self.assertAlmostEqual(wav.getnframes() / 48000, 0.060)
            pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        self.assertEqual(pcm[0], 0)
        self.assertLess(abs(int(pcm[-1])), 10)
        self.assertLess(np.max(abs(pcm)) / 32767, 0.064)

    def test_invalid_saved_user_preferences_do_not_prevent_start(self):
        path = self.path / "backups/user_settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        for content in ("[]", '{"eq_curves": []}'):
            path.write_text(content, encoding="utf-8")
            with self.assertLogs("car_dsp_lab.controllers.lab_controller", level="ERROR"):
                restored = LabController(capture=False)
            restored.button_sound = Mock()
            try:
                self.assertTrue(restored.user_settings.key_sounds)
            finally:
                restored.close()

    def test_restored_eq_starts_without_sfc(self):
        self.lab.update_settings({"eq_mode": "Dance"})
        with (
            patch(
                "car_dsp_lab.controllers.lab_controller.SpectrumMonitor",
                return_value=Mock(
                    endpoint=None, paused=types.SimpleNamespace(set=Mock(), clear=Mock())
                ),
            ),
            patch("car_dsp_lab.controllers.lab_controller.MediaMonitor", return_value=Mock()),
        ):
            restored = LabController(capture=True)
            restored.button_sound = Mock()
            try:
                self.assertIsNotNone(restored.live)
                self.assertEqual(restored.live.settings.preset_key, "k_bypass")
                self.assertFalse(restored.selection.dsp_enabled)
            finally:
                restored.close()
