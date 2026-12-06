"""Prepare a corrected MJH-reference headphone dot master before app approval.

The supplied photograph was enhanced by Gemini. Its visible dot centres guide
this provisional reconstruction; it is not a factory ROM or verified movie.
No runtime asset, display preference or audio setting is modified here.
"""

import hashlib
import json
import os
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from review_dpx9000_effects import rectify, save
from scipy.ndimage import center_of_mass, label
from scipy.optimize import least_squares
from scipy.spatial import cKDTree

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/mjh_headphones"
DOWNLOADS = Path("C:/Users/34gtr/Downloads")
INPUT = DOWNLOADS / "untitled.png"
PHOTO = DOWNLOADS / "Gemini_Generated_Image_w5blm2w5blm2w5bl.jpg"
INITIAL_QUAD = [(582, 418), (2146, 416), (2146, 1232), (582, 1234)]
YY, XX = np.indices((32, 64))
WHITE_SITES = (XX + YY) % 2 == 0
PALETTE = np.array([(0, 0, 0), (255, 59, 48), (255, 255, 255)], np.uint8)


def original_path(path):
    """Reuse the preserved original when the user's Downloads copy has moved."""
    return path if path.is_file() else OUT / "user_originals" / path.name


def read_image(path):
    """Read original RGB bytes for analysis without recompressing the input."""
    return pygame.surfarray.array3d(pygame.image.load(path)).transpose(1, 0, 2)


def components(rgb):
    """Find separated red/white emitter cores, not their photographic bloom."""
    r, g, b = np.moveaxis(rgb.astype(float), -1, 0)
    y, x = np.indices(r.shape)
    roi = (x > 560) & (x < 2190) & (y > 400) & (y < 1240)
    result = []
    for bit, mask in (
        (1, (r > 195) & (r - g > 75) & (r - b > 75)),
        (2, (g > 205) & (b > 170) & (r > 190)),
    ):
        regions, _ = label(mask & roi)
        areas = np.bincount(regions.ravel())
        ids = np.flatnonzero((areas > 20) & (areas < 500))
        ids = ids[ids > 0]
        centres = np.asarray(center_of_mass(mask, regions, ids))
        result.append((bit, centres[:, ::-1]))
    return result


def register(points):
    """Calibrate one global projective grid from emitter positions, not silhouettes."""
    quad = np.asarray(INITIAL_QUAD, float)
    for _ in range(5):
        y, x = coordinates(quad, 64, 32)
        pairs = []
        for bit, observed in points:
            sites = WHITE_SITES if bit == 2 else ~WHITE_SITES
            rows, columns = np.nonzero(sites)
            predicted = np.column_stack((x[sites], y[sites]))
            distance, indexes = cKDTree(predicted).query(observed)
            keep = distance < 16
            pairs.append((rows[indexes[keep]], columns[indexes[keep]], observed[keep]))

        def residual(flat_quad, bound_pairs=tuple(pairs)):
            """Measure centre error under the same homography for every graphic part."""
            py, px = coordinates(flat_quad.reshape(4, 2), 64, 32)
            return np.concatenate(
                [
                    np.column_stack((px[row, col], py[row, col])) - actual
                    for row, col, actual in bound_pairs
                ]
            ).ravel()

        fit = least_squares(
            residual,
            quad.ravel(),
            loss="soft_l1",
            f_scale=2,
            bounds=(np.asarray(INITIAL_QUAD).ravel() - 40, np.asarray(INITIAL_QUAD).ravel() + 40),
        )
        quad = fit.x.reshape(4, 2)
    return quad


def point_table(points, quad):
    """Assign each detected core to the matching physical colour checkerboard."""
    y, x = coordinates(quad, 64, 32)
    table = np.zeros((32, 64), np.uint8)
    observations = []
    for bit, actual in points:
        sites = WHITE_SITES if bit == 2 else ~WHITE_SITES
        row, col = np.nonzero(sites)
        predicted = np.column_stack((x[sites], y[sites]))
        distance, index = cKDTree(predicted).query(actual)
        keep = distance < 12
        table[row[index[keep]], col[index[keep]]] = bit
        observations.append(
            {
                "colour": bit,
                "components": len(actual),
                "assigned": int(keep.sum()),
                "median_distance_px": float(np.median(distance[keep])),
                "p95_distance_px": float(np.percentile(distance[keep], 95)),
                "rejected": actual[~keep].round(3).tolist(),
            }
        )
    return table, observations


def pixel_surface(table, scale):
    """Render exact three-colour square cells; no filter or alpha can change a dot."""
    surface = pygame.surfarray.make_surface(PALETTE[table].transpose(1, 0, 2))
    return pygame.transform.scale(surface, (64 * scale, 32 * scale))


def optical_surface(table):
    """Show a sharp core overlay against the photo without tracing the glow."""
    surface = pygame.Surface((1280, 640))
    surface.fill((0, 0, 0))
    for row, col in np.argwhere(table > 0):
        pygame.draw.circle(
            surface, tuple(PALETTE[table[row, col]]), (col * 20 + 10, row * 20 + 10), 6
        )
    return surface


