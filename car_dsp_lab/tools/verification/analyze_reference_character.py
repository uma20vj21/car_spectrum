"""Upper-display timing, candidate dot atlas and offscreen Pygame feasibility."""

import argparse
import json
import os
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import center_of_mass, gaussian_filter, label, map_coordinates, maximum_filter
from scipy.stats import linregress
from study_reference_character import FOLDER, PHOTO, TOP, photo_study, text, video_study


def correlation(a, b):
    return float(np.sum(a * b) / np.sqrt(np.sum(a * a) * np.sum(b * b)))


def motion_study(views):
    gray = np.minimum(views[..., 1], views[..., 2]).astype(float)
    background = np.percentile(gray[::10], 15, axis=0)
    moving = np.maximum(0, gray - background)
    features = moving[:, ::3, ::4].reshape(len(views), -1)
    features -= features.mean(axis=0)
    repeats = []
    # Exclude the ending camera fade; repeated layout is not a bit-identical loop.
    for lag in range(180, 231):
        repeats.append(
            {
                "lag_frames": lag,
                "seconds": lag / 30,
                "correlation": correlation(features[20 : 870 - lag], features[20 + lag : 870]),
            }
        )
    best = max(repeats, key=lambda a: a["correlation"])
    regions = {}
    for name, (x0, x1) in {"moon": (110, 170), "pyramid": (815, 900)}.items():
        series = gray[:870, 22:58, x0:x1].mean(axis=(1, 2))
        series -= series.mean()
        candidates = [
            (float(np.corrcoef(series[:-lag], series[lag:])[0, 1]), lag) for lag in range(180, 231)
        ]
        corr, lag = max(candidates)
        regions[name] = {
            "lag_frames": lag,
            "seconds": lag / 30,
            "correlation": corr,
            "scope": "regional brightness including occasional camel occlusion",
        }
    centers = []
    for index in range(208):
        expected = 695 - 63 * index / 30
        xs = np.arange(max(0, int(expected) - 65), min(1024, int(expected) + 65))
        weights = moving[index, 29:68, xs].sum(axis=1)
        centers.append(float(np.sum(xs * weights) / weights.sum()))
    times = np.arange(208) / 30
    fit = linregress(times, centers)
    xx, yy = np.meshgrid(np.arange(-65, 65), np.arange(96))
    sprites = []
    for index in range(208):
        cx = fit.intercept + fit.slope * index / 30
        sprites.append(map_coordinates(moving[index], [yy, xx + cx], order=1))
    feet = np.asarray(sprites)[:, 35:94].reshape(208, -1)
    feet -= feet.mean(axis=0)
    gait = [
        {"frames": lag, "seconds": lag / 30, "correlation": correlation(feet[:-lag], feet[lag:])}
        for lag in range(30, 81)
    ]
    gait_best = max(gait, key=lambda a: a["correlation"])
    sheet = pygame.Surface((1200, 840))
    sheet.fill((4, 6, 10))
    keyframes = [2, 16, 30, 44, 58, 72, 86, 100, 114, 128, 142, 156, 170, 184, 198, 207]
    for k, index in enumerate(keyframes):
        cx = fit.intercept + fit.slope * index / 30
        clip = np.stack(
            [map_coordinates(views[index, :, :, c], [yy, xx + cx], order=1) for c in range(3)],
            axis=2,
        )
        surface = pygame.surfarray.make_surface(clip.astype(np.uint8).transpose(1, 0, 2))
        x, y = k % 4 * 300, k // 4 * 210
        text(sheet, f"{index / 30:.3f}s / sample {index}", (x + 5, y + 4), 15)
        sheet.blit(pygame.transform.scale(surface, (260, 182)), (x + 20, y + 25))
    pygame.image.save(sheet, str(FOLDER / "gait_keyframes.png"))
    # A compact sequence for the design document: moving camel and changing scenery.
    sheet = pygame.Surface((1024, 8 * 121))
    sheet.fill((4, 6, 10))
    for second in range(8):
        text(sheet, f"{second}.0 s", (8, second * 121 + 3), 15)
        sheet.blit(
            pygame.surfarray.make_surface(views[second * 30].transpose(1, 0, 2)),
            (0, second * 121 + 24),
        )
    pygame.image.save(sheet, str(FOLDER / "motion_cycle.png"))
    return {
        "layout_repetition": best,
        "regions": regions,
        "track_first_6_9s": {
            "speed_px_per_s_at_1024": fit.slope,
            "speed_width_fraction_per_s": fit.slope / 1024,
            "speed_px_per_s_at_photo": fit.slope * TOP[2] / 1024,
            "r_squared": fit.rvalue**2,
            "residual_sd_px": float(np.std(centers - fit.intercept - fit.slope * times)),
            "scope": "camera-normalized body centroid, not a hardware step rate",
        },
        "gait_candidate": gait_best,
        "gait_scope": "four visual pose families about 0.5s each; exact source bitmaps not recovered",
        "repeat_scan": repeats,
    }


