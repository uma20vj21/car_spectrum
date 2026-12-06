"""Estimate a beat clock from the display's existing five audio bands."""

from collections import deque
from math import exp
from statistics import median

import numpy as np

_ONSET_WEIGHTS = np.array((0.46, 0.36, 0.10, 0.05, 0.03))
_MIN_PERIOD = 60 / 195
_MAX_PERIOD = 60 / 56


class BeatClock:
    """Track repeated audio onsets and gently retime a display animation."""

    def __init__(self):
        """Begin with no known tempo or phase."""
        self.reset()

    def reset(self):
        """Forget pending and accepted onsets after a gap or input change."""
        self.seconds = 0.0
        self.levels = None
        self.previous_flux = self.older_flux = self.floor = 0.0
        self.previous_time = 0.0
        self.quiet_s = 0.0
        self.onsets = deque(maxlen=9)
        self.period = 0.0
        self.anchor = 0.0

    @property
    def bpm(self):
        """Return the estimated beats per minute while the beat is reliable."""
        return 60 / self.period if self.period else None

    def advance(self, dt, levels, *, audible):
        """Find peaks of positive band changes and keep only a steady beat."""
        self.quiet_s = 0.0 if audible else self.quiet_s + dt
        if levels is None or self.quiet_s >= 1.3 or dt > 0.3:
            if self.levels is not None:
                self.reset()
            if levels is None or not audible:
                return
        self.seconds += dt
        if self.levels is None:
            self.levels = np.asarray(levels, dtype=float).copy()
            return
        if dt <= 0:
            return
        flux = float(np.maximum(0, levels - self.levels) @ _ONSET_WEIGHTS)
        self.levels[:] = levels
        threshold = max(0.022, 2.5 * self.floor)
        if self.previous_flux > threshold and self.previous_flux >= self.older_flux and flux < self.previous_flux:
            self._record(self.previous_time)
        self.floor += min(1, dt / 0.45) * (flux - self.floor)
        self.older_flux, self.previous_flux = self.previous_flux, flux
        self.previous_time = self.seconds
        if self.period and self.seconds - self.anchor > 2.5 * self.period:
            self.period = 0.0

    def _record(self, at):
        """Reject duplicate hits and estimate a period supported by recent intervals."""
        if self.onsets and at - self.onsets[-1] < 0.24:
            return
        self.onsets.append(at)
        if self.period:
            steps = round((at - self.anchor) / self.period)
            if steps > 0 and abs(at - self.anchor - steps * self.period) <= 0.075:
                self.anchor = at
        if len(self.onsets) < 4:
            return
        intervals = np.diff(self.onsets)
        intervals = intervals[-6:]
        if intervals[-1] > 2 * _MAX_PERIOD:
            return
        candidate = median(intervals)
        if not _MIN_PERIOD <= candidate <= _MAX_PERIOD:
            return
        error = max(0.045, candidate * 0.11)
        matches = intervals[np.abs(intervals - candidate) <= error]
        if len(matches) < max(3, len(intervals) - 1) or abs(intervals[-1] - candidate) > error:
            return
        candidate = float(np.median(matches))
        self.period = (
            0.7 * self.period + 0.3 * candidate
            if abs(self.period - candidate) <= error else candidate
        )
        self.anchor = at

    def step(self, dt, *, event_in=None, accent=0.0):
        """Return animation time for one frame, with optional onset or speed accents."""
        if dt <= 0 or not self.period:
            return dt
        rate = min(1.65, max(0.60, 0.5 / self.period))
        phase = (self.seconds - self.anchor) % self.period
        if event_in is not None:
            # Below a beat from a visible entrance, steer toward the nearest beat.
            due = event_in / rate
            if 0 < due < self.period:
                nearest = round((phase + due) / self.period) * self.period - phase
                rate *= min(1.32, max(0.70, due / max(dt, nearest)))
        if accent:
            # Ease down between beats so the accent changes timing, not brightness.
            rate *= 1 + accent * (exp(-phase / (self.period * 0.19)) - 0.19)
        return dt * rate
