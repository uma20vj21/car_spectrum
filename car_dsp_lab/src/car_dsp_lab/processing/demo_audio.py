"""Generate the built-in listening demo."""

import numpy as np
from car_dsp_lab.common.audio_constants import TARGET_RATE


def make_demo(seconds: float = 12, sample_rate: int = TARGET_RATE) -> np.ndarray:
    """A license-free transient/chord demo that makes reflections easy to hear."""
    n = int(seconds * sample_rate)
    t = np.arange(n, dtype=np.float32) / sample_rate
    out = np.zeros(n, dtype=np.float32)
    notes = (220, 261.63, 329.63, 392, 329.63, 293.66, 261.63, 196)
    for step in range(int(seconds * 2)):
        start = int(step * sample_rate / 2)
        if start >= n:
            break
        length = min(n - start, int(0.39 * sample_rate))
        age = np.arange(length, dtype=np.float32) / sample_rate
        f = notes[step % len(notes)]
        tone = np.sin(2 * np.pi * f * age) + 0.25 * np.sin(4 * np.pi * f * age)
        out[start : start + length] += tone * np.exp(-age * 9) * 0.25
    rng = np.random.default_rng(17)
    for start_s in np.arange(0, seconds, 1):
        start = int(start_s * sample_rate)
        length = min(n - start, int(0.065 * sample_rate))
        age = np.arange(length, dtype=np.float32) / sample_rate
        out[start : start + length] += (
            rng.standard_normal(length).astype(np.float32) * np.exp(-age * 100) * 0.18
        )
    out += np.sin(2 * np.pi * 110 * t) * 0.014
    return np.column_stack((out, out * 0.97)).astype(np.float32)
