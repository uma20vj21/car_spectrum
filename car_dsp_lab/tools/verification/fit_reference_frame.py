"""Fit red-frame geometry, recording baseline and improvement instead of claiming pixel identity."""

import argparse
import itertools
import json
import os
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from study_reference_video import FOLDER, frame_box, rectify, save_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.models.reference_frame import FrameProfile, frame_mask
from car_dsp_lab.views.reference_view import ReferenceRenderer


def target(second):
    raw = pygame.surfarray.array3d(pygame.image.load(str(FOLDER / f"frame_{second}.png")))
    raw = raw.transpose(1, 0, 2)[210:480, 400:880]
    box = frame_box(raw)
    rgb = rectify(raw, box).astype(float)
    r, g, b = rgb.transpose(2, 0, 1)
    score = np.maximum(0, r - 0.6 * g - 0.6 * b)
    # Half-maximum emitter cores exclude camera bloom that otherwise bridges a cut.
    red = score.reshape(32, 6, 64, 6).max(axis=(1, 3)) > score.max() * 0.5
    white = (np.minimum(g, b) - 0.4 * r).reshape(32, 6, 64, 6).max(axis=(1, 3)) > 95
    return rgb, red, ~white


def metrics(predicted, truth, valid):
    intersection = np.count_nonzero(predicted & truth & valid)
    union = np.count_nonzero((predicted | truth) & valid)
    return intersection / max(1, union)


def overlay(rgb, truth, predicted, valid):
    background = rgb.copy() * 0.3
    red = np.repeat(np.repeat(truth & valid, 6, 0), 6, 1)
    green = np.repeat(np.repeat(predicted & valid, 6, 0), 6, 1)
    background[red] += np.array([160, 0, 110])
    background[green] += np.array([0, 160, 110])
    return np.clip(background, 0, 255).astype(np.uint8)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--update-profile", action="store_true")
    parser.add_argument(
        "--output", type=Path, default=PROJECT_ROOT / "reports/reference_9000/live_revision"
    )
    args = parser.parse_args()
    folder = args.output
    folder.mkdir(parents=True, exist_ok=True)
    report = {}
    profile_path = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/frame_motion.json"
    profile_data = json.loads(profile_path.read_text(encoding="utf-8"))
    profile = FrameProfile()
    config, image = load_reference()
    renderer = ReferenceRenderer(config, image)
    pygame.font.init()
    font = pygame.font.SysFont("meiryo", 16)
    comparison = pygame.Surface((1152, 460))
    comparison.fill((5, 8, 12))
    for second in (25, 26):
        rgb, truth, valid = target(second)
        baseline = frame_mask(64, 32, 8, 4, 3, 0, 0)
        rounds = [{"name": "baseline", "iou": metrics(baseline, truth, valid)}]
        save_rgb(folder / f"overlay_{second}_0.png", overlay(rgb, truth, baseline, valid))
        best = (0, None, None)
        for side, top, bottom, offset, width in itertools.product(
            range(4, 10), range(1, 8), range(1, 6), np.arange(3, 9, 0.5), (0.5, 1, 1.5, 2)
        ):
            mask = frame_mask(64, 32, side, top, bottom, offset, width)
            score = metrics(mask, truth, valid)
            if score > best[0]:
                best = (score, [side, top, bottom, float(offset), width], mask)
        rounds.append({"name": "integer_grid_search", "iou": best[0], "parameters": best[1]})
        save_rgb(folder / f"overlay_{second}_1.png", overlay(rgb, truth, best[2], valid))
        step = 8 if second == 25 else 0
        regular = best[2] if args.update_profile else profile.at(step)
        if args.update_profile:
            profile_data["thick_geometry" if step else "thin_geometry"] = best[1]
            renderer.panel.profile.masks[step] = regular
            renderer.panel.frames.clear()
        rounds.append(
            {
                "name": "straight_symmetric_segments",
                "iou": metrics(regular, truth, valid),
                "scope": "geometric fit, excluding white occlusion; no claim of pixel identity",
            }
        )
        save_rgb(folder / f"overlay_{second}_2.png", overlay(rgb, truth, regular, valid))
        app = pygame.transform.smoothscale(
            renderer.panel.render([0] * renderer.config.band_count, step), (384, 192)
        )
        app_rgb = pygame.surfarray.array3d(app).transpose(1, 0, 2)
        blended = (0.5 * rgb + 0.5 * app_rgb).astype(np.uint8)
        save_rgb(folder / f"overlay_pixels_{second}.png", blended)
        y = 0 if second == 25 else 230
        for col, (title, pixels) in enumerate(
            ((f"{second}s: source", rgb), ("Pygame", app_rgb), ("50% overlay", blended))
        ):
            comparison.blit(font.render(title, True, (215, 225, 235)), (col * 384 + 8, y + 8))
            surface = pygame.surfarray.make_surface(pixels.astype(np.uint8).transpose(1, 0, 2))
            comparison.blit(surface, (col * 384, y + 33))
        report[str(second)] = {
            "iterations": rounds,
            "valid_cells": int(valid.sum()),
            "target_mask": truth.astype(int).tolist(),
        }
        pygame.image.save(
            comparison.subsurface((0, y, 1152, 230)), str(folder / f"comparison_{second}.png")
        )
        print(second, rounds)
    pygame.image.save(comparison, str(folder / "comparison.png"))
    if args.update_profile:
        profile_data["registration"] = (
            "Projective rectification fitted to the four outer red-frame edge lines."
        )
        profile_data["red_core_threshold"] = (
            "50% of maximum R-0.6G-0.6B in each source endpoint; excludes optical bloom."
        )
        profile_path.write_text(json.dumps(profile_data, indent=2), encoding="utf-8")
    (folder / "shape_fit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
