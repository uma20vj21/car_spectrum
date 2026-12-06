"""Interpolate observed graphic boundaries on the factory 64 by 32 lattice."""

from collections import OrderedDict

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist


class HeartFlashMotion:
    """Hold each heart pose, with a clean start after the enlargement."""

    def __init__(self, sequence, first, right=None):
        """Keep the initial poses and both recurring paths on their own clocks."""
        self.sequence = sequence
        self.first = first
        self.right = right
        self.right_rise = None
        if right is not None:
            visible = np.any(right.frames, axis=(1, 2))
            starts = np.flatnonzero(visible & ~np.roll(visible, 1))
            if len(starts):
                self.right_rise = starts[0] / right.fps

    def next_right_in(self, seconds):
        """Return the remaining animation seconds before the next right-hand heart."""
        if self.right_rise is None:
            return None
        gap = (self.right_rise - seconds) % self.right.duration
        return gap if gap > 1e-7 else self.right.duration

    def at(self, seconds, bit):
        """Combine the normal poses with the heart rising from the right edge."""
        held = seconds + 1e-8 < self.first.duration
        cells = self.first.at(seconds, loop=False) if held else self.sequence.at(seconds)
        if self.right is not None:
            cells = cells | self.right.at(seconds)
        return ((cells & bit) > 0).astype(np.float32)


class HeldMotion:
    """Hold the complete dot pose for abrupt row cuts and flash changes."""

    def __init__(self, sequence):
        """Use the sequence's native cadence on any rendering clock."""
        self.sequence = sequence

    def at(self, seconds, bit):
        """Read either colour directly from the current complete pose."""
        return ((self.sequence.at(seconds) & bit) > 0).astype(np.float32)


class BoundaryMotion:
    """Move distinct cores between observed poses without a distance crossfade.

    Signed-distance blending erased one-dot contours and thickened filled
    shapes. Match only changed, nearby points and assign each to its own physical
    emitter. Counts stay between the two observed poses; intentional blank
    frames and hard cuts remain held. This is an app-side 60Hz approximation.
    """

    def __init__(self, sequence):
        """Cache short-range correspondences, never enlarged movie frames."""
        self.sequence = sequence
        self.pairs = OrderedDict()
        yy, xx = np.indices((32, 64))
        self.white = (xx + yy) % 2 == 0

    def at(self, seconds, bit):
        """Advect either colour; preserve thin curves, filled faces and flash edges."""
        position = max(0.0, float(seconds)) * self.sequence.fps + 1e-7
        index = int(position) % len(self.sequence.frames)
        amount = position - int(position)
        a = (self.sequence.frames[index] & bit) > 0
        b = (self.sequence.frames[(index + 1) % len(self.sequence.frames)] & bit) > 0
        if amount < 1e-6 or not a.any() or not b.any():
            return a.astype(np.float32)
        # A hard cut (e.g. a newly spawned heart) must not morph the whole
        # display into a false intermediate picture.
        if np.count_nonzero(a ^ b) > max(60, np.count_nonzero(a | b) * 0.7):
            return a.astype(np.float32)
        key = index, bit
        if key not in self.pairs:
            pa, pb = np.argwhere(a & ~b), np.argwhere(b & ~a)
            distance = cdist(pa, pb, metric="sqeuclidean")
            # A unique correspondence prevents two directions of a morph
            # from doubling a thin ring's dots and flashing every other frame.
            ia, ib = linear_sum_assignment(np.minimum(distance, 1000))
            close = distance[ia, ib] <= 16
            ia, ib = ia[close], ib[close]
            old = np.delete(pa, ia, axis=0)
            new = np.delete(pb, ib, axis=0)
            self.pairs[key] = a & b, pa[ia], pb[ib], old, new
            if len(self.pairs) > 8:
                self.pairs.popitem(last=False)
        self.pairs.move_to_end(key)
        common, pa, pb, old, new = self.pairs[key]
        result = common.astype(np.float32)
        retained = old if amount < 0.5 else new
        result[retained[:, 0], retained[:, 1]] = 1
        points = (1 - amount) * pa + amount * pb
        # Distinct physical emitters prevent rounded neighbours from merging
        # into one dot and leaving a hole in a moving curve.
        lattice = self.white if bit == 2 else ~self.white
        free = np.argwhere(lattice & (result == 0))
        cost = cdist(points, free, metric="sqeuclidean")
        rows, columns = linear_sum_assignment(cost)
        chosen = free[columns]
        if len(rows) and cost[rows, columns].max() > 4.01:
            return a.astype(np.float32)
        result[chosen[:, 0], chosen[:, 1]] = 1
        return result


class ContourMotion(BoundaryMotion):
    """Play Driving's road and rings, keeping the last road and the car in silence."""

    def __init__(self, sequence):
        """Find the stationary white car in the recorded poses and prepare the first road."""
        super().__init__(sequence)
        fixed = np.bitwise_and.reduce(sequence.frames, axis=0)
        self.car = ((fixed & 2) != 0).astype(np.float32)
        self.road = self.at(0.0, 1)
        self.position = 0.0
        self.last_clock = 0.0
        self.playing = False

    def pause(self):
        """Keep the last displayed pose and discard time spent away or in silence."""
        self.playing = False
        self.last_clock = None

    def render(self, clock, strength):
        """Resume on the held road, then follow the elapsed time including beat sync."""
        if strength < 0.002 or (not self.playing and strength <= 0.01):
            self.pause()
            return self.road, self.car
        if self.last_clock is not None and clock > self.last_clock:
            self.position += clock - self.last_clock
            self.road = self.at(self.position, 1)
        self.playing = True
        self.last_clock = clock
        return self.road, self.at(self.position, 2)


class BubbleMotion:
    """Move measured rings by centre/radius, retaining residual interior artwork."""

    def __init__(self, sequence, residual, circles):
        """Keep source-fitted circles and the unfitted small bubble seeds separate."""
        self.sequence = sequence
        self.residual = BoundaryMotion(residual)
        self.circles = circles
        self.yy, self.xx = np.indices((32, 64))
        self.sites = (self.xx + self.yy) % 2 == 0

    def at(self, seconds, bit=2):
        """Interpolate matching circles without crossfading or filling their holes."""
        position = max(0.0, float(seconds)) * self.sequence.fps + 1e-7
        index = int(position) % len(self.circles)
        amount = position - int(position)
        result = self.residual.at(seconds, bit)
        if bit != 2:
            return result
        next_circles = list(self.circles[(index + 1) % len(self.circles)])
        for circle in self.circles[index]:
            c = np.asarray(circle, float)
            if next_circles:
                distances = [
                    np.linalg.norm(np.asarray(other)[:3] - c[:3]) for other in next_circles
                ]
                match = int(np.argmin(distances))
                if distances[match] < 3:
                    c = (1 - amount) * c + amount * np.asarray(next_circles.pop(match))
            cx, cy, radius, thickness = c
            outline = np.abs(np.hypot(self.xx - cx, self.yy - cy) - radius) <= thickness
            result[outline & self.sites] = 1
        return result
