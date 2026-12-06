"""Bounded PCM history and read-only Windows playback input for the reference view."""

import threading
import time

import numpy as np


class PlaybackHistory:
    """One capture writer, one display reader; no audio or filesystem output."""

    def __init__(self, rate=48000, *, clock=time.monotonic):
        self.rate, self.clock = rate, clock
        # Up to five seconds of display delay plus the largest supported FFT window.
        self.data = np.zeros((rate * 5 + 32768, 2), np.float32)
        self.lock = threading.Lock()
        self.written = self.count = 0
        self.updated = None

    def clear(self):
        with self.lock:
            self.written = self.count = 0
            self.updated = None

    def push(self, data):
        if data is None:
            self.clear()
            return
        block = np.asarray(data, dtype=np.float32)
        if block.ndim != 2 or block.shape[1] != 2 or not np.isfinite(block).all():
            self.clear()
            raise ValueError("内部音声のステレオPCMデータが不正です。")
        if not len(block):
            return
        with self.lock:
            block = block[-len(self.data) :]
            start = self.written % len(self.data)
            first = min(len(block), len(self.data) - start)
            self.data[start : start + first] = block[:first]
            self.data[: len(block) - first] = block[first:]
            self.written += len(block)
            self.count = min(self.count + len(block), len(self.data))
            self.updated = self.clock()

    def window(self, size, delay_ms=0):
        if not 1 <= size <= 32768 or not 0 <= delay_ms <= 5000:
            raise ValueError("内部音声の解析サイズまたは表示遅延が範囲外です。")
        out = np.zeros((size, 2), np.float32)
        with self.lock:
            # A disconnected/stalled source must never leave a frozen spectrum onscreen.
            if self.updated is None or self.clock() - self.updated > 0.25:
                return out
            end = self.written - round(self.rate * delay_ms / 1000)
            positions = np.arange(end - size, end)
            valid = (positions >= self.written - self.count) & (positions < self.written)
            out[valid] = self.data[positions[valid] % len(self.data)]
        return out


class ReferenceInput:
    """Reuse the app's WASAPI meter with contiguous, fixed-rate display history."""

    def __init__(self, *, monitor_factory=None, clock=time.monotonic):
        from car_dsp_lab.windows.spectrum_monitor import SpectrumMonitor

        self.history = PlaybackHistory(clock=clock)
        self.enabled = threading.Event()
        factory = monitor_factory or SpectrumMonitor
        self.monitor = factory(on_block=self._accept, capture_rate=self.history.rate)
        self.monitor.paused.set()
        self.started = False

    def _accept(self, block):
        if block is None or self.enabled.is_set():
            self.history.push(block)

    def start(self):
        self.history.clear()
        self.enabled.set()
        self.monitor.paused.clear()
        if not self.started:
            self.monitor.start()
            self.started = True

    def stop(self):
        self.enabled.clear()
        self.monitor.paused.set()
        self.history.clear()

    def window(self, size, delay_ms=0):
        return self.history.window(size, delay_ms)

    @property
    def status(self):
        if self.monitor.monitor_error:
            return f"内部音声を待機中: {self.monitor.monitor_error}"
        endpoint = self.monitor.endpoint
        if endpoint is None:
            return "Windowsの既定出力に接続しています…"
        return f"PC音声: {endpoint.name} / Windowsで再生中の音に反応"

    def close(self):
        self.stop()
        self.monitor.stop()
