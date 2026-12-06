"""Calibrate the 910MD skin against P1, retaining measured masks and source provenance."""

import hashlib
import json
import os
import subprocess

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import gaussian_filter, gaussian_filter1d, maximum_filter, uniform_filter
from scipy.signal import find_peaks

from car_dsp_lab.common.paths import PROJECT_ROOT

RESEARCH = PROJECT_ROOT / "reports/reference_910/research"
ASSETS = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx910"
REPORT = PROJECT_ROOT / "reports/reference_910"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_rgb(path, a):
    pygame.image.save(
        pygame.surfarray.make_surface(np.clip(a, 0, 255).astype(np.uint8).transpose(1, 0, 2)),
        str(path),
    )


def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    photo = pygame.transform.smoothscale(
        pygame.image.load(str(RESEARCH / "rectified/ameba_close_display_front.png")), (1600, 744)
    )
    rgb = pygame.surfarray.array3d(photo).transpose(1, 0, 2).astype(float)
    gray = rgb.mean(2)
    score = uniform_filter(gray, (3, 17)) - uniform_filter(gray, (13, 37))
    xp = gaussian_filter1d(np.maximum(score[205:605], 0).mean(0), 2)
    xs = find_peaks(xp[265:1345], distance=40, prominence=1)[0] + 265
    yp = gaussian_filter1d(score[205:608, xs].mean(1), 0.5)
    ys = find_peaks(yp, distance=12, prominence=1)[0] + 205
    if len(xs) != 18 or len(ys) != 26:
        raise ValueError(f"Photo lattice needs review: {len(xs)}x{len(ys)}")
    cells, masks, centers = [], [], []
    for row, cy in enumerate(ys):
        for col, cx in enumerate(xs):
            # Locate the actual short horizontal emitter, not a generic manual rectangle.
            local = score[cy - 5 : cy + 6, cx - 6 : cx + 7]
            dy, dx = np.unravel_index(local.argmax(), local.shape)
            py, px = int(cy + dy - 5), int(cx + dx - 6)
            patch = rgb[py - 12 : py + 12, px - 24 : px + 24]
            value = patch.mean(2)
            base = uniform_filter(value, (11, 35))
            core = np.maximum(0, value - base)
            yy, xx = np.indices(core.shape)
            core *= (abs(yy - 12) <= 3.5) & (abs(xx - 24) <= 16)
            normalizer = max(1, np.percentile(core[9:16, 10:39], 96))
            mask = np.clip(core / normalizer, 0, 1)
            # Unlit P1 strokes are thinner than lit P5 emitters. Expand only
            # vertically for the provisional emission bloom, preserving centers.
            mask = gaussian_filter(
                0.5 * maximum_filter(mask, size=(3, 1)) + 0.5 * maximum_filter(mask, size=(5, 1)),
                0.45,
            )
            mask = np.clip(mask + 0.20 * gaussian_filter(mask, 1.2), 0, 1)
            cells.append([row, col, px - 24, py - 12, 48, 24])
            masks.append(mask)
            centers.append([px, py])
    atlas = np.zeros((26 * 24, 18 * 48, 3))
    for cell, mask in zip(cells, masks):
        row, col = cell[:2]
        atlas[row * 24 : (row + 1) * 24, col * 48 : (col + 1) * 48] = mask[..., None] * 255
    save_rgb(ASSETS / "cell_masks.png", atlas)

    # All permanently photographed light is neutral/dim in the base; top text is removed.
    level = (rgb @ np.array([0.2, 0.6, 0.2])) * 0.075
    base = level[..., None] * (0.75, 1, 0.95)
    xx, yy = np.meshgrid(np.arange(1600), np.arange(135))
    top = np.full((135, 1600, 3), (3, 6, 7), float)
    dots = ((xx % 6) <= 1) & ((yy % 6) <= 1)
    top[dots] = (9, 16, 16)
    base[:135] = top
    save_rgb(ASSETS / "skin_off.png", base)
    pygame.image.save(photo, str(ASSETS / "reference.png"))

    sprites, sprite_masks, sprite_colors = {}, [], []
    chroma = np.maximum(
        rgb[..., 1] - rgb[..., 0], np.minimum(rgb[..., 0], rgb[..., 1]) - rgb[..., 2]
    )
    contrast = gray - gaussian_filter(gray, 6)
    # White emitter cores have little chroma. Local contrast retains those cores
    # while suppressing the broad brown reflection on the daylight reference.
    light_mask = np.maximum(
        np.clip((chroma - 65) / 90, 0, 1),
        np.clip((contrast - 5) / 32, 0, 1) * (chroma > 23) * (rgb[..., 1] > 145),
    )

    def part(name, rect, *, neutral=False):
        x, y, w, h = map(int, rect)
        mask = light_mask[y : y + h, x : x + w].copy()
        mask = np.clip(mask + 0.12 * gaussian_filter(mask, 0.8), 0, 1)
        if name.startswith("arc_"):
            # A rectangular arc crop can also contain the tip of an outer bar.
            # Remove those pixels here so closing a side mask actually turns
            # the whole bar off; the decorative arcs must not bypass it.
            side = name.split("_")[1]
            for key, value in sprites.items():
                if not key.startswith(f"side_{side}_"):
                    continue
                bx, by, bw, bh = value["rect"]
                x0, y0 = max(x, bx), max(y, by)
                x1, y1 = min(x + w, bx + bw), min(y + h, by + bh)
                if x1 > x0 and y1 > y0:
                    mask[y0 - y : y1 - y, x0 - x : x1 - x] = 0
        index = len(sprite_masks)
        sprite_masks.append(mask)
        sprite_colors.append(rgb[y : y + h, x : x + w] * mask[..., None])
        sprites[name] = {"rect": [x, y, w, h], "atlas": [0, index * 100, w, h]}

    for side in ("left", "right"):
        for i in range(17):
            expected = 265 + 18.25 * i if side == "left" else 258 + 18.3 * i
            x0, x1 = (14, 132) if side == "left" else (1468, 1590)
            line = np.maximum(chroma[int(expected) - 7 : int(expected) + 8, x0:x1] - 25, 0).sum(1)
            weights = line / (max(1, line.sum()))
            cy = round(expected - 7 + np.dot(np.arange(15), weights))
            t = ((i - 8) / 8) ** 2
            left, right = round(17 + 24 * t), round(62 + 66 * t)
            if side == "right":
                right += round(12 * max(0, (i - 8) / 8))
            rect = (
                [left - 3, cy - 8, right - left + 6, 17]
                if side == "left"
                else [1600 - right - 3, cy - 8, right - left + 6, 17]
            )
            part(f"side_{side}_{i}", rect)
    arc_rects = [
        [178, 216, 53, 33],
        [142, 246, 48, 34],
        [106, 278, 49, 39],
        [81, 317, 42, 44],
        [69, 360, 31, 48],
        [70, 409, 33, 47],
        [85, 454, 42, 47],
        [106, 499, 48, 40],
        [139, 535, 95, 65],
    ]
    for side in ("left", "right"):
        for i, rect in enumerate(arc_rects):
            x, y, w, h = rect
            if side == "right":
                x = 1600 - x - w
                y -= 6
            part(f"arc_{side}_{i}", [x, y, w, h])
    fixed = {
        "close_left": [43, 217, 137, 34],
        "close_right": [1420, 210, 139, 38],
        "open_left": [42, 564, 133, 39],
        "open_right": [1426, 560, 135, 39],
        "front_left": [145, 292, 107, 37],
        "front_right": [1343, 286, 111, 40],
        "rear_left": [140, 482, 117, 46],
        "rear_right": [1340, 480, 117, 44],
        "seat_left": [157, 329, 81, 56],
        "seat_right": [1360, 323, 81, 58],
        "lr_left": [100, 390, 152, 44],
        "lr_right": [1341, 385, 153, 45],
        "dsp": [190, 638, 141, 91],
        "loudness": [420, 644, 162, 79],
        "repeat": [580, 644, 160, 79],
        "scan": [741, 644, 158, 79],
        "random": [900, 644, 157, 79],
        "tuner": [1420, 591, 93, 43],
        "source": [1441, 628, 151, 99],
    }
    for name, rect in fixed.items():
        part(name, rect)
    # Frequency legend is wider than the small component atlas.
    legend = np.zeros((52, 1100, 3))
    patch = rgb[601:653, 260:1360]
    alpha = light_mask[601:653, 260:1360]
    legend = alpha[..., None] * (235, 203, 57)
    save_rgb(ASSETS / "frequency.png", legend)
    sprite_atlas = np.zeros((len(sprite_masks) * 100, 180, 3))
    for i, mask in enumerate(sprite_masks):
        h, w = mask.shape
        sprite_atlas[i * 100 : i * 100 + h, :w] = mask[..., None] * 255
    save_rgb(ASSETS / "symbols.png", sprite_atlas)
    color_atlas = np.zeros_like(sprite_atlas)
    for i, patch in enumerate(sprite_colors):
        h, w = patch.shape[:2]
        color_atlas[i * 100 : i * 100 + h, :w] = patch
    save_rgb(ASSETS / "symbol_colors.png", color_atlas)

    examples = read_json(RESEARCH / "layout/mode_example_cells.json")
    (ASSETS / "mode_examples.json").write_text(
        json.dumps(examples, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    observed = ASSETS / "observed"
    observed.mkdir(exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(RESEARCH / "motion/bench_loud_0-6s_front_10fps.gif"),
            "-frames:v",
            "60",
            "-q:v",
            "3",
            str(observed / "%03d.jpg"),
        ],
        check=True,
    )
    profile = {
        "version": 1,
        "canvas": [1600, 744],
        "cells": cells,
        "rows": 26,
        "columns": 18,
        "info_roi": [20, 8, 1560, 131],
        "info_grid": [256, 21],
        "symbols": sprites,
        "info_tuner_columns": [2, 16, 34, 49, 82, 98, 113, 130, 144, 157, 168],
        "frequencies": [60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000],
        "approximation": {
            "pair_columns_share_signal": True,
            "attack_s": 0.08,
            "release_s": 0.35,
            "peak_hold_s": 0.45,
            "peak_fall_rows_per_s": 12,
            "scroll_dots_per_s": 18,
            "pause_blink_period_s": 1.0,
            "demo_dwell_s": 4,
            "color_split_row": 15,
            "scroll_start_delay_s": 0.7,
            "volume_display_s": 1.5,
            "eq_row_mapping": [24, 22, 20, 18, 16, 14, 13, 11, 9, 7, 5, 3, 1],
            "cell_colors": [[163, 231, 111], [242, 204, 99], [102, 234, 217]],
            "text_color": [126, 239, 210],
            "text_dot_radius_px": 3.4,
            "text_dot_style": "flat_core",
            "text_dot_offset_px": [2, 0],
            "emission_vertical_expansion_px": 1.5,
            "panel_mapping": "closed=17 lit, open=0 lit; linear software approximation",
        },
        "opening_sequence": None,
        "opening_duration_s": None,
        "opening_trigger_conditions": None,
        "provenance": {
            "geometry": "P1 photo measured 18x26; printed p.46 is initial reference only",
            "motion": "User approved procedural approximation 2026-11-06, not manufacturer timing",
            "observed": "60 actual GIF frames at 10 fps; analyzer-fault unit, silent, not normal-motion truth",
            "reference_sha256": hashlib.sha256((ASSETS / "reference.png").read_bytes()).hexdigest(),
        },
    }
    (ASSETS / "profile.json").write_text(
        json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    manual = read_json(RESEARCH / "layout/layout_from_manual.json")
    old = np.array(manual["bar_rectangles_canvas"])
    old = old[np.lexsort((old[:, 0], old[:, 1]))]
    oldcenters = (old[:, :2] + old[:, 2:]) / 2
    calibrated = np.array(centers)
    for name, points in [("iteration_01_manual", oldcenters), ("iteration_02_photo", calibrated)]:
        review = photo.copy()
        for px, py in points:
            pygame.draw.circle(review, (255, 60, 180), (round(px), round(py)), 3, 1)
        pygame.image.save(review, str(REPORT / f"{name}.png"))
    report = {
        "cells": len(cells),
        "columns": xs.tolist(),
        "rows": ys.tolist(),
        "manual_to_photo_center_rmse_px": float(np.sqrt(np.mean((oldcenters - calibrated) ** 2))),
        "mask_counts": len(sprites),
        "observed_frames": 60,
    }
    (REPORT / "calibration.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    from build_dpx910_font import build_font_assets

    build_font_assets()
    from build_dpx910_photo import apply_assets, build

    build(REPORT / "skin_quality/proposed_assets")
    apply_assets(REPORT / "skin_quality/proposed_assets")
    from build_dpx910_selected import build as build_selected

    build_selected()


if __name__ == "__main__":
    main()
