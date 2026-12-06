"""Pure geometry for four separate, diagonally cut frame segments."""

import json
from pathlib import Path

import numpy as np


def frame_mask(cols, rows, side, top, bottom, cut_offset, cut_width, bevel=0):
    y, x = np.indices((rows, cols), dtype=float)
    dx, dy = np.minimum(x, cols - 1 - x), np.minimum(y, rows - 1 - y)
    border = (dx < side) | (y < top) | (y >= rows - bottom)
    # Each corner joins two pieces separated along a 45-degree diagonal.
    cuts = np.abs(dx - dy - cut_offset) < cut_width
    return border & ~cuts & (dx + dy >= bevel)


class FrameProfile:
    """Straight, symmetric segments fitted to the 25 s / 26 s reference frames.

    Camera bloom and white-bar occlusion are measurement noise, not contour detail.
    Interpolate dimensions, so no intermediate frame can grow dents or loose dots.
    """

    def __init__(self):
        path = Path(__file__).resolve().parents[1] / "assets/dpx9000/frame_motion.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        if (data["cols"], data["rows"], data["steps"]) != (64, 32, 8):
            raise ValueError("赤枠の計測プロファイルの寸法が不正です。")
        # side, top, bottom, diagonal offset, diagonal width (in dot-grid cells).
        ends = np.asarray([data[key] for key in ("thin_geometry", "thick_geometry")], float)
        if ends.shape != (2, 5) or not np.isfinite(ends).all() or (ends <= 0).any():
            raise ValueError("赤枠の寸法プロファイルが不正です。")
        if (ends[:, :3] > [16, 12, 12]).any() or (ends[:, 3:] > 12).any():
            raise ValueError("赤枠の寸法が表示範囲外です。")
        self.masks = [
            frame_mask(64, 32, *((1 - t) * ends[0] + t * ends[1])) for t in np.linspace(0, 1, 9)
        ]

    def at(self, step):
        if type(step) not in (int, np.int64, np.int32) or not 0 <= step <= 8:
            raise ValueError("赤枠の段階は0〜8の整数です。")
        return self.masks[step]
