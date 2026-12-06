"""Realtime 60Hz–16kHz white heights and 23 separate rightward red strokes.

Source gaps are part of the artwork. No peak hold, line completion or forced
floor illumination is applied to the Dragon white component.
"""

import json
import math
from pathlib import Path

import numpy as np

from car_dsp_lab.processing.dpx9000_geometry import WHITE, YY


class DragonFlow:
    """Read current spectral values and move a sparse, measured stroke layout."""

    red_height_rows = 18  # Nine same-colour emitters per unclipped column.
    white_height_rows = 3

    def __init__(self):
        """Load the stroke coordinates and keep only current sound and passage age."""
        path = Path(__file__).resolve().parents[1] / "assets/dpx9000/dragon_columns.json"
        art = json.loads(path.read_text(encoding="utf-8"))
        starts = np.asarray(art["starts"])
        if (art.get("version") != 2 or art.get("count") != 23
                or art.get("height") != 18 or art.get("width") != 1
                or art.get("pitch_reference") != 2
                or starts.shape != (23,) or starts.dtype.kind not in "iu"
                or starts[0] != 0 or not 59 <= starts[-1] <= 72
                or art.get("span") != starts[-1] + 1
                or not 28 <= art.get("speed_columns_s", 0) <= 32
                or not 108 <= art.get("period_columns", 0) <= 124
                or not np.isin(np.diff(starts), (2, 3, 4)).all()):
            raise ValueError("Dragonの23列の点灯表が不正です。")
        self.starts = starts.astype(int)
        self.stroke_width = 1
        # Pitch is the distance between centres, not the emitter's width.
        self.pitch_reference = 2
        self.passage_columns = art["span"]
        self.speed = float(art["speed_columns_s"])
        self.passage_period = float(art["period_columns"]) / self.speed
        self.columns = np.arange(64)
        self.level = np.zeros(64)
        self.current = np.zeros(64)
        self.strength = 0.0
        self.elapsed = 0.0
        self.next_birth = 0.0
        self.heads = []
        self.white_visible = False
        self.enabled = True

    def select(self, enabled):
        """Discard the old passage on a mode change; use current sound on return."""
        if enabled == self.enabled:
            return
        self.enabled = enabled
        self.heads.clear()
        self.elapsed = self.next_birth = 0.0
        if enabled:
            self.level = self.current.copy()
            self.white_visible = self.strength > 0.01
            if self.white_visible:
                self.heads.append(0.0)
                self.next_birth = self.passage_period
        else:
            self.level.fill(0)
            self.white_visible = False

    def advance(self, targets, bands, dt, *, surface=None):
        """Use current FFT columns for white, and a separate transport for red.

        Display gain has already been applied before the shared FFT. The four
        broad bands remain an accepted input for existing callers, but do not
        replace the fixed horizontal frequency coordinates of the white line.
        """
        target = np.asarray(targets, float)
        bands = np.asarray(bands, float)
        if (target.shape != (11,) or bands.shape != (4,)
                or not np.isfinite(target).all() or not np.isfinite(bands).all()
                or not math.isfinite(dt) or dt < 0):
            raise ValueError("Dragonの音入力が不正です。")
        if surface is None:
            values = np.interp(self.columns, np.linspace(0, 63, 11), target)
        else:
            values = np.asarray(surface, float)
            if values.shape != (64,) or not np.isfinite(values).all():
                raise ValueError("Dragonの白い輪郭には有限の64列が必要です。")
        self.current = np.clip(values, 0, 1)
        self.strength = max(float(target.max(initial=0)), float(self.current.max(initial=0)))
        # The caller supplies the latest FFT surface, not the smoothed surface
        # or peak memory used by other modes. Falling sound changes this frame.
        self.level = self.current.copy()
        self.white_visible = self.strength > 0.01
        if not self.enabled:
            return
        previous_time = self.elapsed
        self.elapsed += float(dt)
        self.heads = [head + self.speed * dt for head in self.heads
                      if head + self.speed * dt < 64 + self.passage_columns - 1]
        if self.strength > 0.01:
            # Returning sound starts one current passage, rather than replaying
            # all the births missed during a silent interval.
            self.next_birth = max(self.next_birth, previous_time)
            while self.next_birth <= self.elapsed + 1e-9:
                head = self.speed * (self.elapsed - self.next_birth)
                if head < 64 + self.passage_columns - 1:
                    self.heads.append(head)
                self.next_birth += self.passage_period

    def upper_edge(self):
        """Quantise current heights independently; retain gaps and glass clipping."""
        return np.rint(33 - 28 * np.clip(self.level, 0, 1) ** 0.85).astype(int)

    def stroke_positions(self):
        """Return native left edges without expanding the spaces between strokes."""
        return [math.floor(head + 1e-8) - self.passage_columns + 1 + int(start)
                for head in self.heads for start in self.starts]

    def red_columns(self):
        """Expose single-emitter strokes and retain the dark gaps between them."""
        visible = np.zeros(64, bool)
        for left in self.stroke_positions():
            visible[max(0, left):min(64, max(0, left + self.stroke_width))] = True
        return visible

    def render(self, bit):
        """Draw three-row white and user-approved single-column red strokes."""
        if not self.enabled:
            return np.zeros((32, 64), np.float32)
        edge = self.upper_edge()
        top = edge[None, :]
        if bit == 2:
            mask = (YY >= top) & (YY < top + self.white_height_rows) & WHITE
            return (mask & self.white_visible).astype(np.float32)
        mask = np.zeros((32, 64), bool)
        for left in self.stroke_positions():
            x0, x1 = max(0, left), min(64, left + self.stroke_width)
            if x1 <= x0:
                continue
            lower = int(edge[min(63, max(0, left + self.stroke_width // 2))])
            y0, y1 = max(0, lower - self.red_height_rows), min(32, lower)
            if y1 > y0:
                mask[y0:y1, x0:x1] = True
        return (mask & ~WHITE).astype(np.float32)
