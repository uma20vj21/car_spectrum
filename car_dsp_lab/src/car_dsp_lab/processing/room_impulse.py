"""Create deterministic stereo room tails."""

import numpy as np
from scipy.signal import butter, sosfilt


def _room_ir(
    sample_rate: int,
    decay_s: float,
    seed: int,
    *,
    tail_hz=(180, 6500),
    diffusion_ms=12,
    width=0.85,
) -> np.ndarray:
    """Two decorrelated, dense and band-limited late-reverberation tails."""
    length = max(2, int(decay_s * sample_rate))
    rng = np.random.default_rng(seed)
    white = rng.standard_normal((length, 2)).astype(np.float32)
    # Bass in the effect bus masks attacks; keep sub/bass in the direct sound.
    filtered = sosfilt(
        butter(
            2,
            [min(tail_hz[0], sample_rate * 0.04), min(tail_hz[1], sample_rate * 0.45)],
            btype="bandpass",
            fs=sample_rate,
            output="sos",
        ),
        white,
        axis=0,
    )
    time = np.arange(length, dtype=np.float32) / sample_rate
    envelope = np.exp(-6.9 * time / max(decay_s, 0.01))
    # Dense halls build more slowly; compact rooms fuse reflections immediately.
    # Width changes the effect bus only. Direct music and EQ stay untouched.
    envelope *= 1 - np.exp(-time / max(diffusion_ms / 3000, 1 / sample_rate))
    mid = filtered.mean(axis=1, keepdims=True)
    filtered = mid + (filtered - mid) * width
    ir = (filtered * envelope[:, None]).astype(np.float32)
    for channel in range(2):
        ir[:, channel] /= max(float(np.linalg.norm(ir[:, channel])), 1e-8)
    return ir
