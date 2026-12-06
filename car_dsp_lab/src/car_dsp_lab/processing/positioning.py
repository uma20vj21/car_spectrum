"""Virtual stereo seat timing; not measured four-speaker vehicle calibration."""

import numpy as np


def position_delays(position: str, room: str = "Medium") -> tuple[float, float]:
    scale = {"Small": .78, "Medium": 1, "Large": 1.23}[room]
    delays = {"All": (0, 0), "Front Right": (0, .00065),
              "Front Left": (.00065, 0), "Front": (.0002, .0002),
              "Rear": (.0008, .0008)}[position]
    return tuple(t * scale for t in delays)


def _position_direct(x: np.ndarray, length: int, sample_rate: int, position: str,
                     room: str = "Medium") -> np.ndarray:
    out = np.zeros((length, 2), dtype=np.float32)
    for channel, delay in enumerate(position_delays(position, room)):
        offset = round(delay * sample_rate)
        out[offset : offset + len(x), channel] = x[:, channel]
    return out


def position_effect(wet: np.ndarray, rate: int, position: str, room: str) -> np.ndarray:
    # Equal-energy timing changes avoid simply emphasizing a selected speaker.
    base = {"All": .000, "Front": .004, "Rear": .001,
            "Front Right": .002, "Front Left": .002}[position]
    offsets = [round((base + t) * rate) for t in position_delays(position, room)]
    result = np.zeros((len(wet) + max(offsets), 2))
    for ch, offset in enumerate(offsets):
        result[offset:offset + len(wet), ch] = wet[:, ch]
    return result
