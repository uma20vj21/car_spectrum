"""Trace stable instrument artwork, preserving source evidence beside the report.

Run before the runtime repair is first used. Only the small dot table is shipped;
the original attachment and video remain in reports and are not animation loops.
"""

import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import convolve, gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.processing.dpx9000_modes import DotSequence

OUT = PROJECT_ROOT / "reports/spectrum_motion_repair_20261116"
ASSETS = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000"


def main():
    """Keep the readable attachment's geometry and remove isolated exposure holes."""
    rgb = pygame.surfarray.array3d(
        pygame.image.load(OUT / "drumming_attachment.png")
    ).transpose(1, 0, 2).astype(float)
    yy, xx = np.indices((32, 64))
    white_sites = (xx + yy) % 2 == 0
    y, x = 5.37204638 + yy * 7.41032944, 25.79936544 + xx * 7.50658174
    values = np.stack([
        map_coordinates(gaussian_filter(rgb[..., c], 0.4), [y, x], order=1)
        for c in range(3)
    ], -1)
    r, g, b = np.moveaxis(values, -1, 0)
    white = (g > 125) & (b > 125) & white_sites
    red = (r > 150) & (r > g * 1.5) & ~white_sites
    drum = red.astype(np.uint8) | (white.astype(np.uint8) << 1)
    source = json.loads((ASSETS / "batch_art.json").read_text(encoding="utf-8"))
    sequence = DotSequence(source["sequences"]["dynamics"])
    raw = sequence.at(0.4, loop=False)
    speaker = np.zeros((32, 64), np.uint8)
    diagonal = np.array([[1, 0, 1], [0, 0, 0], [1, 0, 1]])
    corrections = {}
    for bit, sites in ((1, ~white_sites), (2, white_sites)):
        mask = (raw & bit) > 0
        neighbours = convolve(mask.astype(int), diagonal, mode="constant")
        repaired = mask | ((neighbours == 4) & sites)
        corrections[str(bit)] = int(np.count_nonzero(repaired != mask))
        speaker[repaired] |= bit
    data = {
        "version": 1,
        "shape": [32, 64],
        "source": {
            "drumming": "user attachment 2, registered optical cores; circular hole repaired at render",
            "drum_grid": {"origin_xy": [25.79936544, 5.37204638], "pitch_xy": [7.50658174, 7.41032944]},
            "dynamics": "Instagram normal exposure at 128.7 s; isolated same-colour holes filled",
            "speaker_filled_sites": corrections,
            "motion": "Audio-driven geometry; factory band assignment remains an approximation",
        },
        "drumming": ["".join(map(str, row)) for row in drum],
        "dynamics": ["".join(map(str, row)) for row in speaker],
    }
    (ASSETS / "musical_art.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(data["source"]))


if __name__ == "__main__":
    main()
