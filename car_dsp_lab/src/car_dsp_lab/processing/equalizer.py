"""Low/high shelving approximation used by every processing path."""

import numpy as np
from scipy.signal import butter, sosfilt

from car_dsp_lab.models.equalizer import EQ_MODELS


def graphic_tone(x, sample_rate, model, gains):
    """Causal constant-Q peaking sections; zero gain is an exact bypass."""
    spec = EQ_MODELS[model]
    if len(gains) != len(spec.bands) or not np.isfinite(gains).all():
        raise ValueError("EQのバンド数または設定値が不正です。")
    if any(abs(gain) > spec.limit * spec.step_db for gain in gains):
        raise ValueError("EQの設定値が調整範囲を超えています。")
    y = np.asarray(x, dtype=np.float32).copy()
    for frequency, gain in zip(spec.bands, gains):
        if not gain or frequency >= sample_rate * 0.48:
            continue  # Bluetooth call formats cannot reproduce upper bands.
        a = 10 ** (gain / 40)
        omega = 2 * np.pi * frequency / sample_rate
        alpha = np.sin(omega) / (2 * 1.4)
        cosine = np.cos(omega)
        b = np.array([1 + alpha * a, -2 * cosine, 1 - alpha * a])
        denominator = np.array([1 + alpha / a, -2 * cosine, 1 - alpha / a])
        section = np.concatenate((b, denominator))[None, :] / denominator[0]
        y = sosfilt(section, y, axis=0).astype(np.float32)
    return y


def _tone(x: np.ndarray, sample_rate: int, bass_db: float, treble_db: float) -> np.ndarray:
    if not bass_db and not treble_db:
        return x.copy()
    y = x.copy()
    if bass_db:
        low = sosfilt(butter(2, 190, fs=sample_rate, output="sos"), x, axis=0)
        y += low.astype(np.float32) * (10 ** (bass_db / 20) - 1)
    if treble_db:
        low = sosfilt(butter(2, 3600, fs=sample_rate, output="sos"), x, axis=0)
        y += (x - low.astype(np.float32)) * (10 ** (treble_db / 20) - 1)
    return y
