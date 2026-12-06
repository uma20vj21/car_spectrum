"""Audio-triggered Drumming poses with separate attacks for the cymbals."""

import math
from enum import StrEnum

import numpy as np


class DrumPose(StrEnum):
    """The resting kit and the shapes seen during individual strikes."""

    REST = "rest"
    KICK = "kick"
    TOMS = "toms"
    LEFT_CYMBAL = "left_cymbal"
    RIGHT_STRIKE = "right_strike"
    RIGHT_CYMBAL = "right_cymbal"


# Seconds for the kick, paired toms, left cymbal and right strike.
_HOLD = np.array((0.145, 0.160, 0.115, 0.230))
_KICK_REARM = 0.040
_RIGHT_SETTLE = 0.118


class DrumMotion:
    """Detect new hits relative to recent input and release them once."""

    def __init__(self):
        """Start in the resting pose."""
        self.background = np.zeros(4)
        self.above = np.zeros(4, dtype=bool)
        self.remaining = np.zeros(4)

    def advance(self, bands, dt):
        """Detect separate low, midrange and treble attacks with hysteresis."""
        values = np.asarray(bands, float)
        if values.shape != (4,) or not np.isfinite(values).all():
            raise ValueError("Drummingの帯域入力が不正です。")
        rise = values - self.background
        self.background += -math.expm1(-dt / 0.20) * rise
        self.remaining = np.maximum(0, self.remaining - dt)

        bass, mid, upper_mid, treble = rise
        kick = bass / 0.12
        if values[0] >= 0.52:
            kick = max(kick, max(mid, upper_mid, treble) / 0.21)
        toms = max(upper_mid, 0.82 * mid) / 0.070
        # Bass reinforces a left strike only when the midrange also rises.
        reinforcement = 0.20 * max(0, min(bass, mid))
        left = (mid + reinforcement - 0.55 * max(0, upper_mid, treble)) / 0.086
        right = (treble - 0.40 * max(0, mid)) / 0.092
        evidence = np.array((kick, toms, left, right))
        held = evidence >= np.where(self.above, 0.53, 1.0)
        hit = held & ~self.above
        self.above = held
        hit[0] &= self.remaining[0] <= _KICK_REARM
        self.remaining[hit] = _HOLD[hit]

    def pose(self):
        """Choose a complete strike pose, including the right cymbal's return."""
        kick, toms, left, right = self.remaining
        if kick > 0:
            return DrumPose.KICK
        if left > 0:
            return DrumPose.LEFT_CYMBAL
        if right > _RIGHT_SETTLE:
            return DrumPose.RIGHT_STRIKE
        if toms > 0:
            return DrumPose.TOMS
        if right > 0:
            return DrumPose.RIGHT_CYMBAL
        return DrumPose.REST
