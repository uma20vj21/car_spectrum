"""Club Disco's stationary headset and observed moving light patterns."""

import json
import math

import numpy as np

from car_dsp_lab.processing.dpx9000_modes import ASSETS, DotSequence


class ClubDisco:
    """Keep repaired emitters sharp; audio controls time, never phosphor brightness."""

    def __init__(self):
        """Load a small point table once, independent of audio output devices."""
        data = json.loads((ASSETS / "club_disco.json").read_text(encoding="utf-8"))
        if data.get("version") != 1 or data.get("sound_field") != "k_club":
            raise ValueError("Club Disco表示資産の版が異なります。")
        self.master = DotSequence(data["master"])
        self.rest = DotSequence(data["rest"])
        self.entry = DotSequence(data["entry"])
        self.motion = DotSequence(data["motion"])
        self.edges = np.asarray(data["entry_edges"], float)
        if self.edges.shape != (len(self.entry.frames) + 1, 2) or not (
            np.isfinite(self.edges).all() and (self.edges >= 0).all() and (self.edges <= 64).all()
        ):
            raise ValueError("Club Discoの切替範囲が不正です。")
        self.rows, self.columns = np.indices((32, 64))
        self.white_sites = (self.rows + self.columns) % 2 == 0
        for sequence in (self.master, self.rest, self.entry, self.motion):
            if (sequence.frames[:, self.white_sites] & 1).any() or (
                sequence.frames[:, ~self.white_sites] & 2
            ).any():
                raise ValueError("Club Discoの赤白格子が不正です。")
        self.reset()

    def reset(self):
        """Start one display visit without retaining the previous entry or timer."""
        self.phase = self.previous_age = self.envelope = 0.0
        self.quiet_s = 0.5
        self.active = False

    def render(self, age, strength, dt, *, animate=False):
        """Reveal the fixed drawing, then run held curves with a quiet-state hold."""
        strength = float(np.clip(strength, 0, 1))
        elapsed = max(0.0, float(dt))
        coefficient = 1 - math.exp(
            -min(elapsed, 0.2) / (0.08 if strength > self.envelope else 0.25)
        )
        self.envelope += coefficient * (strength - self.envelope)
        if strength > 0.01:
            self.active, self.quiet_s = True, 0.0
        elif strength < 0.002:
            self.quiet_s += elapsed
            if self.quiet_s >= 0.5:
                self.active = False
        step = max(0.0, age - max(self.previous_age, self.entry.duration))
        self.previous_age = max(self.previous_age, age)
        if animate or self.active:
            self.phase += step * (1.0 if animate else (0.75 + 0.25 * min(1, self.envelope * 2)))
        if age < self.entry.duration:
            position = max(0, age) * self.entry.fps
            index = min(len(self.edges) - 2, int(position))
            amount = position - index
            left, right = self.edges[index] * (1 - amount) + self.edges[index + 1] * amount
            curtain = (self.columns + 0.5 < left) | (self.columns + 0.5 >= right)
            cells = self.motion.frames[0].copy()
            cells[curtain] = np.where(self.white_sites[curtain], 2, 1)
        else:
            cells = self.motion.at(self.phase) if animate or self.active else self.rest.frames[0]
        return ((cells & 1) > 0).astype(np.float32), ((cells & 2) > 0).astype(np.float32)
