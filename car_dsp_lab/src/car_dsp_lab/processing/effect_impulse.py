"""Build reflections, echoes and late reverberation."""

from functools import lru_cache

import numpy as np

from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.room_impulse import _room_ir

SFC_LEVELS = {"Low": 1.0, "Mid": 2.5, "High": 4.0}


def _effect_ir(settings: Settings, sample_rate: int) -> np.ndarray:
    p = PRESETS[settings.preset_key]
    room = 1.0 if settings.position == "All" else {"Small": 0.78, "Medium": 1.0, "Large": 1.23}[settings.room]
    nuance = SFC_LEVELS[settings.nuance]
    decay = p.decay_s * (0.85 + 0.15 * room)
    last_early = max(p.taps_ms, default=0) * room * 1.08 / 1000
    last_echo = p.echo_ms * room * 6 / 1000 if p.echo else 0
    duration = max(last_early, last_echo, decay + p.pre_ms * room / 1000)
    ir = np.zeros((max(2, int(duration * sample_rate) + 2), 2), dtype=np.float32)
    early = p.early * settings.early_pct / 100 * nuance
    if early:
        taps = sorted(ms * room * (1 + 0.032 * j) for j in range(3) for ms in p.taps_ms)
        for i, tap_ms in enumerate(taps):
            offset = int(tap_ms * sample_rate / 1000)
            gain = early * 0.20 * (0.83**i)
            pan = 0.72 if i % 2 else -0.72
            ir[offset] += [gain * (1 - pan) * 0.5, gain * (1 + pan) * 0.5]
    if p.echo and settings.echo_pct:
        for repeat in range(1, 7):
            gain = p.echo * p.feedback ** (repeat - 1)
            if gain < 0.002:
                break
            gain *= nuance * settings.echo_pct / 100
            offset = int(p.echo_ms * room * repeat * sample_rate / 1000)
            ir[offset, repeat % 2] += gain * 0.9
            ir[offset, (repeat + 1) % 2] += gain * 0.35
    if p.late and settings.late_pct and decay > 0:
        start = int(p.pre_ms * room * sample_rate / 1000)
        tail = _room_ir(
            sample_rate,
            decay,
            seed=p.seed,
            tail_hz=p.tail_hz,
            diffusion_ms=p.diffusion_ms,
            width=p.width,
        )
        ir[start : start + len(tail)] += tail * (p.late * nuance * settings.late_pct / 100 * 0.78)
    return ir


@lru_cache(maxsize=48)
def _reference_wet_gain(preset_key: str, room: str, sample_rate: int) -> float:
    """Calibrate the unit effect; preserve Nuance and user control ratios."""
    unit = Settings(preset_key=preset_key, room=room, nuance="Mid")
    impulse = _effect_ir(unit, sample_rate)
    size = 1 << (len(impulse) - 1).bit_length()
    peak = float(np.max(np.abs(np.fft.rfft(impulse, n=size, axis=0))))
    return 1 / max(peak, 1.0)
