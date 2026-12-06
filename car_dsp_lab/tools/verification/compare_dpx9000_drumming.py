"""Compare the provided drum still with current Pygame artwork; never install it.

Fit one camera grid from visible emitter peaks, not from the app silhouette.
The movie phase and absolute crop origin are unknown, so closest-pose scores
are diagnostics for one still, not an acceptance score for the whole animation.
"""

import hashlib
import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ["SDL_VIDEODRIVER"] = "dummy"
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from review_dpx9000_effects import occupancy, rectify, save
from scipy.ndimage import center_of_mass, gaussian_filter, label, map_coordinates, maximum_filter
from scipy.optimize import least_squares
from scipy.spatial import cKDTree

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_modes import Patterns9000
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/drumming_image"
YY, XX = np.indices((32, 64))
WHITE = (XX + YY) % 2 == 0


def hashes():
    """Record the owning runtime assets; comparison must leave them unchanged."""
    folder = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000"
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()
    }


def calibrate(rgb):
    """Fit the periodic white emitter lattice, ignoring glow between red cores."""
    smooth = gaussian_filter(rgb.astype(float), (0.55, 0.55, 0))
    r, g, b = np.moveaxis(smooth, -1, 0)
    response = 0.5 * (g + b) - 0.15 * r
    peaks = (response == maximum_filter(response, size=5)) & (response > 135)
    regions, count = label(peaks)
    points = np.asarray(center_of_mass(response, regions, np.arange(1, count + 1)))[:, ::-1]
    initial = np.array([[0, 2], [338, 6], [333, 185], [-4, 180]], float)
    rows, cols = np.nonzero(WHITE)
    solutions = []
    for offset in ((0, 0), (2.5, 0), (-2.5, 0), (0, 2.5), (0, -2.5)):
        quad = initial + offset
        for _ in range(7):
            y, x = coordinates(quad, 64, 32)
            predicted = np.column_stack((x[WHITE], y[WHITE]))
            distance, index = cKDTree(predicted).query(points)
            valid = distance < 2.6
            selected_rows, selected_cols = rows[index[valid]], cols[index[valid]]
            selected_points = points[valid]

            def residual(v, ry=selected_rows, cx=selected_cols, observed=selected_points):
                """Apply the same global projective transform to every point."""
                py, px = coordinates(v.reshape(4, 2), 64, 32)
                return (np.column_stack((px[ry, cx], py[ry, cx])) - observed).ravel()

            fit = least_squares(
                residual,
                quad.ravel(),
                loss="soft_l1",
                f_scale=0.55,
                bounds=(initial.ravel() - 12, initial.ravel() + 12),
            )
            quad = fit.x.reshape(4, 2)
        y, x = coordinates(quad, 64, 32)
        distance, _ = cKDTree(np.column_stack((x[WHITE], y[WHITE]))).query(points)
        solutions.append((int((distance < 1.5).sum()), -float(np.median(distance)), quad, distance))
    _, _, quad, distance = max(solutions, key=lambda value: value[:2])
    return quad, {
        "detected_white_peaks": len(points),
        "within_1_5_px": int((distance < 1.5).sum()),
        "median_core_error_px": float(np.median(distance)),
        "p90_core_error_px": float(np.percentile(distance, 90)),
    }


def extract(rgb, quad):
    """Read small emitter cores before upscaling; preserve legitimate dark holes."""
    y, x = coordinates(quad, 64, 32)
    smooth = gaussian_filter(rgb.astype(float), (0.35, 0.35, 0))
    cores = np.max(
        [
            np.stack(
                [map_coordinates(smooth[..., c], [y + dy, x + dx], order=1) for c in range(3)], -1
            )
            for dy, dx in ((0, 0), (-0.65, 0), (0.65, 0), (0, -0.65), (0, 0.65))
        ],
        0,
    )
    r, g, b = np.moveaxis(cores, -1, 0)
    raw_white = (g > 170) & (b > 170) & (g >= r * 0.8)
    raw_red = (r > 165) & (r - g > 25) & (r - b > 35)
    valid = (x >= 2) & (x < rgb.shape[1] - 2) & (y >= 2) & (y < rgb.shape[0] - 2)
    red, white = raw_red & ~WHITE, raw_white & WHITE
    return (
        red,
        white,
        valid,
        {
            "bright_white_on_even_sites": int((raw_white & WHITE & valid).sum()),
            "bright_white_on_odd_sites": int((raw_white & ~WHITE & valid).sum()),
            "valid_cells": int(valid.sum()),
            "all_cells": 2048,
            "thresholds": {"white": "G>170,B>170,G>=0.8R", "red": "R>165,R-G>25,R-B>35"},
        },
    )