def render_proposal(table):
    """Use the real Pygame renderer offline, without installing a new app mode."""
    config, image_path = load_reference()
    scene = load_character_scene(image_path.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, image_path, character_scene=scene)
    visual = Visual9000(
        Info9000(kind="dsp_proposal", text="Club Disco"),
        red=(table == 1).astype(np.float32),
        white=(table == 2).astype(np.float32),
        effect="proposal_only",
    )
    canvas = renderer.canvas([0] * config.band_count, visual=visual)
    pygame.image.save(canvas, str(OUT / "club_disco_pygame_proposal.png"))


def main():
    """Preserve originals, export the master and save comparison evidence only."""
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    originals = OUT / "user_originals"
    originals.mkdir(exist_ok=True)
    inputs = [original_path(path) for path in (INPUT, PHOTO)]
    for path in inputs:
        destination = originals / path.name
        if path.resolve() != destination.resolve():
            destination.write_bytes(path.read_bytes())
    source = read_image(inputs[0])
    if source.shape != (256, 512, 3):
        raise ValueError("Expected the supplied 512x256, 8-pixel-cell master")
    cells = source.reshape(32, 8, 64, 8, 3)
    if np.ptp(cells, axis=(1, 3)).any():
        raise ValueError("The supplied pixel art is not constant within each logical cell")
    pixels = cells[:, 0, :, 0]
    original = np.zeros((32, 64), np.uint8)
    original[pixels[:, :, 1] > 240] = 2
    original[(pixels[:, :, 0] > 240) & (pixels[:, :, 1] < 150)] = 1
    photo = read_image(inputs[1])
    points = components(photo)
    quad = register(points)
    table, observations = point_table(points, quad)
    assert not np.any((table == 1) & WHITE_SITES)
    assert not np.any((table == 2) & ~WHITE_SITES)
    assert set(np.unique(table)) == {0, 1, 2}
    for scale in (1, 8, 16):
        pygame.image.save(
            pixel_surface(table, scale),
            str(OUT / f"headphones_corrected_{64 * scale}x{32 * scale}.png"),
        )
    aid = rectify(photo, quad, (1280, 640))
    save(aid, OUT / "photo_rectified_aid.png")
    cores = pygame.surfarray.array3d(optical_surface(table)).transpose(1, 0, 2)
    overlay = ((aid.astype(float) + cores) / 2).astype(np.uint8)
    save(overlay, OUT / "photo_corrected_overlay.png")
    font = pygame.font.SysFont("meiryo", 18)
    sheet = pygame.Surface((3 * 640, 350))
    sheet.fill((0, 0, 0))
    for i, (name, image) in enumerate(
        (
            ("Original supplied pixel art", pixel_surface(original, 10)),
            ("Corrected 64x32 candidate", pixel_surface(table, 10)),
            ("Photo / core overlay", pygame.surfarray.make_surface(overlay.transpose(1, 0, 2))),
        )
    ):
        sheet.blit(font.render(name, True, (235, 245, 245)), (i * 640 + 5, 0))
        sheet.blit(
            pygame.transform.smoothscale(image, (640, 320)) if i == 2 else image, (i * 640, 28)
        )
    pygame.image.save(sheet, str(OUT / "correction_comparison.png"))
    render_proposal(table)
    report = {
        "status": "Provisional corrected static reference; not installed",
        "source_provenance": "User confirmed a real photograph enhanced by Gemini",
        "shape": [32, 64],
        "quad_xy": quad.round(4).tolist(),
        "observations": observations,
        "original_wrong_colour_parity": {
            "red": int(np.count_nonzero((original == 1) & WHITE_SITES)),
            "white": int(np.count_nonzero((original == 2) & ~WHITE_SITES)),
        },
        "corrected_colour_counts": {
            "red": int(np.count_nonzero(table == 1)),
            "white": int(np.count_nonzero(table == 2)),
        },
        "changed_cells": int(np.count_nonzero(table != original)),
        "row_encoding": "0 unlit, 1 red, 2 white; row-major 32 rows x 64 columns",
        "rows": ["".join(str(v) for v in row) for row in table],
        "factory_animation_verified": False,
        "factory_mode_identification": "Club Disco confirmed in both retained source videos",
        "factory_video_sections": {
            "youtube": "iz669ZA5A7g, named Club Disco at 96.5 to 99.5 seconds",
            "instagram": "DWCE1yeE2ra, named Club Disco at 54.5 to 60 seconds",
        },
        "proposal_render": "Real ReferenceRenderer canvas; offline, no runtime installation",
        "runtime_modified": False,
        "inputs_sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs
        },
    }
    (OUT / "headphones_corrected.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                key: report[key]
                for key in (
                    "shape",
                    "original_wrong_colour_parity",
                    "corrected_colour_counts",
                    "changed_cells",
                    "observations",
                )
            }
        )
    )
    pygame.quit()


if __name__ == "__main__":
    main()
