"""The eleven observed sound-field scenes, independent of audio DSP settings."""

import json
import math

import numpy as np

from car_dsp_lab.models.dpx9000 import SOUND_FIELDS
from car_dsp_lab.processing.dpx9000_club import ClubDisco
from car_dsp_lab.processing.dpx9000_modes import ASSETS, DotSequence
from car_dsp_lab.processing.dpx9000_motion import BoundaryMotion


class FieldAnimation:
    """Reveal one observed point animation with steady core brightness."""

    def __init__(self, data):
        """Validate scene sites before allowing any display visit."""
        self.motion = DotSequence(data["motion"])
        self.geometry = BoundaryMotion(self.motion)
        self.entry = DotSequence(data["entry"]) if "entry" in data else None
        self.entry_s = float(data["entry_s"])
        if not 0 < self.entry_s <= 2:
            raise ValueError("DSP図柄の入口時間が不正です。")
        yy, self.xx = np.indices((32, 64))
        self.white = (yy + self.xx) % 2 == 0
        for sequence in (self.motion, self.entry):
            if sequence is not None and (
                (sequence.frames[:, self.white] & 1).any()
                or (sequence.frames[:, ~self.white] & 2).any()
            ):
                raise ValueError("DSP図柄の赤白格子が不正です。")
        self.reset()

    def reset(self):
        """Reset only visual timing; no sound setting is read or written here."""
        self.phase = self.previous_age = self.envelope = 0.0
        self.quiet_s = 0.5
        self.active = False

    def render(self, age, strength, dt, *, animate=False):
        """Keep measured poses; approximate only the unspecified audio timing."""
        strength = float(np.clip(strength, 0, 1))
        dt = max(0, float(dt))
        self.envelope += (1 - math.exp(-min(dt, 0.2) / 0.12)) * (strength - self.envelope)
        if strength > 0.01:
            self.active, self.quiet_s = True, 0.0
        elif strength < 0.002:
            self.quiet_s += dt
            if self.quiet_s >= 0.5:
                self.active = False
        step = max(0, age - max(self.previous_age, self.entry_s))
        self.previous_age = max(age, self.previous_age)
        if animate or self.active:
            self.phase += step * (1.0 if animate else (0.75 + 0.25 * min(1, self.envelope * 2)))
        if age < self.entry_s:
            if self.entry is not None:
                cells = self.entry.at(age, loop=False)
                return ((cells & 1) > 0).astype(np.float32), ((cells & 2) > 0).astype(np.float32)
            radius = max(0, age) / self.entry_s * 32
            curtain = np.abs(self.xx + 0.5 - 32) >= radius
            cells = self.motion.frames[0].copy()
            cells[curtain] = np.where(self.white[curtain], 2, 1)
            return ((cells & 1) > 0).astype(np.float32), ((cells & 2) > 0).astype(np.float32)
        if not self.active and not animate:
            cells = self.motion.frames[0]
            return ((cells & 1) > 0).astype(np.float32), ((cells & 2) > 0).astype(np.float32)
        # Sound-field pictures use observed held poses, like the established
        # Club Disco. Do not invent deforming intermediate projector/ray shapes.
        cells = self.motion.at(self.phase)
        return ((cells & 1) > 0).astype(np.float32), ((cells & 2) > 0).astype(np.float32)


def load_sound_fields(club=None):
    """Load ten added scenes and retain the approved Club Disco renderer."""
    data = json.loads((ASSETS / "sound_fields.json").read_text(encoding="utf-8"))
    if data.get("version") not in (1, 2) or set(data["scenes"]) != set(SOUND_FIELDS) - {"k_club"}:
        raise ValueError("DSP音場の表示資産が不足しています。")
    return {
        "k_club": club if club is not None else ClubDisco(),
        **{key: FieldAnimation(value) for key, value in data["scenes"].items()},
    }
