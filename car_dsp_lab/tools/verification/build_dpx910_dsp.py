"""Build the continuous DSP logotype, retaining its slanted geometric outlines."""

import hashlib

import numpy as np
import pygame


def build_dsp_logo(reference_folder, assets):
    """Fit the restored lime logo into the old word region, preserving its aspect."""
    path = reference_folder / "dsp_restored.png"
    image = pygame.image.load(str(path))
    rgb = pygame.surfarray.array3d(image).transpose(1, 0, 2).astype(float)
    green = rgb[..., 1]
    mask = (green > green.max() * 0.42) & (green - rgb[..., 2] > 50)
    yy, xx = np.where(mask)
    left, right = max(0, int(xx.min()) - 6), min(image.get_width(), int(xx.max()) + 7)
    upper, lower = max(0, int(yy.min()) - 6), min(image.get_height(), int(yy.max()) + 7)
    crop = green[upper:lower, left:right]
    alpha = np.clip((crop / max(1, crop.max()) - 0.035) / 0.965, 0, 1)
    source = pygame.image.load(str(reference_folder / "dsp_reference.png"))
    raw = pygame.surfarray.array3d(source).transpose(1, 0, 2).astype(float)
    bright = raw[..., 1] > raw[..., 1].max() * 0.75
    color = np.median(raw[bright], axis=0)
    color = np.clip(color * 229 / max(1, color[1]), 0, 255)
    patch = pygame.surfarray.make_surface(
        (alpha[..., None] * color).astype(np.uint8).transpose(1, 0, 2)
    )
    width, height = 91, max(1, round(91 * crop.shape[0] / crop.shape[1]))
    target = pygame.Surface((96, 27))
    target.fill((0, 0, 0))
    # Keep the photographed lower baseline, leaving the surrounding arc intact.
    target.blit(pygame.transform.smoothscale(patch, (width, height)), (2, 25 - height))
    pygame.image.save(target, str(assets / "dsp_logo.png"))
    return {
        "file": "dsp_logo.png",
        "relative_rect": [38, 54, 96, 27],
        "restored_ink_box": [left, upper, right - left, lower - upper],
        "target_ink_rect": [2, 25 - height, width, height],
        "color": [round(float(v), 2) for v in color],
        "reference_sha256": hashlib.sha256(
            (reference_folder / "dsp_reference.png").read_bytes()
        ).hexdigest(),
        "restored_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "style": "Continuous illuminated logotype; no dot grid",
    }
