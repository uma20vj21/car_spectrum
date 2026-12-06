"""Aquamarine's independent white bubbles and upward red wave lighting."""

import math
from dataclasses import dataclass

import numpy as np

from car_dsp_lab.processing.dpx9000_geometry import WHITE


@dataclass(frozen=True)
class BubbleSize:
    """Geometry, ascending speed and birth frequency for one visible size."""

    radius: float
    speed: float
    columns: tuple[int, ...]
    base_rate: float
    audio_rate: float
    thickness: float


# Each size has its own speed and rate, with ring columns measured on the display.
SMALL = BubbleSize(0.65, 3.33, tuple(range(64)), 2.00, 2.60, 0.0)
MEDIUM = BubbleSize(3.05, 10.0, (5, 12, 21, 27, 30), 0.42, 0.64, 0.57)
LARGE = BubbleSize(7.28, 19.5, (8, 54), 0.25, 0.39, 0.55)
SIZES = (SMALL, MEDIUM, LARGE)


@dataclass
class Bubble:
    """One independently born circle; coordinates use the 64x32 logical grid."""

    x: float
    y: float
    radius: float
    speed: float
    born: float
    thickness: float = 0.6
    stepped: bool = False  # Live particles keep their rim on one emitter phase.


class AquamarineBubbles:
    """Give each size its own birth clock and keep bubbles on upward paths."""

    limit = 64

    def __init__(self, seed=9005):
        """Use a reproducible random stream without any short pose-table loop."""
        self.rng = np.random.default_rng(seed)
        self.yy, self.xx = np.indices((32, 64))
        self.white = WHITE
        self.sites = np.argwhere(self.white)
        self.rims = {}
        for size in (MEDIUM, LARGE):
            bound = math.ceil(size.radius + size.thickness)
            y, x = np.indices((2 * bound + 1, 2 * bound + 1)) - bound
            rim = (abs(np.hypot(x, y) - size.radius) <= size.thickness) & ((x + y) % 2 == 0)
            self.rims[size.radius] = tuple(axis - bound for axis in np.nonzero(rim))
        self.reset()

    def reset(self):
        """Clear the whole visual state for initialisation and explicit resets."""
        self.items = []
        self.elapsed = 0.0
        self.stop_emission()

    def stop_emission(self):
        """Forget input energy and pending births while existing bubbles finish."""
        self.envelope = self.previous = 0.0
        self.credit = [0.0] * len(SIZES)
        self.cooldown = 0.0

    def _add(self, size):
        """Start a bubble below the panel on one of this size's columns."""
        if len(self.items) < self.limit:
            self.items.append(
                Bubble(
                    int(self.rng.choice(size.columns)), 32 + size.radius,
                    size.radius, size.speed, self.elapsed, size.thickness, stepped=True,
                )
            )

    def advance(self, strength, dt, *, active=True):
        """Integrate births and ascent once per display tick, never once per draw."""
        if not math.isfinite(strength) or not math.isfinite(dt):
            raise ValueError("気泡の音量と経過時間は有限の値が必要です。")
        step = max(0.0, min(float(dt), 0.2))
        if step == 0:
            return
        self.elapsed += step
        level = float(np.clip(strength, 0, 1))
        starting = self.previous <= 0.01
        attack = max(0.0, level - self.previous)
        self.previous = level
        tau = 0.035 if level > self.envelope else 0.18
        self.envelope += -math.expm1(-step / tau) * (level - self.envelope)
        for bubble in self.items:
            bubble.y -= bubble.speed * step
        self.items = [bubble for bubble in self.items if bubble.y + bubble.radius >= -1]
        self.cooldown = max(0.0, self.cooldown - step)
        if not active or level <= 0.01:
            self.stop_emission()
            return
        amount = math.sqrt(self.envelope)
        for index, size in enumerate(SIZES):
            self.credit[index] += step * (size.base_rate + size.audio_rate * amount)
        if attack > 0.12 and self.cooldown <= 0:
            ring = 2 if level >= 0.50 else 1
            # Start a rim when audio arrives, and advance the next rim a little
            # on later transients.
            self.credit[ring] += 1 if starting else 0.12
            self.cooldown = 0.35
        for index, size in enumerate(SIZES):
            if self.credit[index] >= 1:
                self._add(size)
                self.credit[index] %= 1

    def _draw_stepped(self, result, bubble):
        """Move a complete rim by two rows while preserving emitter parity."""
        x = int(bubble.x)
        parity = x % 2
        y = 2 * math.floor((bubble.y - parity + 1) / 2) + parity
        if bubble.radius < 1:
            if 0 <= y < 32:
                result[y, x] = 1
            return
        dy, dx = self.rims[bubble.radius]
        rows, cols = y + dy, x + dx
        inside = (rows >= 0) & (rows < 32) & (cols >= 0) & (cols < 64)
        result[rows[inside], cols[inside]] = 1

    def render(self):
        """Combine independently clipped white dots and hollow rims."""
        result = np.zeros((32, 64), np.float32)
        for bubble in self.items:
            if bubble.stepped:
                self._draw_stepped(result, bubble)
                continue
            if bubble.radius < 1:
                if 0 <= bubble.y < 32:
                    index = np.argmin(
                        (self.sites[:, 0] - bubble.y) ** 2 + (self.sites[:, 1] - bubble.x) ** 2
                    )
                    y, x = self.sites[index]
                    result[y, x] = 1
                continue
            distance = np.abs(np.hypot(self.xx - bubble.x, self.yy - bubble.y) - bubble.radius)
            result[(distance <= bubble.thickness) & self.white] = 1
        return result


# Each populated row contains a red emitter's column on the standing wave.
_LEFT_COLUMNS = (
    9, 8, 9, -1, 9, -1, 9, 8, 7, -1, 7, 8, 9, 10, -1, 10,
    -1, 10, 9, 8, 7, -1, 7, 8, 9, 10, -1, 10, -1, 10, 9, -1,
)
_CENTRE_COLUMNS = (
    33, -1, 33, -1, 33, 34, -1, 34, -1, 34, -1, 34, 33, 34, 33, -1,
    33, 34, -1, 34, -1, 34, 33, 32, -1, 32, -1, 32, -1, 32, 33, -1,
)


class AquamarineWaves:
    """Illuminate a moving window along each of three fixed red waves."""

    def __init__(self):
        """Precalculate arrival times from bottom to top on each lane."""
        right_columns = tuple(64 - col if col >= 0 else -1 for col in _LEFT_COLUMNS)
        self.lanes = (
            self._lane(_LEFT_COLUMNS, 0.0933, 6.66, 4.00, 7.6333),
            self._lane(right_columns, 0.3033, 6.34, 3.95, 9.6),
            self._lane(_CENTRE_COLUMNS, 4.9133, 6.66, 3.25, 9.6),
        )

    @staticmethod
    def _lane(columns, start, emitters_per_second, hold, repeat):
        """Store each emitter's coordinates and duration per passage."""
        points = np.asarray(columns)
        rows = np.flatnonzero(points >= 0)[::-1]
        delay = np.arange(len(rows)) / emitters_per_second
        return rows, points[rows], delay, start, hold, repeat

    def at(self, seconds, bit):
        """Show the part of each wave that has entered and has yet to leave."""
        result = np.zeros(WHITE.shape, np.float32)
        if bit == 1:
            for rows, cols, delay, start, hold, repeat in self.lanes:
                if seconds < start:
                    continue
                age = (seconds - start) % repeat - delay
                visible = (age >= 0) & (age < hold)
                result[rows[visible], cols[visible]] = 1
        return result
