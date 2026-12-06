"""Pack a clean photographic skin while locking geometry to the real photograph.

Generated restoration supplies a smooth illumination/color guide only. Its
redrawn lettering is never adopted. Original photo luminance supplies every
fixed-graphic silhouette, including the dark letters in filled badges.
"""

import argparse
import hashlib
import json
import os
import shutil

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from scipy.ndimage import distance_transform_edt, gaussian_filter

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx910 import ASSETS

REPORT = PROJECT_ROOT / "reports/reference_910/skin_quality"
SOURCE = PROJECT_ROOT / "docs/reference/dpx910/skin/source_front.png"
GUIDE = PROJECT_ROOT / "docs/reference/dpx910/skin/illumination_guide.png"
REGIONS = PROJECT_ROOT / "docs/reference/dpx910/fixed_regions.json"


def read_rgb(path, size):
    """Read a source at the measured panel scale without fitting separate glyphs."""
    image = pygame.image.load(str(path))
    if image.get_size() != size:
        image = pygame.transform.smoothscale(image, size)
    return pygame.surfarray.array3d(image).transpose(1, 0, 2).astype(float)


def save_rgb(path, rgb):
    """Write one packed renderer asset in row/column image order."""
    pygame.image.save(
        pygame.surfarray.make_surface(
            np.rint(np.clip(rgb, 0, 255)).astype(np.uint8).transpose(1, 0, 2)
        ),
        str(path),
    )


def photo_patch(source, guide, rect, *, contrast=None, scale=1):
    """Extract a continuous emitter; never multiply its core by a chroma cutoff."""
    x, y, w, h = rect
    original = source[y : y + h, x : x + w]
    enhanced = guide[y : y + h, x : x + w]
    green = original[..., 1]
    low, high = np.percentile(green, (15, 95))
    # Local glass/reflection level and lit core are calibrated per component.
    # The old global chroma threshold cut bright white cores and negative text.
    alpha = np.clip((green - low) / max(1, high - low), 0, 1)
    alpha[alpha < 0.15] = 0
    chroma = np.maximum(
        original[..., 1] - original[..., 0],
        np.minimum(original[..., 0], original[..., 1]) - original[..., 2],
    )
    # Chroma identifies nearby emitters only; it never multiplies the lit
    # stroke itself. This keeps white cores and the original negative letters,
    # while rejecting broad neutral reflections between the frequency words.
    if contrast is None:
        contrast = source[..., 1] - gaussian_filter(source[..., 1], (4 * scale, 8 * scale))
    local = contrast[y : y + h, x : x + w]
    core = ((chroma > 65) & (alpha > 0.45)) | ((local > 10) & (alpha > 0.65))
    distance = distance_transform_edt(~core)
    alpha[distance > 4 * scale] = 0
    nearest = distance_transform_edt(~core, return_distances=False, return_indices=True)
    tint = original / np.maximum(original[..., 1:2], 1) * 236
    tint = tint[nearest[0], nearest[1]]
    tint = gaussian_filter(tint, (0.8 * scale, 0.8 * scale, 0))
    # Only the enhanced color at bright cores is used. Its new font outlines
    # cannot enter the matte or alter any original source-letter position.
    enhanced_tint = enhanced / np.maximum(enhanced[..., 1:2], 1) * 236
    enhanced_tint = enhanced_tint[nearest[0], nearest[1]]
    enhanced_tint = gaussian_filter(enhanced_tint, (2 * scale, 2 * scale, 0))
    tint = np.clip(tint * 0.9 + enhanced_tint * 0.1, 0, 255)
    tint[..., 1] = 236
    return alpha[..., None] * tint, alpha, [float(low), float(high)]


