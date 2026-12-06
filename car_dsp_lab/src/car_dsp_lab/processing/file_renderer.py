"""Render file/demo previews with the same graph as Windows playback."""

from collections.abc import Callable

import numpy as np

from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.models.sound_presets import PRESETS, Settings


def render_audio(
    source: np.ndarray,
    settings: Settings,
    sample_rate: int = TARGET_RATE,
    progress: Callable[[str], None] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Return (original, effected) equal-length stereo float32 arrays.

    Preset names and exposed choices follow manuals, but tap timing, convolution
    tails, crossfeed and gains are deliberately illustrative.
    """
    x = np.asarray(source, dtype=np.float32)
    if x.ndim != 2 or x.shape[1] != 2 or len(x) < 2:
        raise ValueError("処理には2チャンネルの音声が必要です。")
    if not np.isfinite(x).all():
        raise ValueError("音声データに無効な値があります。")
    if settings.preset_key not in PRESETS:
        raise ValueError("不明な音場プリセットです。")
    # The file preview and the Windows insert share their complete signal path.
    # Local imports avoid a module cycle: the FIR builder uses our tone/room tools.
    from scipy.signal import oaconvolve

    from car_dsp_lab.processing.native_dynamics import Dynamics
    from car_dsp_lab.processing.windows_filter_graph import matrix_impulse

    if progress:
        progress("音場・音色を計算中")
    impulse, _ = matrix_impulse(settings, sample_rate)
    tail = 0 if len(impulse) == 1 else len(impulse) + int(0.18 * sample_rate)
    total = len(x) + tail
    original = np.pad(x, ((0, tail), (0, 0)))
    linear = np.column_stack(
        [
            oaconvolve(x[:, 0], impulse[:, 0])[:total] + oaconvolve(x[:, 1], impulse[:, 2])[:total],
            oaconvolve(x[:, 1], impulse[:, 1])[:total] + oaconvolve(x[:, 0], impulse[:, 3])[:total],
        ]
    ).astype(np.float32)
    # Convolution ends before the extra tail padding; preserve equal lengths.
    linear = np.pad(linear, ((0, total - len(linear)), (0, 0)))
    if progress:
        progress("ピークを保護中")
    with Dynamics(
        sample_rate,
        settings.compression,
        match=False,
    ) as processor:
        delay = processor.effect.initialDelay
        padded = np.pad(linear, ((0, delay), (0, 0)))
        reference = np.pad(original, ((0, delay), (0, 0)))
        effected = processor.process(padded, reference=reference)[delay:]
    with Dynamics(sample_rate) as processor:
        original = processor.process(np.pad(original, ((0, delay), (0, 0))))[delay:]
    if progress:
        progress("完了")
    return np.ascontiguousarray(original), np.ascontiguousarray(effected)
