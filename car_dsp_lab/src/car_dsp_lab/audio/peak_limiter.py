"""Stereo-linked block lookahead limiter."""

import numpy as np


class LookaheadLimiter:
    """One block lookahead; linked stereo gain ramps, never hard clipping.

    Both the start and end gain for a delayed block are safe for its maximum
    sample. The next block is known before the ramp begins. Release is slow.
    """

    def __init__(self, block: int, rate: int, ceiling: float = 0.94):
        self.pending = np.zeros((block, 2), np.float32)
        self.pending_gain = 1.0
        self.gain = 1.0
        self.ceiling = ceiling
        self.release = 1 - np.exp(-block / (rate * 0.20))
        self.last_reduction_db = 0.0

    def process(self, block):
        if block.shape != self.pending.shape or not np.isfinite(block).all():
            raise ValueError("リミッタ入力の形式が不正です。")
        peak = float(np.max(np.abs(block)))
        needed = min(1.0, self.ceiling / max(peak, 1e-12))
        target = min(self.pending_gain, needed, self.gain + self.release * (1 - self.gain))
        ramp = np.linspace(self.gain, target, len(block) + 1, dtype=np.float32)[1:]
        result = self.pending * ramp[:, None]
        self.pending[:] = block
        self.pending_gain = needed
        self.gain = target
        self.last_reduction_db = float(-20 * np.log10(max(target, 1e-12)))
        return result
