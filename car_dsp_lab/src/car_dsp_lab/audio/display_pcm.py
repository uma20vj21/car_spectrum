"""Bounded read-only history of PCM already captured by the main audio meter."""

import threading
import time
from collections import deque

import numpy as np


class DisplayPcm:
    """Retain at most 32768 stereo frames without opening another endpoint."""

    def __init__(self):
        """Keep capture writes separate from the display transport thread."""
        self.lock = threading.Lock()
        self.blocks = deque()
        self.count = 0
        self.rate = 48000
        self.updated = 0.0

    def push(self, data, rate):
        """Copy one captured block and reset on a device/format discontinuity."""
        with self.lock:
            if data is None or rate != self.rate:
                self.blocks.clear()
                self.count = 0
                self.updated = 0.0
                self.rate = rate
            if data is None:
                return
            block = np.asarray(data, np.float32)
            if block.ndim != 2 or block.shape[1] != 2 or not np.isfinite(block).all():
                return
            block = block[-32768:].copy()
            self.blocks.append(block)
            self.count += len(block)
            while self.count > 32768 and len(self.blocks) > 1:
                self.count -= len(self.blocks.popleft())
            self.updated = time.monotonic()

    def snapshot(self):
        """Return contiguous native-rate samples for one 4096-frame analysis."""
        with self.lock:
            rate = self.rate
            size = min(32768, max(1, round(4096 * rate / 48000)))
            result = np.zeros((size, 2), np.float32)
            if self.blocks and time.monotonic() - self.updated <= 0.25:
                source = np.concatenate(tuple(self.blocks))[-size:]
                result[-len(source) :] = source
            return result, rate
