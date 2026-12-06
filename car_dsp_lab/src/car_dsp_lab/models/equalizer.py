"""DPX-770MD bands and KBS curves transcribed from the manual's display diagrams."""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class EqualizerModel:
    name: str
    bands: tuple[int, ...]
    limit: int
    step_db: float
    presets: tuple[str, ...]


EQ_MODELS = {
    "kenwood": EqualizerModel(
        "KENWOOD DPX-770MD · 9 BAND",
        (60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000),
        6,
        1.5,
        ("Rock", "Pops", "Dance", "Vocal", "Flat", "User"),
    ),
}

EQ_CYCLE = EQ_MODELS["kenwood"].presets

# B64-1230-10 p.38: paired display marks, relative to the Flat baseline.
# p.39 specifies +/-6 levels; p.53 specifies +/-9 dB. The diagram is the
# available reference, not a measurement of the original DSP transfer function.
# Vocal's end bands have a doubled mark: use the upper main segment (-3).
PRESET_STEPS = {
    "Rock": (4, 3, 1, -1, 0, 0, 0, 0, 1),
    "Pops": (0, 3, 1, 0, 2, 4, 1, 2, 2),
    "Dance": (2, 4, 1, -1, -2, 1, 2, 2, 3),
    "Vocal": (-3, -2, -1, 2, 5, 4, 3, -1, -3),
    "Flat": (0,) * 9,
}


def migrate_curve(model, gains):
    """Convert saved legacy curves once; removed models are never selectable."""
    spec = EQ_MODELS["kenwood"]
    bands = (
        (50, 80, 125, 200, 315, 500, 800, 1300, 2000, 3200, 5000, 8000, 12500)
        if model == "pioneer"
        else spec.bands
    )
    if len(gains) != len(bands) or any(
        isinstance(g, bool) or not isinstance(g, (int, float)) or not math.isfinite(g)
        for g in gains
    ):
        raise ValueError("保存されたEQの帯域または値が不正です。")
    result = []
    for freq in spec.bands:
        gain = gains[0] if freq <= bands[0] else gains[-1]
        for i in range(len(bands) - 1):
            if bands[i] <= freq <= bands[i + 1]:
                ratio = math.log(freq / bands[i]) / math.log(bands[i + 1] / bands[i])
                gain = gains[i] + ratio * (gains[i + 1] - gains[i])
                break
        result.append(max(-spec.limit, min(spec.limit, round(gain / spec.step_db))) * spec.step_db)
    return tuple(result)


def migrate_settings(data):
    if not isinstance(data, dict):
        return data
    # A removed sound field must not invalidate the user's EQ and other settings.
    if data.get("preset_key") in ("p_studio", "p_jazz", "p_club"):
        data = {**data, "preset_key": "k_bypass"}
    model = data.get("eq_model", "kenwood")
    mode = data.get("eq_mode", "Flat")
    if model == "kenwood":
        # Preset names are fixed curves. Refresh legacy approximations at load,
        # while leaving user curves and their saved memories untouched.
        if mode in PRESET_STEPS:
            return {**data, "eq_gains": preset_gains(model, mode)}
        return data
    if model not in ("dpx7000", "pioneer"):
        return data
    mode = "User" if mode == "Custom" else mode
    if mode not in EQ_CYCLE:
        mode = "User"
    gains = (
        migrate_curve(model, data.get("eq_gains", []))
        if mode == "User"
        else preset_gains("kenwood", mode)
    )
    return {**data, "eq_model": "kenwood", "eq_mode": mode, "eq_gains": gains}


def preset_gains(model: str, mode: str) -> tuple[float, ...]:
    """Return the manual diagram's nine levels as gains; User defaults to flat."""
    spec = EQ_MODELS[model]
    return tuple(float(step * spec.step_db) for step in PRESET_STEPS.get(mode, (0,) * 9))
