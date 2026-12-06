"""Play Illusion's tiled red patterns and white flashes on one stage clock."""

import json
import math
from bisect import bisect_right

import numpy as np

from car_dsp_lab.processing.dpx9000_geometry import WHITE


class IllusionMotion:
    """Hold each pattern until the next stage, with neither blend nor extra dots."""

    def __init__(self, path, red_frames, white_frames):
        """Build the red and white 64 by 32 masks once from their small tiles."""
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != 1 or len(data["red_stages"]) != 16:
            raise ValueError("イリュージョン演出の形式が不正です。")
        self.step_s = data["step_ms"] / 1000
        if not math.isfinite(self.step_s) or self.step_s <= 0:
            raise ValueError("イリュージョン演出の間隔が不正です。")
        self.red = tuple(self._mask(stage, red_frames, 1) for stage in data["red_stages"])
        self.empty = np.zeros(WHITE.shape, np.float32)
        self.empty.flags.writeable = False
        stages = len(self.red) * 2
        self.white = [self.empty] * stages
        self.duration = stages * self.step_s
        flash_stages = tuple(stage["stage"] for stage in data["white_flashes"])
        if not flash_stages or tuple(sorted(set(flash_stages))) != flash_stages or not (
            0 <= flash_stages[0] <= flash_stages[-1] < stages
        ):
            raise ValueError("イリュージョンの白点灯の順序が不正です。")
        self.flash_times = tuple(stage * self.step_s for stage in flash_stages)
        for stage in data["white_flashes"]:
            self.white[stage["stage"]] = self._mask(stage, white_frames, 2)

    @staticmethod
    def _mask(stage, frames, bit):
        """Expand a repeated motif, or use the existing shape for this stage."""
        if "pose" in stage:
            if not 0 <= stage["pose"] < len(frames):
                raise ValueError("イリュージョンの元の演出番号が不正です。")
            mask = frames[stage["pose"]] & bit != 0
        else:
            rows = stage["tile"]
            if not rows or not rows[0] or 32 % len(rows) or 64 % len(rows[0]) or any(
                len(row) != len(rows[0]) or set(row) - {".", "#"} for row in rows
            ):
                raise ValueError("イリュージョンの点灯パターンが不正です。")
            tile = np.asarray([[cell == "#" for cell in row] for row in rows])
            mask = np.tile(tile, (32 // tile.shape[0], 64 // tile.shape[1]))
        result = (mask & (WHITE if bit == 2 else ~WHITE)).astype(np.float32)
        result.flags.writeable = False
        return result

    def at(self, seconds, bit):
        """Use the same stage for the named and independent colour variants."""
        stage = int(max(0.0, seconds) / self.step_s + 1e-7)
        masks = self.white if bit == 2 else self.red
        return masks[stage % len(masks)]

    def next_flash_in(self, seconds):
        """Return the remaining animation seconds before a white appearance."""
        position = seconds % self.duration
        index = bisect_right(self.flash_times, position + 1e-7)
        if index == len(self.flash_times):
            return self.duration - position + self.flash_times[0]
        return self.flash_times[index] - position
