"""Compare real Pygame Club Disco output with held-out original video frames.

Source geometry, timestamps and thresholds are fixed before comparison. No
per-frame image warp, phase search or black-background accuracy is used.
"""

import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_club import QUAD, START
from build_dpx9000_effects import coordinates
from review_dpx9000_effects import occupancy, rectify, save, source_frame
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/mjh_headphones/review"
# Odd frames never used to construct the moving light tables.
INDICES = [1, 5, 9, 13, 21, 35, 49, 65, 79, 95, 101]


def expected_cores(original):
    """Measure held-out native source cores on the one fixed physical lattice."""
    y, x = coordinates(QUAD, 64, 32)
    smooth = gaussian_filter(original.astype(float), (0.35, 0.35, 0))
    samples = [
        np.stack([map_coordinates(smooth[..., c], [y + dy, x + dx], order=1) for c in range(3)], -1)
        for dy, dx in ((0, 0), (-1.2, 0), (1.2, 0), (0, -1.2), (0, 1.2))
    ]
    r, g, b = np.moveaxis(np.max(samples, 0), -1, 0)
    yy, xx = np.indices((32, 64))
    white_sites = (xx + yy) % 2 == 0
    return (
        ~white_sites & (r > 195) & (r - g > 20) & (r - b > 45),
        white_sites & (g > 175) & (b > 150) & (g >= 0.8 * r) & (b >= 0.75 * r),
    )


def score(actual, expected):
    """Compute colour-specific lit-shape F1, with no credit for dark background."""
    tp = int(np.count_nonzero(actual & expected))
    fp = int(np.count_nonzero(actual & ~expected))
    fn = int(np.count_nonzero(~actual & expected))
    return {
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 1.0,
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def main():
    """Run the state machine at 60Hz, then capture only reserved odd observations."""
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    display = Display9000(config)
    display.action("skip")
    display.action("club")
    font = pygame.font.SysFont("meiryo", 16)
    records, rows = [], []
    index_set = {i * 2: i for i in INDICES}
    for tick in range(max(INDICES) * 2 + 1):
        age = tick / 60
        visual = display.tick(age, [10] * 11, 3, np.ones(11))
        if tick not in index_set:
            continue
        index = index_set[tick]
        canvas = renderer.canvas([10] * 11, visual=visual)
        app = pygame.surfarray.array3d(canvas.subsurface(config.center_roi)).transpose(1, 0, 2)
        actual = occupancy(app, "youtube", rendered=True)
        original = source_frame("youtube", START + index / 30)
        expected = expected_cores(original)
        scores = {colour: score(a, e) for colour, a, e in zip(("red", "white"), actual, expected)}
        records.append(
            {
                "source_index": index,
                "timestamp_s": START + index / 30,
                "app_age_s": age,
                "scores": scores,
            }
        )
        aid = rectify(original, QUAD, (config.center_roi[2], config.center_roi[3]))
        overlay = ((aid.astype(float) + app) / 2).astype(np.uint8)
        prefix = f"{index:03d}"
        save(overlay, OUT / f"{prefix}_overlay.png")
        save(aid, OUT / f"{prefix}_reference_aid.png")
        if index in (21, 65, 95):
            pygame.image.save(canvas, str(OUT / f"{prefix}_app.png"))
        row = pygame.Surface((640 * 3, 350))
        for col, (title, rgb) in enumerate(
            (
                ("Reference (denoise / front plane)", aid),
                ("Actual Pygame", app),
                ("50% Overlay", overlay),
            )
        ):
            line = f"{START + index / 30:.4f}s {title}"
            row.blit(font.render(line, True, (230, 240, 240)), (col * 640 + 4, 0))
            image = pygame.surfarray.make_surface(rgb.transpose(1, 0, 2))
            row.blit(pygame.transform.smoothscale(image, (640, 320)), (col * 640, 26))
        pygame.image.save(row, str(OUT / f"{prefix}_comparison.png"))
        rows.append(row)
    minimum = min(colour["f1"] for record in records for colour in record["scores"].values())
    (OUT / "visual_scores.json").write_text(
        json.dumps(
            {
                "conditions": "Fixed homography, nominal timestamp, held-out odd source frames; no phase search",
                "minimum_f1": minimum,
                "all_above_90": minimum >= 0.9,
                "samples": records,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    for start in range(0, len(rows), 4):
        batch = rows[start : start + 4]
        contact = pygame.Surface((1920, len(batch) * 350))
        for i, row in enumerate(batch):
            contact.blit(row, (0, i * 350))
        pygame.image.save(contact, str(OUT / f"contact_{start:02d}.png"))
    print(json.dumps({"samples": len(records), "minimum_f1": minimum, "pass": minimum >= 0.9}))
    pygame.quit()


if __name__ == "__main__":
    main()
