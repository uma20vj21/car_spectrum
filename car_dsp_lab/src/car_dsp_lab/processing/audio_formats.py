"""Normalize decoded audio to the internal stereo format."""

import math

import numpy as np

from car_dsp_lab.common.audio_constants import TARGET_RATE


def to_stereo_48k(samples: np.ndarray, sample_rate: int) -> np.ndarray:
    """Convert a mono/stereo source to two-channel 48 kHz float32 PCM."""
    x = np.asarray(samples, dtype=np.float32)
    if x.ndim == 1:
        x = x[:, None]
    if x.ndim != 2 or x.shape[1] not in (1, 2) or sample_rate <= 0:
        raise ValueError("入力はモノラルまたはステレオ音声にしてください。")
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    if not np.isfinite(x).all():
        raise ValueError("音声に無効なサンプル値が含まれます。")
    if sample_rate != TARGET_RATE:
        from scipy.signal import resample_poly

        divisor = math.gcd(sample_rate, TARGET_RATE)
        x = resample_poly(x, TARGET_RATE // divisor, sample_rate // divisor, axis=0)
    return np.ascontiguousarray(x, dtype=np.float32)
