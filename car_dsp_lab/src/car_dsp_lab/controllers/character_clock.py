"""Decorative animation time survives sound-source changes and freezes on display pause."""

import time


class CharacterClock:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.origin = clock()
        self.stopped = None
        self.excluded = 0.0

    @property
    def elapsed(self):
        now = self.stopped if self.stopped is not None else self.clock()
        return max(0.0, now - self.origin - self.excluded)

    def pause(self, paused):
        if paused and self.stopped is None:
            self.stopped = self.clock()
        elif not paused and self.stopped is not None:
            self.excluded += max(0.0, self.clock() - self.stopped)
            self.stopped = None
