"""Continuous transitions between the reference and processed audio."""

import numpy as np


class Crossfade:
    """Sample-accurate wet/dry transition that can reverse in mid-fade."""

    def __init__(self, wet: bool = True, frames: int = 1440):
        self.amount = float(wet)
        self.target = float(wet)
        self.frames = frames

    def set_wet(self, wet: bool) -> None:
        self.target = float(wet)

    def mix(self, dry: np.ndarray, wet: np.ndarray) -> np.ndarray:
        if dry.shape != wet.shape:
            raise ValueError("A/B音声の長さが一致しません。")
        n = len(dry)
        target = self.target  # A UI toggle during this block applies to the next one.
        if self.amount == target:
            self.last_gains = np.full(n, target, dtype=np.float32)
            return wet.copy() if target else dry.copy()
        step = np.sign(target - self.amount) / self.frames
        gains = np.clip(self.amount + step * np.arange(1, n + 1), 0, 1)
        if step > 0:
            gains = np.minimum(gains, target)
        else:
            gains = np.maximum(gains, target)
        self.amount = float(gains[-1]) if n else self.amount
        self.last_gains = gains.astype(np.float32)
        return (dry * (1 - gains[:, None]) + wet * gains[:, None]).astype(np.float32)