def build(destination):
    """Generate a proposal first; runtime publication is an explicit separate step."""
    destination.mkdir(parents=True, exist_ok=True)
    profile = json.loads((ASSETS / "profile.json").read_text(encoding="utf-8"))
    scale = 1.5
    source = read_rgb(SOURCE, (2400, 1116))
    guide = read_rgb(GUIDE, (2400, 1116))
    contrast = source[..., 1] - gaussian_filter(source[..., 1], (6, 12))
    # Keep the measured unlit matrix and the existing upper-field background.
    level = (source @ np.array([0.2, 0.6, 0.2])) * 0.075
    base = level[..., None] * (0.75, 1, 0.95)
    xx, yy = np.meshgrid(np.arange(2400), np.arange(203))
    top = np.full((203, 2400, 3), (3, 6, 7), float)
    dots = ((xx / scale % 6) < 2) & ((yy / scale % 6) < 2)
    top[dots] = (9, 16, 16)
    base[:203] = top
    colors = np.zeros((len(profile["symbols"]) * 150, 270, 3))
    masks = np.zeros_like(colors)
    calibrations = {}
    fixed_regions = json.loads(REGIONS.read_text(encoding="utf-8"))["regions"]
    dim_regions = [r for r in fixed_regions if r.get("always_dim", False)]
    dim_calibrations = {}
    for region in dim_regions:
        rx, ry, rw, rh = [round(value * scale) for value in region["rect"]]
        original = source[ry : ry + rh, rx : rx + rw, 1]
        low, high = np.percentile(original, (20, 95))
        dim = np.clip((original - low) / max(1, high - low), 0, 1)
        base[ry : ry + rh, rx : rx + rw] = dim[..., None] * (16, 19, 17)
        dim_calibrations[region["name"]] = {
            "rect": [rx, ry, rw, rh],
            "green_levels": [float(low), float(high)],
        }
    hd_symbols = {}
    for name, details in profile["symbols"].items():
        rect = [round(value * scale) for value in details["rect"]]
        x, y, w, h = rect
        patch, alpha, levels = photo_patch(source, guide, rect, contrast=contrast, scale=scale)
        if name.startswith("arc_"):
            side = name.split("_")[1]
            for key, other in profile["symbols"].items():
                if not key.startswith(f"side_{side}_"):
                    continue
                bx, by, bw, bh = [round(value * scale) for value in other["rect"]]
                x0, y0, x1, y1 = max(x, bx), max(y, by), min(x + w, bx + bw), min(y + h, by + bh)
                if x1 > x0 and y1 > y0:
                    alpha[y0 - y : y1 - y, x0 - x : x1 - x] = 0
                    patch[y0 - y : y1 - y, x0 - x : x1 - x] = 0
        # These words are dark in P1. Preserve their continuous photographic
        # shape dimly, rather than selecting random yellow flecks as lit text.
        for region in dim_regions:
            rx, ry, rw, rh = [round(value * scale) for value in region["rect"]]
            if not (x <= rx and y <= ry and rx + rw <= x + w and ry + rh <= y + h):
                continue
            alpha[ry - y : ry - y + rh, rx - x : rx - x + rw] = 0
            patch[ry - y : ry - y + rh, rx - x : rx - x + rw] = 0
        ax, ay, aw, ah = [round(value * scale) for value in details["atlas"]]
        colors[ay : ay + ah, ax : ax + aw] = patch
        masks[ay : ay + ah, ax : ax + aw] = alpha[..., None] * 255
        calibrations[name] = {"rect": rect, "green_levels": levels}
        hd_symbols[name] = {"rect": rect, "atlas": [ax, ay, aw, ah]}
    legend_rect = [round(value * scale) for value in [260, 601, 1100, 52]]
    legend, _alpha, levels = photo_patch(source, guide, legend_rect, contrast=contrast, scale=scale)
    # The wide legacy crop reached into the FM bracket below the captions.
    # Keep only the nine measured words (plus their small optical halo).
    legend_support = np.zeros(legend.shape[:2], bool)
    lx, ly, lw, lh = legend_rect
    for region in fixed_regions:
        if not region["name"].startswith("frequency_"):
            continue
        rx, ry, rw, rh = [round(value * scale) for value in region["rect"]]
        pad = 3
        x0, y0 = max(0, rx - lx - pad), max(0, ry - ly - pad)
        x1, y1 = min(lw, rx - lx + rw + pad), min(lh, ry - ly + rh + pad)
        legend_support[y0:y1, x0:x1] = True
    legend[~legend_support] = 0
    calibrations["frequency"] = {"rect": legend_rect, "green_levels": levels}
    for name, rgb in (
        ("symbol_colors", colors),
        ("symbols", masks),
        ("frequency", legend),
        ("skin_off", base),
    ):
        save_rgb(destination / (name + "_hd.png"), rgb)
        hd = pygame.surfarray.make_surface(
            np.rint(np.clip(rgb, 0, 255)).astype(np.uint8).transpose(1, 0, 2)
        )
        pygame.image.save(
            pygame.transform.smoothscale(
                hd, (round(hd.get_width() / scale), round(hd.get_height() / scale))
            ),
            str(destination / (name + ".png")),
        )
    for name in (
        "profile.json",
        "reference.png",
        "cell_masks.png",
        "glyphs.json",
        "numerals.png",
        "font_dot.png",
        "dsp_logo.png",
        "mode_examples.json",
    ):
        shutil.copy2(ASSETS / name, destination / name)
    manifest = {
        "version": 1,
        "scale": scale,
        "canvas": [2400, 1116],
        "symbols": hd_symbols,
        "frequency_rect": legend_rect,
        "source": str(SOURCE.relative_to(PROJECT_ROOT)),
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "guide": str(GUIDE.relative_to(PROJECT_ROOT)),
        "guide_sha256": hashlib.sha256(GUIDE.read_bytes()).hexdigest(),
        "geometry": "Unchanged real-photo coordinates; generated glyph silhouettes rejected",
        "calibrations": calibrations,
        "dim_calibrations": dim_calibrations,
        "dim_regions": [r["name"] for r in dim_regions],
        "color_guide_fraction": 0.1,
    }
    (destination / "photo_quality.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def apply_assets(destination):
    """Publish reviewed photographic assets without touching geometry or numbers."""
    for name in (
        "symbol_colors.png",
        "symbols.png",
        "frequency.png",
        "skin_off.png",
        "symbol_colors_hd.png",
        "frequency_hd.png",
        "skin_off_hd.png",
        "photo_quality.json",
    ):
        shutil.copy2(destination / name, ASSETS / name)


def main():
    """Build a reviewable alternative without overwriting active application images."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    manifest = build(REPORT / "proposed_assets")
    if args.apply:
        apply_assets(REPORT / "proposed_assets")
    print(json.dumps({"components": len(manifest["calibrations"]), "published": args.apply}))
    pygame.quit()


if __name__ == "__main__":
    main()
