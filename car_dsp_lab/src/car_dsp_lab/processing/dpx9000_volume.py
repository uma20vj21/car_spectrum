"""Draw the widening X and measured red wavefronts on the emitter grid."""

import json
import math
from functools import cache

import numpy as np

from car_dsp_lab.models.dpx9000 import VOLUME_MAX
from car_dsp_lab.processing.dpx9000_geometry import WHITE
from car_dsp_lab.processing.dpx9000_modes import ASSETS

HOLD_SECONDS = 5.0
_FPS = 30
_Y, _X = np.indices(WHITE.shape)
_DX, _DY = abs(_X - 31), abs(_Y - 16)
_DISTANCE = np.hypot(_DX, _DY)
_AXES = (((_DX == 0) | (_DY == 0)) & ~WHITE).astype(np.float32)
_LEVEL_CODES = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ."
_RIPPLE_WIDTH = 2.0

# Radii at 30 Hz of the red signal peaks in the registered recording. The
# inner rim follows the outer one until each has passed the display edge.
_RIPPLE_RADII = (
    (2,), (2,), (2,), (7, 2), (9, 2), (11.5, 3), (12.5, 4.5), (15.5, 7),
    (17, 9), (17, 9), (17, 9), (21.5, 12.5), (26, 18), (26, 18),
    (26.5, 18.5), (29.5, 21.5), (31, 23), (34, 25.5), (26.5,), (31,), (31,),
    (33.5,), (),
)


@cache
def _white_levels():
    """Read the first volume level at which each fitted white emitter lights."""
    data = json.loads((ASSETS / "volume_white.json").read_text("utf-8"))
    rows = data["levels"]
    codes = set(_LEVEL_CODES)
    if data.get("version") != 1 or len(rows) != WHITE.shape[0] or any(
        not isinstance(row, str) or len(row) != WHITE.shape[1] or set(row) - codes
        for row in rows
    ):
        raise ValueError("音量の白いX字の点灯表が不正です。")
    levels = np.fromiter(
        (_LEVEL_CODES.index(code) for row in rows for code in row), dtype=np.uint8
    ).reshape(WHITE.shape)
    if (levels[~WHITE] <= VOLUME_MAX).any():
        raise ValueError("音量の白いX字が赤い格子に設定されています。")
    return levels


@cache
def _x_shape(level):
    """Widen the connected measured arms as their emitters reach each volume level."""
    level = min(VOLUME_MAX, max(0, level))
    return (_white_levels() <= level).astype(np.float32)


@cache
def _ripples():
    """Rasterize a two-cell radial band for each measured ripple centerline."""
    half_width = _RIPPLE_WIDTH / 2
    frames = []
    for radii in _RIPPLE_RADII:
        dots = np.zeros(WHITE.shape, dtype=bool)
        for radius in radii:
            dots |= (_DISTANCE >= radius - half_width) & (_DISTANCE < radius + half_width)
        frames.append(np.maximum(_AXES, dots & ~WHITE))
    combined = np.stack(frames)
    combined.flags.writeable = False
    return combined


def volume_frame(level, ages):
    """Compose the X and active button ripples over the steady red axes."""
    red = _AXES
    for age in ages:
        tick = math.floor(age * _FPS + 1e-7)
        if 0 <= tick < len(_RIPPLE_RADII):
            ripple = _ripples()[tick]
            red = ripple if red is _AXES else np.maximum(red, ripple)
    return red, _x_shape(level)
