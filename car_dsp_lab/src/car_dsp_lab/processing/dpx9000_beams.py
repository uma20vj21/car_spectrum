"""Emit measured Circle Beams arcs from independent audio attacks."""

import math
from typing import NamedTuple

import numpy as np

from car_dsp_lab.processing.dpx9000_geometry import WHITE

# Atlas bands in frequency order: top left, top right, bottom left, bottom right.
_ATTACK = (0.14, 0.12, 0.11, 0.075)
_CORNER_DELAY = (0.0, 0.032, 0.064, 0.096)
_ENTRY_SECONDS = 1.15  # Other accents can join while the outer rings are visible.
_REST_SECONDS = 0.82  # Give the last group time to clear before continuing loud music.
_NOTE_GAP = 0.20  # A real pause rearms even if a previous ring is still visible.
_COINCIDENCE = 0.07  # Treat neighbouring FFT onsets as parts of the same accent.
_MIN_INTERVAL = 0.80
_EMPTY = np.zeros(WHITE.shape, dtype=np.float32)
_EMPTY.flags.writeable = False
_EPSILON = 1e-9


class Arc(NamedTuple):
    """One audible attack's travel time through a single corner's dot poses."""

    start: float
    rate: float
    end: float


class CircleBeams:
    """Follow four bands independently and let dispatched arcs finish inward."""

    def __init__(self, tracks):
        """Keep only the measured poses and the state of the four sound detectors."""
        if len(tracks) != len(_ATTACK) or any(
            dots.frames.shape[1:] != WHITE.shape
            or (dots.frames & 1).any()
            or dots.frames[:, ~WHITE].any()
            or not dots.frames[0].any()
            for dots in tracks
        ):
            raise ValueError("Circle Beamsの白い点灯表が不正です。")
        self._tracks = tracks
        self._arcs = [[] for _ in tracks]
        self._enabled = True
        self._time = 0.0
        self._levels = np.zeros(len(tracks))
        self._background = np.zeros_like(self._levels)
        self._above = np.zeros(len(tracks), dtype=bool)
        self._used = np.zeros(len(tracks), dtype=bool)
        self._onsets = np.full(len(tracks), -math.inf)
        self._strength = np.zeros_like(self._levels)
        self._next_attack = np.zeros_like(self._levels)
        self._quiet = 0.0
        self._opened = self._last_end = -math.inf

    def _rearm(self):
        """Let the next note start a new passage while any small rings finish."""
        self._used.fill(False)
        self._onsets.fill(-math.inf)
        self._next_attack.fill(self._time)
        self._opened = self._last_end = -math.inf

    def select(self, enabled):
        """Disarm hidden arcs and sample the current sound once on entry."""
        if enabled == self._enabled:
            return
        self._enabled = enabled
        for arcs in self._arcs:
            arcs.clear()
        if enabled:
            self._background.fill(0)
            self._above.fill(False)
            self._quiet = 0.0
            self._rearm()
            self._detect(0.0)

    def advance(self, bands, dt):
        """Read the latest levels and age the circles even when input falls silent."""
        self._levels[:] = bands
        if not self._enabled:
            return
        self._time += dt
        for arcs in self._arcs:
            arcs[:] = [arc for arc in arcs if arc.end > self._time]
        self._quiet = self._quiet + dt if self._levels.max() < 0.08 else 0.0
        if self._quiet >= _NOTE_GAP and self._used.any():
            self._rearm()
        self._detect(dt)

    def _detect(self, dt):
        """Rearm after a band's attack settles and emit only on a new rise."""
        rise = self._levels - self._background
        # Recent sound provides a floor for each band. Let it fall quickly so
        # a new hit can follow a short rest without waiting for the whole arc.
        mix = np.where(rise >= 0, -math.expm1(-dt / 0.20), -math.expm1(-dt / 0.10))
        self._background += mix * rise
        above = (self._levels >= 0.09) & (rise >= np.where(self._above, 0.045, _ATTACK))
        attacks = above & ~self._above
        self._above = above
        if not attacks.any():
            return
        self._onsets[attacks] = self._time
        self._strength[attacks] = rise[attacks]
        recent = (self._time - self._onsets <= _COINCIDENCE + _EPSILON) & (self._strength >= 0.14)
        chord = recent.sum() >= 2
        candidates = attacks | recent if chord else attacks
        if self._time >= self._last_end + _REST_SECONDS and (
            not self._used.any() or self._strength[candidates].max() >= 0.14
        ):
            self._opened = self._last_end = self._time
            self._used.fill(False)

        # Once the fronts turn inward, a new, prominent band can still join.
        # Ordinary fluctuations in bands already playing allow the picture to close.
        entering = self._time - self._opened <= _ENTRY_SECONDS + _EPSILON
        candidates &= entering | (~self._used & attacks & (rise > 0.34))
        candidates &= ~self._used | chord | (self._strength >= 0.34)
        candidates &= self._onsets + _EPSILON >= self._next_attack
        for corner in np.flatnonzero(candidates):
            self._emit(int(corner))

    def _emit(self, corner):
        """Start the measured concentric rings and keep a preceding small ring at the focus."""
        arcs = self._arcs[corner]
        arcs[:] = [arc for arc in arcs[-1:] if arc.end - self._time <= 0.22 * (arc.end - arc.start)]
        rate = 0.95 + 0.16 * min(1.0, self._strength[corner] / 0.65)
        onset = self._onsets[corner]
        start = onset + _CORNER_DELAY[corner]
        travel = self._tracks[corner].duration / rate
        arcs.append(Arc(start, rate, start + travel))
        self._last_end = max(self._last_end, start + travel)
        self._used[corner] = True
        self._next_attack[corner] = onset + _MIN_INTERVAL

    def render(self):
        """Combine the currently visible arcs on the shared white lattice."""
        if not any(self._arcs):
            return _EMPTY
        mask = np.zeros(WHITE.shape, dtype=np.uint8)
        for dots, arcs in zip(self._tracks, self._arcs, strict=True):
            for arc in arcs:
                age = self._time - arc.start
                if age >= -_EPSILON:
                    mask |= dots.at(age * arc.rate, loop=False)
        return (mask == 2).astype(np.float32)
