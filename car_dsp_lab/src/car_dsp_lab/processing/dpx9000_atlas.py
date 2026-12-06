"""Move Atlas coastlines with audio accents over the fixed red backdrop."""

import base64
import json
import math
from pathlib import Path

import numpy as np

from car_dsp_lab.processing.dpx9000_geometry import WHITE, YY

ATLAS_RED_ROWS = (1, 3, 7, 11, 17, 23, 27, 29, 31)
ATLAS_ENTRY_FPS = 30
ATLAS_ENTRY_FRAMES = 33
# Low to high. Separate the two bass regions while retaining the other
# three frequency ranges used by the previous band hypothesis.
ATLAS_MOTION_BANDS = ("Africa", "South America", "North America", "Eurasia", "Oceania")
# Grid (row, column) offsets. Each pair preserves the white checker lattice.
# The upper-left and lower-right diagonals are visible in the supplied stills.
ATLAS_OFFSETS = {
    "Eurasia": ((0, 0), (1, 1), (2, 2)),
    "Africa": ((0, 0), (0, 2), (0, 4)),
    "Oceania": ((0, 0), (-1, 1), (-2, 0)),
    "North America": ((0, 0), (1, -1), (2, -2)),
    "South America": ((0, 0), (-1, 1), (-2, 2)),
}


def white_sites(sites):
    """Validate a set of white emitters on the physical 32 by 64 lattice."""
    points = np.asarray(sites)
    if (points.ndim != 2 or points.shape[1] != 2 or not len(points)
            or points.dtype.kind not in "iu" or (points < 0).any()
            or (points >= (32, 64)).any() or (points.sum(axis=1) % 2).any()):
        raise ValueError("Atlasの白い点灯座標が不正です。")
    return points


class AtlasMotion:
    """Approach the panel centre on accents and fall back to the standing map."""

    def __init__(self):
        """Load the standing map and store each legal grid pose once."""
        path = Path(__file__).resolve().parents[1] / "assets/dpx9000/atlas.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") != 2 or data.get("shape") != [32, 64]:
            raise ValueError("Atlasの点灯表が不正です。")
        self.regions = data["regions"]
        self.points = tuple(white_sites(region["points_yx"]) for region in self.regions)
        fixed = white_sites(data["fixed_sites_yx"])
        all_points = np.concatenate((fixed, *self.points))
        if len(np.unique(all_points, axis=0)) != len(all_points):
            raise ValueError("Atlasの固定点または大陸の輪郭が重複しています。")
        self.base = np.zeros((32, 64), np.float32)
        self.base[tuple(all_points.T)] = 1
        self.fixed = np.zeros_like(self.base)
        self.fixed[tuple(fixed.T)] = 1
        self.red = (np.isin(YY, ATLAS_RED_ROWS) & ~WHITE).astype(np.float32)
        entry = base64.b64decode(data["entry"], validate=True)
        if len(entry) * 8 != ATLAS_ENTRY_FRAMES * self.base.size:
            raise ValueError("Atlasの横移動の点灯表が不正です。")
        frames = np.unpackbits(np.frombuffer(entry, np.uint8)).reshape(ATLAS_ENTRY_FRAMES, 32, 64)
        if frames[:, ~WHITE].any() or not np.array_equal(frames[-1], self.base):
            raise ValueError("Atlasの横移動の点灯表が不正です。")
        self.entry_frames = frames.astype(np.float32)
        self.entry_duration = ATLAS_ENTRY_FRAMES / ATLAS_ENTRY_FPS
        self.legacy_bands = tuple(region["band"] for region in self.regions)
        self.motion_bands = tuple(ATLAS_MOTION_BANDS.index(region["name"]) for region in self.regions)
        self.poses = tuple(
            tuple(white_sites(points + offset) for offset in ATLAS_OFFSETS[region["name"]])
            for region, points in zip(self.regions, self.points)
        )
        self.envelopes = np.zeros(len(self.regions))
        self.recent_level = np.zeros(len(self.regions))
        self.steps_now = (0,) * len(self.regions)
        self.last_steps = self.steps_now
        self.last_mask = self.base

    def advance(self, levels, dt):
        """Read accents above the recent level, including above the old FFT ceiling."""
        values = np.asarray(levels, float)
        if values.shape not in ((4,), (5,)) or not np.isfinite(values).all() or not math.isfinite(dt):
            raise ValueError("Atlasには有限の帯域レベルと経過秒が必要です。")
        bands = self.legacy_bands if len(values) == 4 else self.motion_bands
        values = np.maximum(0, values[list(bands)])
        dt = max(0, min(float(dt), 0.2))
        tau = np.where(values > self.envelopes, 0.040, 0.105)
        self.envelopes += -np.expm1(-dt / tau) * (values - self.envelopes)
        self.recent_level += -math.expm1(-dt / 0.28) * (values - self.recent_level)
        accent = np.maximum(0, self.envelopes - self.recent_level)
        level = np.minimum(self.envelopes, 1)
        approach = 0.24 * level + 2.7 * accent
        self.steps_now = tuple(np.searchsorted((0.34, 0.59), approach, side="right").tolist())

    def render(self):
        """Combine fixed markers with one translated outline per continent."""
        if self.steps_now != self.last_steps:
            result = self.fixed.copy()
            for step, poses in zip(self.steps_now, self.poses):
                result[tuple(poses[step].T)] = 1
            self.last_steps, self.last_mask = self.steps_now, result
        return self.last_mask

    def entry(self, age):
        """Play one measured pass, including the temporary fill in the middle."""
        index = int(max(0.0, age) * ATLAS_ENTRY_FPS + 1e-7)
        return self.entry_frames[min(index, len(self.entry_frames) - 1)]
