"""Prepare Hall header candidates for specification review, without app changes.

Native optical cores and repeated, registered source exposures provide the
reference. Enlargements aid inspection only. Do not thin the filled floor into
a hollow outline or interpret camera bloom as extra VFD dots.
"""

import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from rebuild_dpx9000_art import HEADER
from review_dpx9000_effects import rectify, source_frame
from scipy.ndimage import find_objects, gaussian_filter, label, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.views.dpx9000_text import Text9000

OUT = PROJECT_ROOT / "reports/reference_9000/hall_header_20261113"
# This is the established 33x17 graphical area used by the adjacent EQ symbol.
QUAD = [(635.4, 288.5), (738.6, 288.5), (738.6, 339.5), (635.4, 339.5)]
TIMES = (90.0, 90.3, 98.0, 99.0, 101.2, 104.8, 109.3, 113.8, 117.1)


def rows(mask):
    """Encode an inspection bitmap; its pixels are not a factory dot-count claim."""
    return ["".join("1" if v else "0" for v in row) for row in mask]


def main():
    """Export source crops, proposed masks and a visibly unadopted layout."""
    OUT.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    sy, sx = coordinates(QUAD, 33, 17)
    samples, words = [], []
    for second in TIMES:
        raw = source_frame("youtube", second)
        smooth = gaussian_filter(raw.astype(float), (0.35, 0.35, 0))
        cores = np.max(
            [
                np.stack(
                    [
                        map_coordinates(smooth[..., c], [sy + dy, sx + dx], order=1)
                        for c in range(3)
                    ],
                    -1,
                )
                for dy, dx in ((0, 0), (-0.25, 0), (0.25, 0), (0, -0.25), (0, 0.25))
            ],
            0,
        )
        samples.append(cores)
        # One fixed plane/crop across all fields; no per-letter warping.
        words.append(rectify(raw, HEADER, (1640, 174))[36:136, 8:180])
    r, g, b = np.moveaxis(np.median(samples, axis=0), -1, 0)
    # The Hall graphic's dark glass is already G~172/B~168 because of
    # reflections. Separate it from measured bright cores (~253/254), rather
    # than reusing the lower EQ-camera threshold or thinning a filled region.
    symbol = (g > 235) & (b > 220) & (g >= r * 0.9)
    word = np.median(words, axis=0)
    mask = (word[..., 1] > 205) & (word[..., 2] > 180) & (word[..., 1] >= word[..., 0] * 0.9)
    yy, xx = np.nonzero(mask)
    mask = mask[yy.min() : yy.max() + 1, xx.min() : xx.max() + 1]
    regions, _ = label(mask, np.ones((3, 3)))
    bounds = []
    for sl in find_objects(regions):
        if sl is not None:
            y, x = sl
            if (y.stop - y.start) * (x.stop - x.start) > 30:
                bounds.append([x.start, y.start, x.stop - x.start, y.stop - y.start])
    payload = {
        "status": "candidate; not installed",
        "source_times_s": TIMES,
        "symbol_quad_xy": QUAD,
        "symbol_grid": [33, 17],
        "symbol_rows": rows(symbol),
        "hall_bitmap_grid": [mask.shape[1], mask.shape[0]],
        "hall_rows": rows(mask),
        "letter_component_bounds_xywh": bounds,
        "limitations": "Registered optical silhouette, not manufacturer ROM/physical-font dot counts",
    }
    (OUT / "candidate.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    font = Text9000()
    candidate = pygame.Surface((1560, 131))
    rgb = mask[..., None] * np.asarray((190, 255, 248), np.uint8)
    image = pygame.surfarray.make_surface(rgb.astype(np.uint8).transpose(1, 0, 2))
    height = round(16 * 131 / 21)
    prefix = pygame.transform.smoothscale(
        image, (round(height * mask.shape[1] / mask.shape[0]), height)
    )
    candidate.blit(prefix, (round(2 * 1560 / 256), round(2 * 131 / 21)))
    padded = np.pad(symbol, ((2, 2), (0, 0)))
    candidate.blit(
        font.points(rows(padded)), (round(35 * 1560 / 256), 0), special_flags=pygame.BLEND_RGB_MAX
    )
    font.word(candidate, "Theater", 72)
    pygame.image.save(candidate, str(OUT / "proposed_header_unadopted.png"))
    scaled = pygame.transform.scale(
        pygame.surfarray.make_surface(
            (symbol[..., None] * np.asarray((190, 255, 248), np.uint8))
            .astype(np.uint8)
            .transpose(1, 0, 2)
        ),
        (792, 408),
    )
    pygame.image.save(scaled, str(OUT / "symbol_core_candidate.png"))
    print(
        json.dumps(
            {
                "symbol_lit": int(symbol.sum()),
                "outer_rows": [int(symbol[0].sum()), int(symbol[-1].sum())],
                "hall_bitmap_grid": payload["hall_bitmap_grid"],
                "letter_bounds": bounds,
            }
        )
    )


if __name__ == "__main__":
    main()
