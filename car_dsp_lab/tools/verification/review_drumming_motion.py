"""Read the Drumming recording on the stationary red/white emitter grid."""

import os
import subprocess
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from compare_dpx9000_drumming import sharp
from prepare_dragon_x_reference import corrected, fit_grid
from review_circle_beams import camera_motion, gray
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.processing.dpx9000_geometry import WHITE

OUT = PROJECT_ROOT / "reports/reference_9000/drumming_20261122"
SOURCE = Path.home() / "Videos/レコーディング 2026-11-22 215810.mp4"
SAMPLES = (0, 12, 36, 72, 120, 192, 228, 252)
KEY = 120
GRID = ((192, 95), (563, 93), (558, 276), (195, 276))
LANDMARKS = (
    (106, 103),
    (124, 132),
    (146, 122),
    (169, 163),
    (151, 201),
    (110, 207),
    (138, 267),
    (165, 271),
    (206, 276),
    (248, 276),
    (290, 276),
    (375, 276),
    (416, 276),
    (463, 276),
    (507, 275),
    (551, 275),
    (585, 105),
    (632, 146),
    (612, 166),
    (593, 270),
)


def decode():
    """Decode only the native frames of the local source."""
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(SOURCE),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ]
    )
    return np.frombuffer(data, np.uint8).reshape(-1, 332, 720, 3)


def read_cores(rgb, quad):
    """Measure a small patch over each emitter of the perspective-corrected panel."""
    y, x = coordinates(quad, 64, 32)
    smooth = gaussian_filter(rgb.astype(np.float32), (0.4, 0.4, 0))
    offsets = ((0, 0), (-0.55, 0), (0.55, 0), (0, -0.55), (0, 0.55))
    values = [
        np.stack(
            [map_coordinates(smooth[..., c], [y + dy, x + dx], order=1) for c in range(3)], axis=-1
        )
        for dy, dx in offsets
    ]
    surround = [
        np.stack(
            [map_coordinates(smooth[..., c], [y + dy, x + dx], order=1) for c in range(3)], axis=-1
        )
        for dy, dx in ((0, -2), (0, 2), (-2, 0), (2, 0))
    ]
    # A small mean is robust to chroma subsampling and to subpixel registration.
    cores = np.mean(values, axis=0)
    return cores, cores - np.mean(surround, axis=0)


def colour_masks(values, contrast):
    """Classify bright cores on their own physical colour lattice."""
    r, g, b = np.moveaxis(values, -1, 0)
    dr, dg, db = np.moveaxis(contrast, -1, 0)
    red = (r > 155) & (r - g > 22) & (r - b > 20) & (dr > 3) & ~WHITE
    white = (g > 151) & (g >= 0.83 * r) & (g >= 0.92 * b) & (dg + db > 1) & WHITE
    return red, white


def measure():
    """Fit the grid once and track its movement from the fixed surrounding marks."""
    rgb = decode()
    key = rgb[KEY]
    key_quad, metrics = fit_grid(key, GRID)
    plane = gray(key)
    templates = []
    for x, y in LANDMARKS:
        patch = plane[y - 10 : y + 11, x - 10 : x + 11].copy()
        patch -= patch.mean()
        patch /= max(float(patch.std()), 1) * patch.size
        templates.append(patch)
    quads, colours, contrast, errors = [], [], [], []
    print("key", key_quad.round(2).tolist(), metrics, flush=True)
    for video_frame in rgb:
        quad, error = camera_motion(gray(video_frame), LANDMARKS, templates, key_quad)
        try:
            refined, _ = fit_grid(video_frame, quad, multistart=False)
            if np.linalg.norm(refined - quad, axis=1).max() < 2.5:
                quad = refined
        except ValueError:
            pass
        quads.append(quad)
        signal, detail = read_cores(video_frame, quad)
        colours.append(signal)
        contrast.append(detail)
        errors.append(error)
    red, white = colour_masks(np.array(colours), np.array(contrast))
    OUT.mkdir(exist_ok=True)
    np.savez_compressed(
        OUT / "observed.npz",
        rgb=colours,
        contrast=contrast,
        red=red,
        white=white,
        quad=quads,
        camera_error=errors,
    )
    print("camera px", np.percentile(errors, [50, 90, 100]).round(2).tolist(), flush=True)
    for i in SAMPLES:
        photo = corrected(rgb[i], quads[i], (1280, 640))
        pygame.image.save(
            pygame.surfarray.make_surface(photo.transpose(1, 0, 2)), OUT / f"corrected_{i:03d}.png"
        )
        pygame.image.save(sharp(red[i], white[i]), OUT / f"cores_{i:03d}.png")


if __name__ == "__main__":
    measure()
