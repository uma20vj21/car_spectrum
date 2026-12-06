"""Official still examples and separate software approximations of the nine motion modes."""

import numpy as np

from car_dsp_lab.models.dpx910 import MODES


class ManualExampleProvider:
    def __init__(self, profile):
        self.profile = profile

    def frame(self, mode):
        return self.profile.examples[MODES[mode]].copy()


class ObservedVideoProvider:
    fps, count = 10, 60

    def index(self, elapsed):
        return int(max(0, elapsed) * self.fps) % self.count


class ProceduralAnalyzerProvider:
    def __init__(self, profile):
        self.profile = profile
        self.peaks = np.zeros(18)
        self.hold = np.zeros(18)
        self.previous = np.zeros(18)
        self.blocks = []
        self.fraction = 0.0

    def frame(self, mode, levels, dt, now, eq_levels):
        dt = min(0.1, max(0, dt))
        heights = np.repeat(np.clip(levels, 0, 1), 2) * 26
        rising = heights > self.peaks
        self.hold = np.where(
            rising, self.profile.approx["peak_hold_s"], np.maximum(0, self.hold - dt)
        )
        self.peaks = np.maximum(
            heights,
            self.peaks
            - np.where(self.hold > 0, 0, dt * self.profile.approx["peak_fall_rows_per_s"]),
        )
        result = np.zeros((26, 18), float)

        def segment(col, lo, hi, level=1):
            lo, hi = sorted((round(lo), round(hi)))
            lo, hi = max(0, lo), min(26, hi)
            if hi > lo:
                result[lo:hi, col] = level

        if mode == 9:
            mapping = self.profile.approx["eq_row_mapping"]
            for group, level in enumerate(eq_levels):
                result[mapping[level + 6], group * 2 : group * 2 + 2] = 1
        else:
            for col, height in enumerate(heights):
                n = round(height)
                if mode in (0, 2):
                    segment(col, 26 - n, 26)
                    if mode == 0 and self.peaks[col] > 0.5:
                        peak = max(0, 25 - round(self.peaks[col]))
                        segment(col, peak, peak + 1)
                elif mode == 1:
                    head = max(0, 26 - n)
                    segment(col, head, min(26, head + min(5, n)))
                elif mode == 3:
                    travel = (now * (0.65 + col * 0.006)) % 1
                    length = min(15, n)
                    top = 26 - length - travel * max(0, 26 - length)
                    if n:
                        segment(col, top, top + length)
                elif mode == 4:
                    segment(col, 0, n)
                elif mode == 5:
                    if col < 9:
                        segment(col, 26 - n, 26)
                    else:
                        segment(col, 0, n)
                elif mode == 6:
                    amount = round(n * 0.5)
                    segment(col, 0, amount)
                    segment(col, 26 - amount, 26)
                    if n >= 23:
                        segment(col, 0, 26)
                elif mode == 7:
                    if n:
                        y = (now * (8 + col % 3) + col * 2) % 26
                        segment(col, y, min(26, y + 2))
                        segment(col, 26 - min(n, 6), 26)
                elif mode == 8:
                    center = 13 + np.sin(now * 2 + col // 2 * 0.6) * min(8, n * 0.25)
                    length = min(14, n)
                    segment(col, center - length / 2, center + length / 2)
            if mode == 2:
                for col, height in enumerate(heights):
                    if height - self.previous[col] > 2.5:
                        self.blocks.append([col, max(0, 24 - height), 2.0])
                for block in self.blocks:
                    block[1] += dt * 7
                    block[2] -= dt
                    if block[1] < 26 and block[2] > 0:
                        segment(block[0], block[1], block[1] + 2)
                self.blocks = [b for b in self.blocks if b[1] < 26 and b[2] > 0][-72:]
        self.previous = heights
        return result
