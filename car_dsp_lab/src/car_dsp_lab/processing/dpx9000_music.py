"""Audio-driven drum and speaker poses."""

import json
import math
from pathlib import Path

import numpy as np

from car_dsp_lab.processing.dpx9000_drum_motion import DrumMotion, DrumPose
from car_dsp_lab.processing.dpx9000_geometry import WHITE, XX, YY

_ASSETS = Path(__file__).resolve().parents[1] / "assets/dpx9000"

# The red disc expands around the measured hub, which opens slightly as it grows.
_RADII = np.arange(55)[:, None, None] * 0.5
_HUB_DISTANCE = np.hypot(XX - 31, YY - 14.5)
_SPEAKER_DISCS = (
    (_HUB_DISTANCE <= _RADII) & (_HUB_DISTANCE > 0.13 * _RADII - 0.7) & ~WHITE
).astype(np.float32)


def _table(rows):
    """Decode 0/1/2 for dark/red/white on the alternating emitter lattice."""
    raw = np.array([[int(c) for c in row] for row in rows], np.uint8)
    if raw.shape != WHITE.shape or raw.max() > 2:
        raise ValueError("楽器の点灯表が不正です。")
    return raw


def _drum_art():
    """Load complete dot poses so moving outlines replace their previous pixels."""
    data = json.loads((_ASSETS / "drumming_poses.json").read_text(encoding="utf-8"))
    if data["version"] != 1 or set(data["poses"]) != set(DrumPose):
        raise ValueError("Drummingの点灯表の版が不正です。")
    poses = {}
    for name, rows in data["poses"].items():
        raw = _table(rows)
        red, white = raw == 1, raw == 2
        if red[WHITE].any() or white[~WHITE].any():
            raise ValueError("Drummingの点灯表が赤白の格子を外れています。")
        poses[name] = (red.astype(np.float32), white.astype(np.float32))
    return poses


def _speaker_art():
    """Load the three complete white poses measured from the Dynamics recording."""
    data = json.loads((_ASSETS / "dynamics_poses.json").read_text(encoding="utf-8"))
    if data["version"] != 1 or len(data["white"]) != 3:
        raise ValueError("Dynamicsの点灯表の版が不正です。")
    poses = []
    for rows in data["white"]:
        raw = _table(rows)
        if (raw == 1).any() or raw[~WHITE].any():
            raise ValueError("Dynamicsの点灯表が白い格子を外れています。")
        poses.append((raw == 2).astype(np.float32))
    return tuple(poses)


class MusicalArt9000:
    """Move whole instrument parts from current bands, without a playback clock."""

    def __init__(self):
        """Load the resting artwork for the drums and speakers."""
        self.speaker_poses = _speaker_art()
        self.drum_poses = _drum_art()
        self.drum_motion = DrumMotion()
        self.speaker_level = np.zeros(4)
        self.speaker_sustained = np.zeros(4)
        # References for the moving cone and the high-frequency part of the disc.
        self.speaker_recent_bass = 0.0
        self.speaker_recent_treble = 0.0
        self.speaker_mid_fast = 0.0
        self.speaker_mid_average = 0.0

    def advance(self, bands, dt, *, drum_bands=None):
        """Share the unclipped motion bands with the drum and speaker effects."""
        values = np.clip(np.asarray(bands, float), 0, 1)
        if values.shape != (4,) or not np.isfinite(values).all() or not math.isfinite(dt):
            raise ValueError("楽器の音入力が不正です。")
        dt = max(0.0, min(float(dt), 0.2))
        motion = values if drum_bands is None else np.asarray(drum_bands, float)
        self.drum_motion.advance(motion, dt)
        # All envelopes receive the levels before the normal meter clips them.
        if drum_bands is None:
            motion = 1.35 * motion  # Older display-only callers supply values capped at 1.
        self.speaker_level += -math.expm1(-dt / 0.038) * (motion - self.speaker_level)
        self.speaker_sustained += -math.expm1(-dt / 0.17) * (motion - self.speaker_sustained)
        bass, mid, _, treble = motion
        self.speaker_recent_bass += -math.expm1(-dt / 0.31) * (bass - self.speaker_recent_bass)
        treble_tau = 0.45 if treble > self.speaker_recent_treble else 0.75
        self.speaker_recent_treble += (
            -math.expm1(-dt / treble_tau) * (treble - self.speaker_recent_treble)
        )
        self.speaker_mid_fast += -math.expm1(-dt / 0.025) * (mid - self.speaker_mid_fast)
        self.speaker_mid_average += -math.expm1(-dt / 0.115) * (mid - self.speaker_mid_average)

    def drums(self):
        """Draw one coherent kit and its notes at the current attack phase."""
        return self.drum_poses[self.drum_motion.pose()]

    def dynamics(self):
        """Return one complete white cone pose and a sound-driven red disc."""
        bass, mid, upper, treble = self.speaker_level
        held_bass, _, held_upper, held_treble = self.speaker_sustained
        recent_bass = self.speaker_recent_bass
        recent_treble = self.speaker_recent_treble
        # Follow ordinary bass and give its short rises and dips more travel when
        # bass is already sustained. The reference moves much slower than the cone.
        change_weight = min(1.0, max(0.0, (recent_bass - 0.64) / 0.18))
        drive = 0.90 * bass + 0.10 * held_bass - 0.90 * max(0.0, recent_bass - 0.82)
        drive += 0.60 * change_weight * (bass - recent_bass)
        pose = int(drive >= 0.765) + int(drive >= 0.895)

        activity = max(0.38 * bass + 0.36 * upper + 0.26 * treble, 0.32 * mid)
        audible = min(1.0, max(0.0, (activity - 0.145) / 0.18))
        # Stretch the expansion over a wider interval. A bright, sustained
        # mix takes up fewer outer rows than the following short attack.
        accent_start = 0.44 + 0.28 * max(0.0, recent_bass - 0.95)
        accent_start += 0.72 * max(0.0, recent_treble - 0.47)
        accent = min(1.0, max(0.0, (0.38 * upper + 0.92 * treble - accent_start) / 0.69))
        # Brief midrange attacks pull the smaller disc inward over other audible bands.
        mid_attack = self.speaker_mid_fast - self.speaker_mid_average
        contraction = min(1.0, max(0.0, (mid_attack - 0.085) / 0.04))
        backing = min(1.0, max(0.0, (bass + upper + treble - 0.4) * 2))
        bass_attack = max(0.0, bass - held_bass - 0.025)
        high_attack = max(0.0, 0.45 * (upper - held_upper) + 0.55 * (treble - held_treble) - 0.03)
        body = 12.8 + 5.0 * (activity - 0.50) + 9.0 * accent
        overflow = max(0.0, body - 18.0)
        # Even very loud sustained input leaves the outside for the next hit.
        body -= overflow + 3.5 * math.expm1(-overflow / 3.5)
        radius = audible * (body + 14.0 * bass_attack + 20.0 * high_attack)
        radius *= 1 - contraction * backing * (1 - accent)
        return _SPEAKER_DISCS[min(54, round(2 * radius))], self.speaker_poses[pose]
