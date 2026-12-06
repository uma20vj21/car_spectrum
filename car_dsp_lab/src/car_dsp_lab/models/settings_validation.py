"""Validate settings coming from the native application UI."""

import math
from dataclasses import asdict, replace

from car_dsp_lab.models.equalizer import EQ_MODELS
from car_dsp_lab.models.sound_presets import PRESETS

RANGES = {
    "early_pct": (0, 200),
    "late_pct": (0, 200),
    "echo_pct": (0, 200),
    "rear_pct": (0, 200),
    "bass_db": (-6, 6),
    "treble_db": (-6, 6),
    "compression": (0, 3),
    "dbb_step": (1, 3),
}
CHOICES = {
    "nuance": ("Low", "Mid", "High"),
    "room": ("Small", "Medium", "Large"),
    "position": ("All", "Front Right", "Front Left", "Front", "Rear"),
}


def validate_settings(current, patch):
    if not isinstance(patch, dict) or set(patch) - set(asdict(current)):
        raise ValueError("不明な設定項目です。")
    data = asdict(current) | patch
    if data["preset_key"] not in PRESETS or data["eq_model"] not in EQ_MODELS:
        raise ValueError("不明なプリセットまたはEQモデルです。")
    for name, choices in CHOICES.items():
        if data[name] not in choices:
            raise ValueError(f"{name}の値が不正です。")
    for name, (lo, hi) in RANGES.items():
        value = data[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"{name}は数値で指定してください。")
        if not math.isfinite(value) or not lo <= value <= hi:
            raise ValueError(f"{name}の範囲を確認してください。")
        data[name] = round(value)
    spec = EQ_MODELS[data["eq_model"]]
    gains = data["eq_gains"]
    if data["eq_mode"] not in spec.presets or len(gains) != len(spec.bands):
        raise ValueError("EQの帯域またはモードが不正です。")
    for gain in gains:
        if isinstance(gain, bool) or not isinstance(gain, (int, float)):
            raise TypeError("EQは数値で指定してください。")
        if not math.isfinite(gain) or abs(gain) > spec.limit * spec.step_db:
            raise ValueError("EQの調整範囲を確認してください。")
        if abs(gain / spec.step_db - round(gain / spec.step_db)) > 1e-6:
            raise ValueError("EQの調整段階を確認してください。")
    data["eq_gains"] = tuple(gains)
    return replace(current, **data)
