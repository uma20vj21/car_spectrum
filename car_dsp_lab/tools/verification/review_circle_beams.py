"""Measure Circle Beams in the two supplied 30 fps clips on the physical grid."""

import os
import subprocess
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from prepare_dragon_x_reference import corrected, fit_grid
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.optimize import least_squares
from scipy.signal import correlate

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.processing.dpx9000_geometry import WHITE

OUT = PROJECT_ROOT / "reports/reference_9000/circle_beams_20261122"
VIDEO_DIR = Path("C:/Users/34gtr/Videos")
CLIPS = {
    "210341": {
        "size": (1028, 568),
        "count": 198,
        "key": 48,
        "seed": ((232, 120), (798, 133), (778, 406), (236, 404)),
        "marks": (
            (76, 122),
            (147, 135),
            (192, 147),
            (147, 254),
            (87, 315),
            (115, 399),
            (210, 402),
            (240, 411),
            (376, 414),
            (515, 414),
            (650, 416),
            (761, 419),
            (835, 150),
            (935, 144),
            (921, 284),
            (902, 413),
        ),
    },
    "210439": {
        "size": (1162, 572),
        "count": 159,
        "key": 84,
        "seed": ((222, 48), (884, 59), (872, 434), (240, 382)),
        "marks": (
            (98, 67),
            (168, 80),
            (195, 92),
            (162, 230),
            (110, 277),
            (134, 354),
            (219, 363),
            (260, 391),
            (389, 396),
            (542, 409),
            (696, 423),
            (846, 432),
            (927, 83),
            (1049, 78),
            (1034, 242),
            (996, 436),
        ),
    },
}


def video_path(name):
    """Locate the provided source recording."""
    return VIDEO_DIR / f"レコーディング 2026-11-22 {name}.mp4"


def decode(name, config):
    """Keep the original 30 fps exposures and do not synthesize any frames."""
    buf = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(video_path(name)),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ]
    )
    width, height = config["size"]
    return np.frombuffer(buf, np.uint8).reshape(config["count"], height, width, 3)


def gray(rgb):
    """Green and blue preserve the panel's fixed pale indicator shapes."""
    return rgb[..., 1:].mean(axis=-1, dtype=np.float32)


def camera_motion(gray_frame, landmarks, templates, key_quad):
    """Track the glass using fixed indicators outside the moving circle panel."""
    radius, wander = 10, 44
    old, moved = [], []
    for (x, y), patch in zip(landmarks, templates):
        arm = radius + wander
        search = gray_frame[y - arm : y + arm + 1, x - arm : x + arm + 1]
        if min(search.shape) < 2 * radius + 1:
            continue
        kernel = np.ones(patch.shape, np.float32)
        n = patch.size
        mean = correlate(search, kernel, mode="valid", method="fft") / n
        variance = correlate(search * search, kernel, mode="valid", method="fft") / n - mean**2
        match = correlate(search, patch, mode="valid", method="fft") / np.sqrt(
            np.maximum(variance, 4)
        )
        row, col = np.unravel_index(int(match.argmax()), match.shape)
        if match[row, col] < 0.63 or min(row, col) < 1 or max(row, col) >= 2 * wander:
            continue
        old.append((x, y))
        moved.append((x + col - wander, y + row - wander))
    if len(old) < 5:
        raise ValueError("Too few static indicators in Circle Beams footage")
    xy = np.asarray(old)
    design = np.column_stack(((xy - 500) / 500, np.ones(len(xy))))
    target = np.asarray(moved) - xy

    def residual(affine):
        """Ignore misidentified or clipped side indicator patches."""
        return (design @ affine.reshape(3, 2) - target).ravel()

    fit = least_squares(residual, np.zeros(6), loss="soft_l1", f_scale=1.0)
    corners = np.column_stack(((key_quad - 500) / 500, np.ones(4)))
    return key_quad + corners @ fit.x.reshape(3, 2), float(
        np.median(np.linalg.norm(residual(fit.x).reshape(-1, 2), axis=1))
    )


def emitter_values(rgb, quad):
    """Suppress the surrounding glow while reading the photographed white sites."""
    y, x = coordinates(quad, 64, 32)
    smooth = gaussian_filter(rgb.astype(np.float32), (0.4, 0.4, 0))
    values = np.stack([map_coordinates(smooth[..., c], [y, x], order=1) for c in range(3)], axis=-1)
    r, g, b = np.moveaxis(values, -1, 0)
    return (g > 140) & (b > 125) & (g > 0.73 * r) & WHITE, values


def measure(name, config):
    """Register all exposures, keeping the camera transform independent of the pose."""
    rgb = decode(name, config)
    key = rgb[config["key"]]
    key_quad, quality = fit_grid(key, config["seed"])
    print(name, "key", key_quad.round(2).tolist(), quality, flush=True)
    reference = gray(key)
    templates = []
    for x, y in config["marks"]:
        patch = reference[y - 10 : y + 11, x - 10 : x + 11].copy()
        patch -= patch.mean()
        patch /= max(float(patch.std()), 1) * patch.size
        templates.append(patch)
    whites, colors, quads, errors = [], [], [], []
    for frame in rgb:
        quad, error = camera_motion(gray(frame), config["marks"], templates, key_quad)
        # Optical cores make the stationary-camera prediction subpixel-precise.
        # Reject a refinement that would re-index the checker by a whole site.
        try:
            observed, _ = fit_grid(frame, quad, multistart=False)
            if np.linalg.norm(observed - quad, axis=1).max() < 4.5:
                quad = observed
        except ValueError:
            pass
        white, values = emitter_values(frame, quad)
        whites.append(white)
        colors.append(values)
        quads.append(quad)
        errors.append(error)
    np.savez_compressed(
        OUT / f"{name}_observed.npz", white=whites, rgb=colors, quad=quads, camera_error=errors
    )
    print(
        name,
        "camera residual px",
        np.percentile(errors, [50, 90, 100]).round(2).tolist(),
        flush=True,
    )
    contact(name, rgb, quads, whites)


def contact(name, rgb, quads, whites):
    """Show equal media intervals at the registered grid, with the source left intact."""
    from_frame, through_frame = (24, 140) if name == "210341" else (0, 137)
    samples = list(range(from_frame, through_frame + 1, 4))
    width, height = 240, 120
    sheet = pygame.Surface((width * 5, (height + 22) * ((len(samples) + 4) // 5)))
    font = pygame.font.SysFont("meiryo", 14)
    for i, index in enumerate(samples):
        x, y = i % 5 * width, i // 5 * (height + 22)
        panel = corrected(rgb[index], quads[index], (width * 2, height * 2))
        photo = pygame.surfarray.make_surface(panel.transpose(1, 0, 2))
        sheet.blit(pygame.transform.smoothscale(photo, (width, height)), (x, y + 22))
        title = f"{index / 30:.3f}s    #{index}    {int(whites[index].sum())}点"
        sheet.blit(font.render(title, True, "white"), (x + 4, y))
    pygame.image.save(sheet, OUT / f"{name}_motion.png")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    pygame.font.init()
    for clip, data in CLIPS.items():
        measure(clip, data)
