"""Buffered Windows capture -> DSP worker -> WASAPI callback playback.

Loopback and native recording inputs are supported. Playback never waits for
capture or performs convolutions. Endpoint identities prevent loopback feedback.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Callable

import numpy as np

from car_dsp_lab.audio.output_buffer import BufferedOutput
from car_dsp_lab.audio.clock_sync import ClockMatcher
from car_dsp_lab.audio.frame_buffer import FrameRing
from car_dsp_lab.audio.peak_limiter import LookaheadLimiter
from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.common.audio_constants import BLOCK
from car_dsp_lab.processing.crossfade import Crossfade
from car_dsp_lab.processing.streaming_processor import StreamingDSP
from car_dsp_lab.models.sound_presets import Settings


from car_dsp_lab.models.audio_devices import OutputDevice, AudioSource
from car_dsp_lab.audio.playback_devices import _windows, _name


from car_dsp_lab.legacy.capture_worker import capture_loopback
from car_dsp_lab.legacy.capture_session_worker import run_capture_session
from car_dsp_lab.legacy.session_diagnostics import collect_diagnostics
from car_dsp_lab.legacy.dsp_worker import process_blocks


class LiveSession:
    def __init__(
        self,
        source: AudioSource,
        destination: OutputDevice,
        settings: Settings,
        report: Callable[[str, str], None],
    ):
        if source.kind == "loopback" and (
            source.id == destination.endpoint_id or _name(source.name) == _name(destination.name)
        ):
            raise ValueError("取り込み元と再生先には異なるデバイスを選んでください。")
        self.source, self.destination = source, destination
        self.settings, self.report = settings, report
        self.stop_requested = threading.Event()
        self.thread: threading.Thread | None = None
        self.compare = Crossfade(True)
        self.pending: StreamingDSP | None = None
        self.generation = 0
        self.lock = threading.Lock()
        self.raw = FrameRing(TARGET_RATE)
        self.ready = FrameRing(TARGET_RATE)
        self.renderer = BufferedOutput(self.ready, prefill=8192)
        self.clock = ClockMatcher(BLOCK, target=4096 + 8192, control_frames=4096)
        self.limiter = LookaheadLimiter(BLOCK, TARGET_RATE)
        self.last_block: np.ndarray | None = None
        self.frames_played = 0
        self.capture_frames = 0
        self.processed_frames = 0
        self.input_overflows = 0
        self.output_underflows = 0
        self.capture_discontinuities = 0
        self.max_callback_frames = 0
        self.max_process_ms = 0.0
        self.max_capture_gap_ms = 0.0
        self.max_input_peak = 0.0
        self.current_input_peak = 0.0
        self.last_signal_at = None
        self.max_output_peak = 0.0
        self.max_limiter_reduction_db = 0.0
        self.output_latency = None
        self.failure: str | None = None
        self.started_at = None
        self.last_diagnostics: dict | None = None
        self.runtime_versions = {}

    @property
    def running(self):
        return (
            self.thread is not None and self.thread.is_alive() and not self.stop_requested.is_set()
        )

    def start(self):
        _windows()
        if self.thread is not None:
            raise RuntimeError("PC音声モードはすでに開始しています。")
        self.thread = threading.Thread(target=self._run, name="car-dsp-pc-audio", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_requested.set()
        with self.lock:
            self.generation += 1
        if self.thread is not None and threading.current_thread() is not self.thread:
            self.thread.join(timeout=1)

    def set_effect(self, enabled):
        self.compare.set_wet(enabled)

    def request_settings(self, settings):
        """Build IR away from the audio worker; newest completed request wins."""
        with self.lock:
            self.generation += 1
            ticket = self.generation

        def prepare():
            try:
                processor = StreamingDSP(settings)
                with self.lock:
                    if ticket == self.generation and not self.stop_requested.is_set():
                        self.pending = processor
                        self.settings = settings
            except Exception as error:
                self.report("update_error", f"音場の更新に失敗しました: {error}")

        worker = threading.Thread(target=prepare, name="car-dsp-prepare", daemon=True)
        worker.start()
        return worker

    def diagnostics(self):
        return collect_diagnostics(self)

    def save_diagnostics(self, path):
        with open(path, "w", encoding="utf-8") as output:
            json.dump(
                self.last_diagnostics or self.diagnostics(), output, ensure_ascii=False, indent=2
            )

    def _fail(self, error):
        self.failure = str(error)
        self.stop_requested.set()

    def _output_callback(self, outdata, frames, timing, status):
        # Entire buffer is initialized even if any callback operation fails.
        outdata.fill(0)
        try:
            self.max_callback_frames = max(self.max_callback_frames, frames)
            if status and getattr(status, "output_underflow", False):
                self.output_underflows += 1
            if not self.stop_requested.is_set():
                self.renderer.render(outdata)
                self.frames_played += frames
        except Exception as error:
            outdata.fill(0)
            self._fail(error)

    def _accept_capture(self, data):
        if data.ndim != 2 or data.shape[1] != 2 or not np.isfinite(data).all():
            raise RuntimeError("入力をステレオの有限PCM値で取得できませんでした。")
        self.raw.write(data)
        if len(data):
            self.current_input_peak = float(np.max(abs(data)))
            self.max_input_peak = max(self.max_input_peak, self.current_input_peak)
            if self.current_input_peak > 1e-5:
                self.last_signal_at = time.monotonic()
        self.capture_frames += len(data)

    def _input_callback(self, indata, frames, timing, status):
        try:
            if status and getattr(status, "input_overflow", False):
                self.input_overflows += 1
            if not self.stop_requested.is_set():
                self._accept_capture(indata)
        except Exception as error:
            self._fail(error)

    def _capture_loopback(self):
        return capture_loopback(self)

    def _process_loop(self, processor):
        return process_blocks(self, processor)

    def _run(self):
        return run_capture_session(self)
