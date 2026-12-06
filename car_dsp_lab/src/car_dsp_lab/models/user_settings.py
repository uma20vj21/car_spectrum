"""Persist button-sound preference and the DPX770 user curve."""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.models.equalizer import EQ_MODELS, migrate_curve
from car_dsp_lab.models.settings_validation import validate_settings
from car_dsp_lab.models.sound_presets import Settings


@dataclass
class UserSettings:
    key_sounds: bool = True
    eq_curves: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path, preferred_model="kenwood"):
        if not path.exists():
            return cls()
        data = json.loads(path.read_text("utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("eq_curves", {}), dict):
            raise TypeError("ユーザー設定の形式が不正です。")
        result = cls()
        result.update({"key_sounds": data.get("key_sounds", True)})
        curves = data.get("eq_curves", {})
        for model in dict.fromkeys((preferred_model, "kenwood", "dpx7000", "pioneer")):
            if model in curves:
                result.store_curve(
                    "kenwood",
                    curves[model] if model == "kenwood" else migrate_curve(model, curves[model]),
                )
                break
        return result

    def update(self, patch):
        if set(patch) != {"key_sounds"} or not isinstance(patch["key_sounds"], bool):
            raise ValueError("操作音はON / OFFで指定してください。")
        self.key_sounds = patch["key_sounds"]

    def curve(self, model):
        return tuple(self.eq_curves.get(model, (0,) * len(EQ_MODELS[model].bands)))

    def store_curve(self, model, gains):
        mode = "User"
        checked = validate_settings(
            Settings(), {"eq_model": model, "eq_mode": mode, "eq_gains": gains}
        )
        self.eq_curves[model] = checked.eq_gains

    def save(self, path: Path):
        atomic_write(path, json.dumps(asdict(self)).encode("utf-8"))
