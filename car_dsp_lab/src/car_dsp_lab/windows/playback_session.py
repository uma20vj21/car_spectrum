"""Lifecycle of DSP on Windows default playback; captured audio is never replayed."""

import json
import logging
import threading
from dataclasses import asdict
from pathlib import Path

from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.windows.session_worker import run_session

LOGGER = logging.getLogger(__name__)


class WindowsInsertSession:
    def __init__(self, settings: Settings, report):
        self.settings, self.report = settings, report
        self.thread = None
        self.stop_requested = threading.Event()
        self.lock = threading.Lock()
        self.generation = 0
        self.enabled = True
        self.endpoint = None
        self.setup_endpoint = None
        self.store = None
        self.guardian = None
        self.last_block = None
        self.last_capture_time = 0.0
        self.current_peak = 0.0
        self.monitor_error = None
        self.failure = None
        self.frames_played = 0
        self.started_at = None
        self.applied_generation = -1
        self.device_switches = 0
        self.format_changes = 0
        self.connection_state = "starting"

    @property
    def running(self):
        return (
            self.thread is not None and self.thread.is_alive() and not self.stop_requested.is_set()
        )

    def start(self):
        if self.thread is not None:
            raise RuntimeError("PC音声はすでに開始しています。")
        self.thread = threading.Thread(target=self._run, name="windows-dsp-insert", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_requested.set()
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout=3)
        if self.store is not None:
            self.store.release()
        if self.guardian is not None and self.guardian.stdin is not None:
            self.guardian.stdin.close()

    def set_effect(self, enabled):
        with self.lock:
            self.enabled = bool(enabled)
            self.generation += 1

    def request_settings(self, settings):
        with self.lock:
            self.settings = settings
            self.generation += 1

    def diagnostics(self):
        return {
            "version": "2.5",
            "mode": "windows-default-playback-insert",
            "source_endpoint": self.endpoint.id if self.endpoint else None,
            "destination_endpoint": self.endpoint.id if self.endpoint else None,
            "output_device": self.endpoint.name if self.endpoint else None,
            "sample_rate": self.endpoint.rate if self.endpoint else None,
            "settings": asdict(self.settings),
            "effect_enabled": self.enabled,
            "configuration_applied": self.applied_generation == self.generation,
            "physical_output_verified": False,
            "loopback_usage": "output meter only; no audio is re-rendered",
            "input_signal_present": self.current_peak > 1e-5,
            "current_output_peak": self.current_peak,
            "default_device_switches": self.device_switches,
            "format_changes": self.format_changes,
            "connection_state": self.connection_state,
            "monitor_error": self.monitor_error,
            "failure": self.failure,
        }

    def save_diagnostics(self, path):
        Path(path).write_text(
            json.dumps(self.diagnostics(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _run(self):
        run_session(self)
