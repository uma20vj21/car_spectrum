"""Bounded stereo FIFO."""

import numpy as np


class FrameRing:
    """Single producer/single consumer FIFO. Publish counters after each copy.

    The writer never overwrites unread samples, so the output callback needs
    no mutex and cannot block behind DSP work. Each role must have one owner.
    """

    def __init__(self, capacity: int):
        self.data = np.zeros((capacity, 2), np.float32)
        self.capacity = capacity
        self.written = 0
        self.read = 0
        self.dropped = 0

    @property
    def available(self):
        return self.written - self.read

    @property
    def free(self):
        return self.capacity - self.available

    def write(self, source):
        count = min(len(source), self.free)
        begin = self.written % self.capacity
        first = min(count, self.capacity - begin)
        self.data[begin : begin + first] = source[:first]
        self.data[: count - first] = source[first:count]
        self.written += count
        self.dropped += len(source) - count
        return count

    def peek(self, destination):
        count = min(len(destination), self.available)
        begin = self.read % self.capacity
        first = min(count, self.capacity - begin)
        destination[:first] = self.data[begin : begin + first]
        destination[first:count] = self.data[: count - first]
        return count

    def take(self, destination):
        count = self.peek(destination)
        self.read += count
        return count
