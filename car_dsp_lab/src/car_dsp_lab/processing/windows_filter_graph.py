"""Compile our stereo sound field into a feed-forward Equalizer APO graph."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve

from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.bass_boost import bass_impulse
from car_dsp_lab.processing.effect_impulse import _effect_ir
from car_dsp_lab.processing.equalizer import _tone, graphic_tone
from car_dsp_lab.processing.positioning import _position_direct, position_effect


def matrix_impulse(settings: Settings, rate: int) -> tuple[np.ndarray, float]:
    """Columns: L->L, R->R, R->L, L->R. No recursive endpoint playback."""
    if not 8000 <= rate <= 192000:
        raise ValueError("サンプリング周波数は8〜192 kHzに対応しています。")
    p = PRESETS[settings.preset_key]
    # Match the authored sample's direct/reflection ratio. The old streaming
    # calibration reduced Hall reflections to ~7% and attenuated all audio.
    # Peak protection follows the FIR; EQ must not trigger global attenuation.
    dry_gain = 1.0
    flat = not any(settings.eq_gains) and not settings.bass_db and not settings.treble_db
    if p.name == "Bypass" and flat and settings.position == "All":
        return np.array([[dry_gain, dry_gain, 0, 0]], dtype=np.float32), dry_gain
    unit = np.zeros((max(2048, rate // 5), 2), dtype=np.float32)
    unit[0] = 1
    # SFC and EQ are independent on these decks: an SFC selection must not
    # secretly boost bass or cut treble on the original vocal/transients.
    tone = graphic_tone(
        _tone(unit, rate, settings.bass_db, settings.treble_db),
        rate,
        settings.eq_model,
        settings.eq_gains,
    )[:, 0]
    wet = _effect_ir(settings, rate) if p.name != "Bypass" else np.zeros((1, 2))
    wet *= settings.rear_pct / 100 * 0.18
    wet = position_effect(wet, rate, settings.position, settings.room)
    bass = bass_impulse(settings.dbb_step, rate) if p.name != "Bypass" else np.zeros(1)
    # Keep the same direct level as Bypass. Fixed SFC-only headroom caused an
    # audible drop whenever a field was enabled. The linked lookahead limiter
    # protects only peaks that actually need attenuation, after EQ/SFC/COMP.
    wet = np.column_stack([fftconvolve(tone, wet[:, c]) for c in range(2)])
    bass = fftconvolve(tone, bass)
    direct = _position_direct(
        np.column_stack((tone, tone)), max(len(wet), len(bass)) + int(rate * 0.002),
        rate, settings.position, settings.room
    )
    impulse = np.zeros((len(direct), 4))
    impulse[: len(wet), 0] = impulse[: len(wet), 2] = wet[:, 0]
    impulse[: len(wet), 1] = impulse[: len(wet), 3] = wet[:, 1]
    impulse[:, :2] += direct
    impulse[:len(bass), :2] += bass[:, None]
    impulse *= dry_gain
    return impulse.astype(np.float32), dry_gain


def render_config(
    endpoint_id: str,
    rate: int,
    ir_name: str,
    plugin: Path,
    settings: Settings,
    enabled: bool,
    dry_gain: float,
) -> str:
    guid = re.search(r"\{[0-9a-fA-F-]{36}\}$", endpoint_id)
    if not guid:
        raise ValueError("Windows出力デバイスの識別子が不正です。")
    if '"' in str(plugin) or "\n" in str(plugin):
        raise ValueError("DSPモジュールのパスが不正です。")
    lines = [
        "# CAR DSP LAB: playback insert; never renders a loopback stream.",
        f"Device: {guid[0]}",
        "Stage: post-mix",
        f"If: sampleRate == {rate}",
        "    If: inputChannelCount == 1",
        "        Copy: CDL_OUT_L=1 CDL_OUT_R=1",
        "    Else:",
        "        Copy: CDL_OUT_L=1 CDL_OUT_R=2",
        "    EndIf:",
        "    Copy: CDL_REF_L=CDL_OUT_L CDL_REF_R=CDL_OUT_R",
    ]
    if enabled:
        lines += [
            "    Copy: CDL_LL=CDL_OUT_L CDL_RR=CDL_OUT_R CDL_LR=CDL_OUT_R CDL_RL=CDL_OUT_L",
            "    Channel: CDL_LL CDL_RR CDL_LR CDL_RL",
            # The stored FIR is 2x. If the APO cannot load it, summing
            # unfiltered virtual channels must not double the amplitude.
            "    Preamp: -6.020599913279624 dB",
            f"    Convolution: {ir_name}",
            "    Copy: CDL_OUT_L=CDL_LL+CDL_LR CDL_OUT_R=CDL_RR+CDL_RL",
        ]
    else:
        lines += [
            "    Channel: CDL_OUT_L CDL_OUT_R",
            f"    Preamp: {20 * np.log10(dry_gain):.10f} dB",
        ]
    match = 0
    lines += [
        "    Channel: CDL_OUT_L CDL_OUT_R CDL_REF_L CDL_REF_R",
        f'    VSTPlugin: Library "{plugin}" Compress {settings.compression / 3 if enabled else 0:.8f} Match {match}',
        "    If: inputChannelCount == 1",
        "        Copy: 1=0.5*CDL_OUT_L+0.5*CDL_OUT_R",
        "    Else:",
        "        Copy: 1=CDL_OUT_L 2=CDL_OUT_R",
        "    EndIf:",
        "EndIf:",
        "Device: all",
        "Stage: post-mix",
        "Channel: all",
        "",
    ]
    return "\n".join(lines)


def filter_key(settings: Settings, rate: int) -> str:
    # Compression is after convolution; changing it needn't regenerate the FIR.
    params = asdict(settings)
    params.pop("compression")
    return hashlib.sha256(json.dumps([9, params, rate], sort_keys=True).encode()).hexdigest()[:20]
