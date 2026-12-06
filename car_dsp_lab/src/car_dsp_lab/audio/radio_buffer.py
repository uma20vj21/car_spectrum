"""Bounded PCM jitter buffer; the output callback always fills every sample."""

import threading

import numpy as np


class RadioBuffer:
    def __init__(self, rate=48000, prebuffer=1.5, capacity=8.0):
        self.threshold = round(rate * prebuffer)
        self.capacity = round(rate * capacity)
        if not 0 < self.threshold <= self.capacity:
            raise ValueError("Invalid radio buffer size")
        self.data = np.zeros((self.capacity, 2), np.float32)
        self.condition = threading.Condition()
        self.read_pos = self.write_pos = self.frames = 0
        self.buffering = True
        self.closed = False
        self.underruns = 0
        self.fade_length = max(1, round(rate * 0.005))
        self.fade_remaining = self.fade_length
        self.last = np.zeros(2, np.float32)

    def push(self, data, cancel=None):
        index = 0
        with self.condition:
            while index < len(data):
                if self.closed or (cancel is not None and cancel.is_set()):
                    return False
                space = self.capacity - self.frames
                if not space:
                    self.condition.wait(0.05)
                    continue
                count = min(space, len(data) - index, self.capacity - self.write_pos)
                self.data[self.write_pos:self.write_pos + count] = data[index:index + count]
                self.write_pos = (self.write_pos + count) % self.capacity
                self.frames += count
                index += count
        return True

    def pull(self, out):
        out.fill(0)
        with self.condition:
            if self.closed:
                return
            if self.buffering:
                if self.frames < self.threshold:
                    return
                self.buffering = False
                self.fade_remaining = self.fade_length
            total = min(len(out), self.frames)
            first = min(total, self.capacity - self.read_pos)
            out[:first] = self.data[self.read_pos:self.read_pos + first]
            if first < total:
                out[first:total] = self.data[:total - first]
            self.read_pos = (self.read_pos + total) % self.capacity
            self.frames -= total
            if self.fade_remaining:
                count = min(total, self.fade_remaining)
                start = self.fade_length - self.fade_remaining
                gain = np.arange(start + 1, start + count + 1) / self.fade_length
                out[:count] *= gain[:, None]
                self.fade_remaining -= count
            if total:
                self.last[:] = out[total - 1]
            if total < len(out):
                # Fade the last sample to silence, then refill before resuming.
                count = min(len(out) - total, self.fade_length)
                out[total:total + count] = self.last * np.linspace(1, 0, count)[:, None]
                self.last.fill(0)
                self.buffering = True
                self.underruns += 1
            self.condition.notify_all()

    def state(self):
        with self.condition:
            return {"buffering": self.buffering, "buffer_frames": self.frames,
                    "underruns": self.underruns}

    def close(self):
        with self.condition:
            self.closed = True
            self.frames = 0
            self.condition.notify_all()
