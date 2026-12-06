import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from car_dsp_lab.audio.playback_devices import available_outputs, available_sources
from car_dsp_lab.common.audio_constants import BLOCK
from car_dsp_lab.legacy.loopback_session import LiveSession
from car_dsp_lab.models.audio_devices import AudioSource, OutputDevice
from car_dsp_lab.models.sound_presets import Settings


class DeviceRoutingTests(unittest.TestCase):
    def test_diagnostic_export_contains_counters_without_music(self):
        session = self.session()
        session.last_block = np.full((BLOCK, 2), 0.5, np.float32)
        session.input_overflows = 3
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "diagnostic.json"
            session.save_diagnostics(path)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertFalse(data["audio_recorded"])
            self.assertEqual(data["wasapi_input_overflows"], 3)
            self.assertNotIn("last_block", data)
            self.assertNotIn("raw", data)

    @staticmethod
    def session(kind="loopback", preset="k_bypass", report=lambda *_: None):
        return LiveSession(
            AudioSource("cable" if kind == "loopback" else 2, "Cable", kind),
            OutputDevice(1, "Headphones", endpoint_id="phones"),
            Settings(preset_key=preset),
            report,
        )

    def test_same_device_cannot_feed_itself(self):
        with self.assertRaises(ValueError):
            LiveSession(
                AudioSource("phones", "Different alias"),
                OutputDevice(1, "Headphones", endpoint_id="phones"),
                Settings(),
                lambda *_: None,
            )
        with self.assertRaises(ValueError):
            LiveSession(
                AudioSource("unknown", "Headphones"),
                OutputDevice(1, "Headphones"),
                Settings(),
                lambda *_: None,
            )

    def test_output_enumeration_and_windows_only_guard(self):
        fake_sc = types.SimpleNamespace(
            all_speakers=lambda: [
                types.SimpleNamespace(id="a", name="Cable", channels=2),
                types.SimpleNamespace(id="b", name="Headphones", channels=2),
            ]
        )
        fake_sd = types.SimpleNamespace(
            query_hostapis=lambda: [{"name": "MME"}, {"name": "Windows WASAPI"}],
            query_devices=lambda: [
                {"name": "Cable", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2},
                {"name": "Cable", "hostapi": 1, "max_input_channels": 0, "max_output_channels": 2},
                {
                    "name": "Headphones",
                    "hostapi": 1,
                    "max_input_channels": 0,
                    "max_output_channels": 2,
                },
                {
                    "name": "CABLE Output",
                    "hostapi": 1,
                    "max_input_channels": 2,
                    "max_output_channels": 0,
                },
            ],
        )
        with (
            patch("car_dsp_lab.audio.playback_devices.sys.platform", "win32"),
            patch.dict(sys.modules, {"soundcard": fake_sc, "sounddevice": fake_sd}),
        ):
            outputs = available_outputs()
            self.assertEqual([d.id for d in outputs], [1, 2])
            self.assertEqual([d.endpoint_id for d in outputs], ["a", "b"])
            self.assertEqual(
                [d.kind for d in available_sources()], ["loopback", "loopback", "input"]
            )
        with patch("car_dsp_lab.audio.playback_devices.sys.platform", "linux"):
            with self.assertRaises(RuntimeError):
                available_outputs()
            with self.assertRaises(RuntimeError):
                self.session().start()

    def test_unknown_loopback_destination_identity_fails_safely(self):
        import ctypes

        session = self.session()
        session.destination = OutputDevice(1, "Unmatched")
        com = types.SimpleNamespace(CoInitializeEx=lambda *_: 0, CoUninitialize=lambda: None)
        fake_sc = types.SimpleNamespace(get_speaker=lambda _: types.SimpleNamespace(id="cable"))
        with (
            patch.object(ctypes, "windll", types.SimpleNamespace(ole32=com), create=True),
            patch.dict(sys.modules, {"soundcard": fake_sc}),
        ):
            session._capture_loopback()
        self.assertTrue(session.stop_requested.is_set())
        self.assertIn("照合", session.failure)

    def test_output_callback_fills_all_samples_on_failure(self):
        session = self.session()
        out = np.full((117, 2), np.nan, np.float32)
        with patch.object(session.renderer, "render", side_effect=RuntimeError("callback error")):
            session._output_callback(out, len(out), None, None)
        self.assertTrue(np.all(out == 0))
        self.assertEqual(session.failure, "callback error")
        self.assertTrue(session.stop_requested.is_set())

    def test_callback_status_and_invalid_capture_are_recorded(self):
        session = self.session(kind="input")
        session._output_callback(
            np.empty((300, 2), np.float32), 300, None, types.SimpleNamespace(output_underflow=True)
        )
        session._input_callback(
            np.ones((123, 2), np.float32) * 0.1,
            123,
            None,
            types.SimpleNamespace(input_overflow=True),
        )
        self.assertEqual(session.output_underflows, 1)
        self.assertEqual(session.input_overflows, 1)
        self.assertEqual(session.raw.available, 123)
        session._input_callback(np.full((512, 2), np.nan, np.float32), 512, None, None)
        self.assertTrue(session.stop_requested.is_set())
        self.assertEqual(session.raw.available, 123)

    def test_native_and_loopback_sessions_keep_streams_open_during_update(self):
        import ctypes
        import time

        for kind in ("input", "loopback"):
            with self.subTest(kind=kind):
                opened, reports, played, failures, update_audio_end = [], [], [], [], []

                def report(kind, message):
                    reports.append(kind)
                    if kind == "updated":
                        # The notification precedes enqueueing the final fade
                        # block, which the limiter delays by another block.
                        update_audio_end.append(session.ready.written + 2 * BLOCK)

                session = self.session(kind=kind, preset="k_studio", report=report)

                class FakeStream:
                    def __init__(self, **kw):
                        self.kw = kw
                        self.latency = 0.1
                        self.closed = threading.Event()
                        self.worker = None
                        self.is_input = "Input" == type(self).__name__

                    def __enter__(self):
                        self.assert_config = (
                            self.kw["blocksize"] == 0 and self.kw["latency"] >= 0.08
                        )
                        if not self.assert_config:
                            failures.append(RuntimeError("unsafe stream configuration"))
                        opened.append("input" if self.is_input else "output")

                        def run():
                            try:
                                while not self.closed.wait(512 / 48000):
                                    if self.is_input:
                                        self.kw["callback"](
                                            np.full((512, 2), 0.1, np.float32), 512, None, None
                                        )
                                    else:
                                        out = np.full((512, 2), np.nan, np.float32)
                                        self.kw["callback"](out, 512, None, None)
                                        played.append(out.copy())
                            except BaseException as error:
                                failures.append(error)

                        self.worker = threading.Thread(target=run)
                        self.worker.start()
                        return self

                    def __exit__(self, *_):
                        self.closed.set()
                        self.worker.join(timeout=1)

                class Input(FakeStream):
                    pass

                class Output(FakeStream):
                    pass

                class Recorder:
                    def __enter__(self):
                        opened.append("input")
                        return self

                    def __exit__(self, *_):
                        pass

                    def record(self, numframes):
                        session.stop_requested.wait(numframes / 48000)
                        return np.full((numframes, 2), 0.1, np.float32)

                fake_sd = types.SimpleNamespace(
                    OutputStream=Output,
                    InputStream=Input,
                    check_output_settings=lambda **_: None,
                    check_input_settings=lambda **_: None,
                    WasapiSettings=lambda **_: object(),
                )
                fake_sc = types.SimpleNamespace(
                    get_speaker=lambda _: types.SimpleNamespace(id="cable"),
                    get_microphone=lambda *_, **__: types.SimpleNamespace(
                        isloopback=True, recorder=lambda **_: Recorder()
                    ),
                )
                com = types.SimpleNamespace(
                    CoInitializeEx=lambda *_: 0, CoUninitialize=lambda: None
                )
                with (
                    patch("car_dsp_lab.audio.playback_devices.sys.platform", "win32"),
                    patch.object(ctypes, "windll", types.SimpleNamespace(ole32=com), create=True),
                    patch.dict(sys.modules, {"sounddevice": fake_sd, "soundcard": fake_sc}),
                ):
                    session.start()
                    deadline = time.monotonic() + 3
                    while (
                        session.processed_frames < 6000
                        and session.running
                        and time.monotonic() < deadline
                    ):
                        time.sleep(0.01)
                    session.request_settings(Settings(preset_key="k_bypass")).join(timeout=2)
                    deadline = time.monotonic() + 3
                    while (
                        "updated" not in reports and session.running and time.monotonic() < deadline
                    ):
                        time.sleep(0.01)
                    deadline = time.monotonic() + 3
                    while (
                        (not update_audio_end or session.ready.read < update_audio_end[0] + 2048)
                        and session.running
                        and time.monotonic() < deadline
                    ):
                        time.sleep(0.01)
                    session.stop()
                    session.thread.join(timeout=2)
                self.assertFalse(session.thread.is_alive())
                self.assertEqual(opened.count("output"), 1)
                self.assertEqual(opened.count("input"), 1)
                self.assertIn("updated", reports)
                self.assertNotIn("error", reports, msg=session.failure)
                self.assertEqual(failures, [])
                all_audio = np.concatenate(played)
                self.assertTrue(np.isfinite(all_audio).all())
                self.assertGreater(float(np.max(all_audio)), 0.05)
                self.assertLess(float(np.max(abs(all_audio))), 0.94)
                self.assertEqual(session.renderer.underruns, 0)
                self.assertEqual(session.raw.dropped, 0)
                np.testing.assert_allclose(all_audio[-1500:-600], 0.065, atol=2e-4)
                self.assertFalse(session.last_diagnostics["audio_recorded"])

    def test_capture_failure_reports_error_and_ends_session(self):
        reports = []
        session = self.session(report=lambda kind, _: reports.append(kind))
        fake_sd = types.SimpleNamespace(
            WasapiSettings=lambda **_: object(),
            check_output_settings=lambda **_: (_ for _ in ()).throw(
                RuntimeError("device unplugged")
            ),
        )
        with (
            patch("car_dsp_lab.audio.playback_devices.sys.platform", "win32"),
            patch.dict(sys.modules, {"sounddevice": fake_sd}),
        ):
            session.start()
            session.thread.join(timeout=4)
        self.assertFalse(session.running)
        self.assertEqual(reports, ["error", "stopped"])
        self.assertIn("device unplugged", session.last_diagnostics["error"])

    def test_latest_settings_request_wins_when_old_build_finishes_late(self):
        session = self.session()
        old_started, release_old, new_ready = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )

        def build(settings):
            if settings.preset_key == "k_studio":
                old_started.set()
                release_old.wait(timeout=2)
            else:
                new_ready.set()
            return settings

        with patch("car_dsp_lab.legacy.loopback_session.StreamingDSP", side_effect=build):
            old = session.request_settings(Settings(preset_key="k_studio"))
            self.assertTrue(old_started.wait(timeout=1))
            new = session.request_settings(Settings(preset_key="k_bypass"))
            self.assertTrue(new_ready.wait(timeout=1))
            new.join(timeout=1)
            release_old.set()
            old.join(timeout=1)
            self.assertFalse(old.is_alive())
            self.assertFalse(new.is_alive())
            self.assertEqual(session.pending.preset_key, "k_bypass")
            self.assertEqual(session.settings.preset_key, "k_bypass")
