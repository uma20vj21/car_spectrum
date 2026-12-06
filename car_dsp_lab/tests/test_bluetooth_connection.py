"""Disconnects, profile changes and mono previews must keep audio safe."""

import types
import unittest
from unittest.mock import Mock, patch
import numpy as np
from car_dsp_lab.audio.file_player import Player
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.models.windows_output import DefaultEndpoint, SetupRequired
from car_dsp_lab.windows.output_connection import refresh_output
from car_dsp_lab.windows.output_monitor import OutputMonitor
from car_dsp_lab.windows.playback_session import WindowsInsertSession


class BluetoothConnectionTests(unittest.TestCase):
    def setUp(self):
        self.endpoint = DefaultEndpoint("speaker", "Bluetooth", 48000, 2)
        self.session = WindowsInsertSession(Settings(), Mock())
        self.session.endpoint = self.endpoint
        self.session.connection_state = "connected"
        self.session.store = Mock()
        self.session.applied_generation = 0
        self.monitor = Mock()

    def refresh(self, endpoint):
        return refresh_output(self.session, self.monitor, Mock(return_value=endpoint), Mock())

    def test_disconnect_disables_filters_and_recovers_on_same_endpoint(self):
        for _ in range(2):
            self.assertFalse(
                refresh_output(
                    self.session, self.monitor, Mock(side_effect=OSError("disconnected")), Mock()
                )
            )
        self.session.store.disable.assert_called_once()
        self.monitor.close.assert_called_once()
        self.session.report.assert_called_once()
        self.assertEqual(self.session.applied_generation, -1)
        self.assertTrue(self.refresh(self.endpoint))
        self.assertEqual(self.session.connection_state, "connected")
        self.assertEqual(self.session.device_switches, 0)

    def test_same_endpoint_hfp_format_change_reopens_and_republishes(self):
        self.assertTrue(self.refresh(DefaultEndpoint("speaker", "Bluetooth", 16000, 1)))
        self.assertEqual(self.session.format_changes, 1)
        self.assertEqual(self.session.device_switches, 0)
        self.assertEqual(self.session.applied_generation, -1)
        self.monitor.close.assert_called_once()
        self.session.store.disable.assert_called_once()

    def test_unregistered_new_device_disables_old_filters_before_error(self):
        with self.assertRaises(SetupRequired):
            refresh_output(
                self.session,
                self.monitor,
                Mock(return_value=DefaultEndpoint("new", "New", 48000, 2)),
                Mock(side_effect=SetupRequired("register")),
            )
        self.session.store.disable.assert_called_once()
        self.monitor.close.assert_called_once()
        self.assertEqual(self.session.endpoint, self.endpoint)
        self.assertEqual(self.session.setup_endpoint.id, "new")

    def test_mono_meter_uses_native_rate_and_safe_stereo_loopback(self):
        self.session.endpoint = DefaultEndpoint("speaker", "Bluetooth", 16000, 1)
        recorder = Mock()
        recorder.__enter__ = Mock()
        recorder.__exit__ = Mock()
        recorder.record.return_value = np.ones((8, 2), np.float32) * 0.1
        mic = Mock()
        mic.recorder.return_value = recorder
        soundcard = Mock()
        soundcard.get_microphone.return_value = mic
        monitor = OutputMonitor(soundcard, self.session)
        monitor.read()
        mic.recorder.assert_called_once_with(samplerate=16000, channels=[0, 1], blocksize=2048)
        soundcard.get_microphone.assert_called_once_with(id="speaker", include_loopback=True)
        recorder.record.side_effect = OSError("disconnected")
        monitor.read()
        self.assertIsNone(self.session.last_block)
        self.assertEqual(self.session.current_peak, 0)
        recorder.__exit__.assert_called_once()

    def test_failed_meter_open_cleans_candidate_without_stopping_dsp(self):
        recorder = Mock()
        recorder.__enter__ = Mock(side_effect=OSError("device unavailable"))
        recorder.__exit__ = Mock()
        soundcard = Mock()
        soundcard.get_microphone.return_value.recorder.return_value = recorder
        monitor = OutputMonitor(soundcard, self.session)
        monitor.read()
        recorder.__exit__.assert_called_once()
        self.assertIsNone(monitor.recorder)
        self.assertIsNone(self.session.failure)

    def test_mono_preview_downmixes_both_channels(self):
        class Stream:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                self.active = False

            def start(self):
                self.active = True

            def stop(self):
                self.active = False

            def close(self):
                pass

        fake = types.SimpleNamespace(OutputStream=Stream, WasapiSettings=lambda **kwargs: kwargs)
        destination = types.SimpleNamespace(id=3, endpoint_id="speaker", channels=1)
        player = Player()
        samples = np.tile([0.2, 0.6], (4096, 1)).astype(np.float32)
        with (
            patch.dict("sys.modules", {"sounddevice": fake}),
            patch(
                "car_dsp_lab.windows.default_device.default_endpoint", return_value=self.endpoint
            ),
            patch(
                "car_dsp_lab.audio.playback_devices.available_outputs", return_value=[destination]
            ),
        ):
            player.play(samples, samples, True)
            self.assertEqual(player.stream.kwargs["channels"], 1)
            output = np.empty((512, 1), np.float32)
            player.stream.kwargs["callback"](output, 512, None, None)
            np.testing.assert_allclose(output, 0.4)
            player.stop()