def pygame_proof(photo):
    source = pygame.image.load(str(PHOTO))
    rgb = pygame.surfarray.array3d(source).transpose(1, 0, 2)
    xs, ys = np.array(photo["x_centers"]), np.array(photo["y_centers"])
    light = np.minimum(rgb[..., 1], rgb[..., 2])
    peaks = maximum_filter(light, size=5)
    # Candidate occupancy only. Especially at the feet, layers still need manual separation.
    occupancy = peaks[ys[:, None], xs] > 170
    atlas = {
        "scope": "photo-space candidate occupancy; not an approved animation asset",
        "x_centers": xs.tolist(),
        "y_centers": ys.tolist(),
        "lit_rows": ["".join("1" if p else "0" for p in row) for row in occupancy],
    }
    (FOLDER / "photo_dot_candidates.json").write_text(json.dumps(atlas, indent=2), encoding="utf-8")
    # Keep observed centers as well as the tentative grid. Snapping a photographed,
    # slightly warped lattice to whole rows can duplicate the stepped horizon.
    smoothed = gaussian_filter(light[:180].astype(float), 0.55)
    maxima = (smoothed == maximum_filter(smoothed, size=5)) & (smoothed > 160)
    groups, count = label(maxima)
    emitters = [
        (float(cx), float(cy))
        for cy, cx in center_of_mass(maxima, groups, range(1, count + 1))
        if TOP[0] <= cx < TOP[0] + TOP[2] and TOP[1] <= cy < TOP[1] + TOP[3]
    ]
    (FOLDER / "photo_emitters.json").write_text(
        json.dumps(
            {
                "scope": "observed bright local maxima; not approved or separated animation assets",
                "centers_xy": emitters,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    panel = pygame.Surface((TOP[2], TOP[3]), depth=32)
    panel.fill((3, 7, 10))
    for yy in ys:
        for xx in xs:
            pygame.draw.circle(panel, (15, 30, 33), (int(xx - TOP[0]), int(yy - TOP[1])), 2)
    y, x = np.mgrid[-6:7, -6:7]
    radius = np.hypot(x, y)
    brightness = np.clip(
        np.exp(-((radius / 3.05) ** 4)) + 0.38 * np.exp(-0.5 * (radius / 4) ** 2), 0, 1
    )
    sprite = pygame.surfarray.make_surface(
        (brightness[..., None] * (206, 255, 255)).astype(np.uint8)
    )
    positions = [(round(cx - TOP[0] - 6), round(cy - TOP[1] - 6)) for cx, cy in emitters]
    dot_commands = [(sprite, position) for position in positions]
    frame = panel.copy()
    frame.fblits(dot_commands, pygame.BLEND_RGB_MAX)
    comparison = pygame.Surface((1774, 415))
    comparison.fill((4, 6, 10))
    text(comparison, "REFERENCE: supplied photo, upper area", (12, 5), 18)
    comparison.blit(source.subsurface(TOP), (12, 35))
    text(
        comparison,
        "PYGAME FEASIBILITY: measured emitter centers, approximate glow; not final artwork",
        (12, 207),
        18,
    )
    comparison.blit(frame, (12, 240))
    pygame.image.save(comparison, str(FOLDER / "pygame_feasibility.png"))
    # Uncached static-pose workload: redraw every detected emitter, composite and scale.
    timings = []
    canvas = pygame.Surface((1774, 887), depth=32)
    canvas.blit(source, (0, 0))
    for index in range(140):
        started = time.perf_counter()
        top = panel.copy()
        top.fblits(dot_commands, pygame.BLEND_RGB_MAX)
        canvas.blit(top, TOP[:2])
        pygame.transform.smoothscale(canvas, (1280, 640))
        if index >= 20:
            timings.append((time.perf_counter() - started) * 1000)
    return {
        "pygame": pygame.version.ver,
        "candidate_lit_cells": int(occupancy.sum()),
        "candidate_total_cells": int(occupancy.size),
        "observed_bright_centers": len(emitters),
        "median_ms": float(np.median(timings)),
        "p95_ms": float(np.percentile(timings, 95)),
        "max_ms": max(timings),
        "frames": len(timings),
        "scope": "upper dot drawing + full canvas scale, offscreen; no FFT, lower panel or OS presentation",
        "fidelity": "proof of drawable workload, not proof of exact art or animation",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reuse-cache", action="store_true")
    args = parser.parse_args()
    FOLDER.mkdir(parents=True, exist_ok=True)
    pygame.font.init()
    photo = photo_study()
    if args.reuse_cache:
        views = np.load(FOLDER / "registered_upper.npz")["frames"]
        video = {"frames": len(views), "fps": 30, "scope": "reused 30 Hz analysis cache"}
    else:
        views, video = video_study()
    report = {
        "photo": photo,
        "video": video,
        "motion": motion_study(views),
        "pygame_proof": pygame_proof(photo),
    }
    (FOLDER / "measurements.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("photo", "motion")}, indent=2))


if __name__ == "__main__":
    main()
