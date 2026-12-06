"""Timing and fixed-display lights for the recorded DPX-9000MJ opening."""

from dataclasses import dataclass

import numpy as np

RECORDING_FPS = 30
FIRST_LIT_FRAME = 28
FIRST_DARK_FRAME = 139
RETURN_TIME = 151 / RECORDING_FPS
RETURN_WIPE_DURATION = 18 / RECORDING_FPS
# Let the selected mode light up before showing a queued parent sound field.
DSP_RELEASE_TIME = RETURN_TIME + RETURN_WIPE_DURATION + 0.2

_FADE_FRAMES = (27, 28, 29, 30, 32, 120, 124, 128, 132, 135, 137, FIRST_DARK_FRAME)
_FADE_LEVELS = (0, 135, 191, 231, 255, 255, 241, 218, 177, 129, 61, 0)

# The stages are dark, inner columns, middle down, bottom down and fully lit.
_WALLS = {
    33: 1,
    34: 2,
    35: 3,
    41: 2,
    42: 2,
    43: 3,
    50: 2,
    56: 1,
    57: 1,
    58: 2,
}

# Eight runs of green dots between the nine frequency labels, from left to right.
_MARKS = (
    0x00,
    0x18,
    0x42,
    0x42,
    0xC3,
    0xFF,
    0xFF,
    0xFF,
    0x18,
    0x18,
    0x42,
    0x42,
    0xC3,
    0xFF,
    0xFF,
    0xFF,
    0x18,
    0x18,
    0x18,
    0x42,
    0x42,
    0xC3,
    0xFF,
    0x18,
    0x18,
    0x18,
    0x3C,
    0x3C,
    0xFF,
    0xFF,
    0xFF,
)


@dataclass(frozen=True)
class OpeningLights:
    """The VFD brightness and the two masks for its fixed artwork."""

    brightness: int  # RGB multiplier from 0 to 255.
    walls: int = 0
    marks: int = 0


def opening_lights(age):
    """Interpolate brightness while holding individual light patterns at 30 Hz."""
    frame = age * RECORDING_FPS
    brightness = round(float(np.interp(frame, _FADE_FRAMES, _FADE_LEVELS)))
    if not brightness:
        return OpeningLights(0)
    index = int(frame + 1e-7)
    walls = 4 if index >= 59 else _WALLS.get(index, 0)
    marks = _MARKS[max(0, index - FIRST_LIT_FRAME)] if index < 59 else 0xFF
    return OpeningLights(brightness, walls, marks)