def score(actual, expected, valid):
    """Count lit-shape precision/recall without credit for the black background."""
    tp = int((actual & expected & valid).sum())
    fp = int((actual & ~expected & valid).sum())
    fn = int((~actual & expected & valid).sum())
    return {
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 1.0,
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def sharp(red, white, *, radius=6):
    """Draw isolated flat cores, without optical bloom or smoothing."""
    surface = pygame.Surface((1280, 640))
    surface.fill((0, 0, 0))
    for row in range(32):
        for col in range(64):
            colour = (
                (220, 255, 255)
                if white[row, col]
                else (255, 38, 30)
                if red[row, col]
                else (15, 13, 19)
            )
            pygame.draw.circle(
                surface,
                colour,
                (col * 20 + 10, row * 20 + 10),
                radius if red[row, col] or white[row, col] else 2,
            )
    return surface


def main():
    """Export corrected reference, current output and differences as review files."""
    before = hashes()
    OUT.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    original = pygame.surfarray.array3d(pygame.image.load(OUT / "user_original.png")).transpose(
        1, 0, 2
    )
    if original.shape != (184, 338, 3):
        raise ValueError("この比較用の提供原画像338×184画素が必要です。")
    quad, grid = calibrate(original)
    expected_red, expected_white, valid, extraction = extract(original, quad)
    table = expected_red.astype(np.uint8) | (expected_white.astype(np.uint8) << 1)
    reference = sharp(expected_red, expected_white)
    pygame.image.save(reference, str(OUT / "reference_deglowed_1280x640.png"))
    (OUT / "reference_cells.json").write_text(
        json.dumps(
            {
                "scope": "Comparison reference, not installed or certified as a factory master",
                "shape": [32, 64],
                "encoding": "0 dark,1 red,2 white",
                "rows": ["".join(str(v) for v in row) for row in table],
                "quad_xy": quad.tolist(),
                "extraction": extraction,
                "source_sha256": hashlib.sha256(
                    (OUT / "user_original.png").read_bytes()
                ).hexdigest(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    grid_image = pygame.transform.scale(pygame.image.load(OUT / "user_original.png"), (1352, 736))
    gy, gx = coordinates(quad, 64, 32)
    for row, col in np.argwhere(valid):
        pygame.draw.circle(
            grid_image,
            (0, 255, 80) if WHITE[row, col] else (255, 220, 0),
            (round(gx[row, col] * 4), round(gy[row, col] * 4)),
            2,
        )
    pygame.image.save(grid_image, str(OUT / "reference_grid_overlay.png"))
    save(rectify(original, quad, (1280, 640)), OUT / "reference_rectified_aid.png")
    config, photo = load_reference()
    patterns = Patterns9000(config)
    motion = patterns.motion["drumming"]
    sequence = patterns.sequences["drumming"]
    candidates = []
    for frame in range(len(sequence.frames)):
        for fraction in (0.0, 0.25, 0.5, 0.75):
            elapsed = (frame + fraction) / sequence.fps
            red, white = motion.at(elapsed, 1) > 0.5, motion.at(elapsed, 2) > 0.5
            scores = {
                "red": score(red, expected_red, valid),
                "white": score(white, expected_white, valid),
            }
            candidates.append(
                {
                    "frame": frame,
                    "fraction": fraction,
                    "elapsed_s": elapsed,
                    "mean_f1": (scores["red"]["f1"] + scores["white"]["f1"]) / 2,
                    "scores": scores,
                    "wrong_white_sites": int((white & ~WHITE).sum()),
                    "white_cells": int(white.sum()),
                }
            )
    closest = max(candidates, key=lambda value: value["mean_f1"])
    sensitivity = []
    for dy, dx in ((-1, -1), (-1, 1), (0, 0), (1, -1), (1, 1)):
        best = {"mean_f1": -1}
        for candidate in candidates:
            red = motion.at(candidate["elapsed_s"], 1) > 0.5
            white = motion.at(candidate["elapsed_s"], 2) > 0.5
            shifted_valid = valid.copy()
            if dy > 0:
                shifted_valid[:dy] = False
            if dy < 0:
                shifted_valid[dy:] = False
            if dx > 0:
                shifted_valid[:, :dx] = False
            if dx < 0:
                shifted_valid[:, dx:] = False
            scores = [
                score(np.roll(a, (dy, dx), (0, 1)), e, shifted_valid)
                for a, e in ((red, expected_red), (white, expected_white))
            ]
            mean = sum(s["f1"] for s in scores) / 2
            if mean > best["mean_f1"]:
                best = {
                    "mean_f1": mean,
                    "source_frame": candidate["frame"],
                    "fraction": candidate["fraction"],
                    "scores": scores,
                }
        sensitivity.append({"global_shift_rows_cols": [dy, dx], **best})
    red, white = motion.at(closest["elapsed_s"], 1), motion.at(closest["elapsed_s"], 2)
    renderer = ReferenceRenderer(config, photo)
    canvas = renderer.canvas([0] * 11, visual=Visual9000(Info9000("text", "Drumming"), red, white))
    pygame.image.save(canvas, str(OUT / "current_app.png"))
    app = pygame.surfarray.array3d(canvas.subsurface(config.center_roi)).transpose(1, 0, 2)
    actual_red, actual_white = occupancy(app, "instagram", rendered=True)
    actual_scores = {
        "red": score(actual_red, expected_red, valid),
        "white": score(actual_white, expected_white, valid),
    }
    rendered_density = []
    for fraction in (0.0, 0.25):
        age = (closest["frame"] + fraction) / sequence.fps
        dr, dw = motion.at(age, 1), motion.at(age, 2)
        rendered = renderer.canvas(
            [0] * 11, visual=Visual9000(Info9000("text", "Drumming"), dr, dw)
        )
        pixels = pygame.surfarray.array3d(rendered.subsurface(config.center_roi)).transpose(1, 0, 2)
        _, white_cells = occupancy(pixels, "instagram", rendered=True)
        rendered_density.append(
            {
                "fraction": fraction,
                "elapsed_s": age,
                "rendered_white_cells": int(white_cells.sum()),
                "rendered_white_on_red_sites": int((white_cells & ~WHITE).sum()),
            }
        )
    app_surface = pygame.transform.smoothscale(
        pygame.surfarray.make_surface(app.transpose(1, 0, 2)), (1280, 640)
    )
    pygame.image.save(app_surface, str(OUT / "current_app_panel.png"))
    app_rgb = pygame.surfarray.array3d(app_surface).transpose(1, 0, 2)
    ref_rgb = pygame.surfarray.array3d(reference).transpose(1, 0, 2)
    overlay = ((app_rgb.astype(float) + ref_rgb) / 2).astype(np.uint8)
    save(overlay, OUT / "overlay.png")
    font = pygame.font.SysFont("meiryo", 18)
    sheet = pygame.Surface((1920, 355))
    for index, (title, image) in enumerate(
        (
            ("実機画像から抽出・にじみ除去", reference),
            ("現行Pygame描画・最も近い姿勢", app_surface),
            ("50% OverRay", pygame.surfarray.make_surface(overlay.transpose(1, 0, 2))),
        )
    ):
        sheet.blit(font.render(title, True, (235, 245, 245)), (index * 640 + 4, 2))
        sheet.blit(pygame.transform.smoothscale(image, (640, 320)), (index * 640, 30))
    pygame.image.save(sheet, str(OUT / "comparison.png"))
    # A source/intermediate alternation is independent of which photo pose is chosen.
    density = [
        {
            "frame": i,
            "source_white_cells": int(((sequence.frames[i] & 2) > 0).sum()),
            "quarter_white_cells": int(motion.at((i + 0.25) / sequence.fps, 2).sum()),
            "half_white_cells": int(motion.at((i + 0.5) / sequence.fps, 2).sum()),
        }
        for i in range(len(sequence.frames))
    ]
    report = {
        "scope": "Comparison only; application and settings unmodified",
        "mode": "Drumming",
        "source_image": "user_original.png",
        "quad_xy": quad.tolist(),
        "grid": grid,
        "extraction": extraction,
        "reference_counts": {"red": int(expected_red.sum()), "white": int(expected_white.sum())},
        "closest_of": len(candidates),
        "closest_pose_diagnostic": closest,
        "actual_pygame_scores": actual_scores,
        "source_frames": len(sequence.frames),
        "source_fps": sequence.fps,
        "wrong_white_sites_per_source_frame": {
            "min": int(np.min(((sequence.frames & 2) > 0)[:, ~WHITE].sum(1))),
            "max": int(np.max(((sequence.frames & 2) > 0)[:, ~WHITE].sum(1))),
        },
        "density_examples": density,
        "rendered_density_example": rendered_density,
        "runtime_assets_unchanged": before == hashes(),
        "crop_origin_sensitivity": sensitivity,
        "limitations": [
            "One cropped still; movie phase and input audio unknown",
            "Absolute crop origin may differ by about one cell; lowest edge partly outside fitted 32-row plane",
            "Generated upscale is an inspection aid; scores use original emitter cores",
            "Closest-pose score is optimistic identification, not animation acceptance",
        ],
    }
    (OUT / "comparison.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                k: report[k]
                for k in (
                    "grid",
                    "reference_counts",
                    "closest_pose_diagnostic",
                    "actual_pygame_scores",
                    "wrong_white_sites_per_source_frame",
                    "runtime_assets_unchanged",
                )
            }
        )
    )
    pygame.quit()


if __name__ == "__main__":
    main()
