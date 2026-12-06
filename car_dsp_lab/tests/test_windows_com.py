from pathlib import Path
import sys
import threading
import types
import unittest
from unittest.mock import Mock, patch

import numpy as np

from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.models.windows_output import DefaultEndpoint, SetupRequired
from car_dsp_lab.windows.playback_session import WindowsInsertSession


class InsertCOMTests(unittest.TestCase):
    def test_every_new_worker_initializes_com_until_recorder_cleanup_finishes(self):
        # SoundCard is already imported; a restart must not depend on its
        # one-time module initialization or another thread's COM apartment.
        for result in (0, 1):  # S_OK and S_FALSE both require CoUninitialize.
            with self.subTest(result=result):
                active = threading.local()
                events = []

                def initialize(*args):
                    active.initialized = True
                    events.append("initialize")
                    return result

                def uninitialize():
                    self.assertTrue(active.initialized)
                    active.initialized = False
                    events.append("uninitialize")

                def endpoint():
                    self.assertTrue(active.initialized)
                    events.append("endpoint")
                    return DefaultEndpoint("test-device", "Test output", 48000, 2)

                ole32 = Mock(
                    CoInitializeEx=Mock(side_effect=initialize),
                    CoUninitialize=Mock(side_effect=uninitialize),
                )
                guardian = Mock()
                guardian.poll.return_value = None
                guardian.stdin.closed = False
                store = Mock()
                recorder = Mock()
                sc = types.SimpleNamespace(get_microphone=Mock())
                sc.get_microphone.return_value.recorder.return_value = recorder

                def close_recorder(*args):
                    self.assertTrue(active.initialized)
                    events.append("recorder_closed")

                recorder.__enter__ = Mock()
                recorder.__exit__ = Mock(side_effect=close_recorder)
                with (
                    patch.dict(sys.modules, {"soundcard": sc}),
                    patch(
                        "car_dsp_lab.windows.session_worker.ctypes.WinDLL",
                        return_value=ole32,
                        create=True,
                    ),
                    patch(
                        "car_dsp_lab.windows.session_worker.default_endpoint", side_effect=endpoint
                    ),
                    patch(
                        "car_dsp_lab.windows.session_worker.installation_path",
                        return_value=Path("unused"),
                    ),
                    patch("car_dsp_lab.windows.session_worker.check_endpoint"),
                    patch("car_dsp_lab.windows.session_worker.ConfigStore", return_value=store),
                    patch(
                        "car_dsp_lab.windows.session_worker.subprocess.Popen", return_value=guardian
                    ),
                    patch(
                        "car_dsp_lab.windows.session_worker.subprocess.CREATE_NO_WINDOW",
                        0,
                        create=True,
                    ),
                ):
                    for _ in range(3):
                        reports = []
                        session = WindowsInsertSession(
                            Settings(), lambda *args: reports.append(args)
                        )

                        def capture(**kwargs):
                            self.assertTrue(active.initialized)
                            session.stop_requested.set()
                            return np.zeros((8, 2), dtype=np.float32)

                        recorder.record.side_effect = capture
                        session.start()
                        session.thread.join(timeout=3)
                        self.assertFalse(session.thread.is_alive())
                        self.assertIsNone(session.failure)
                        self.assertIsNone(session.monitor_error)
                        self.assertEqual(session.frames_played, 8)
                        self.assertEqual(reports[-1][0], "stopped")
                self.assertEqual(
                    events,
                    ["initialize", "endpoint", "endpoint", "recorder_closed", "uninitialize"] * 3,
                )
                self.assertEqual(ole32.CoInitializeEx.call_count, 3)
                self.assertEqual(ole32.CoUninitialize.call_count, 3)

    def test_setup_failure_uninitializes_com_and_reports_stopped(self):
        ole32 = Mock()
        ole32.CoInitializeEx.return_value = 0
        reports = []
        session = WindowsInsertSession(Settings(), lambda *args: reports.append(args))
        with (
            patch.dict(sys.modules, {"soundcard": types.SimpleNamespace()}),
            patch(
                "car_dsp_lab.windows.session_worker.ctypes.WinDLL", return_value=ole32, create=True
            ),
            patch(
                "car_dsp_lab.windows.session_worker.default_endpoint",
                side_effect=SetupRequired("setup needed"),
            ),
        ):
            session.start()
            session.thread.join(timeout=3)
        self.assertFalse(session.thread.is_alive())
        self.assertEqual(session.failure, "setup needed")
        self.assertEqual([kind for kind, _ in reports], ["setup_required", "stopped"])
        ole32.CoUninitialize.assert_called_once_with()

    def test_failed_initialization_never_uses_audio_api_or_uninitializes_com(self):
        ole32 = Mock()
        ole32.CoInitializeEx.return_value = -2147418113  # E_UNEXPECTED
        reports = []
        session = WindowsInsertSession(Settings(), lambda *args: reports.append(args))
        with (
            patch.dict(sys.modules, {"soundcard": types.SimpleNamespace()}),
            patch(
                "car_dsp_lab.windows.session_worker.ctypes.WinDLL", return_value=ole32, create=True
            ),
            patch("car_dsp_lab.windows.session_worker.default_endpoint") as endpoint,
        ):
            session.start()
            session.thread.join(timeout=3)
        self.assertFalse(session.thread.is_alive())
        self.assertIn("0x8000ffff", session.failure)
        self.assertEqual([kind for kind, _ in reports], ["error", "stopped"])
        endpoint.assert_not_called()
        ole32.CoUninitialize.assert_not_called()
