"""Read native Peak Hold video exposures after registering the display glass."""

import argparse
import base64
import json
import os
import subprocess
import zlib
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from prepare_dragon_x_reference import corrected, fit_grid
from review_circle_beams import camera_motion, gray
from review_drumming_motion import read_cores
from scipy.signal import correlate

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.processing.dpx9000_geometry import WHITE, XX, YY
from car_dsp_lab.processing.dpx9000_peak_hold import white_dots

OUT = PROJECT_ROOT / "reports/reference_9000/peak_hold_motion"
RED_ASSET = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/peak_hold_red.json"
RED_NORMAL_END = 130
RED_CYCLE_START = 51
RED_CYCLE_LENGTH = 51
RED_CROSSING_LENGTH = 106
WHITE_FIT_END = 200
WHITE_REGION = (XX >= 8) & (XX < 56) & (YY >= 5) & (YY < 31)
REFERENCE_STILLS = {"red": (0, 90, 120, 150), "white": (0, 120, 240, 300)}
CLIPS = {
    "red": {
        "file": Path.home() / "Videos/レコーディング 2026-11-23 203411.mp4",
        "crop": (0, 0, 1050, 574),
        "key": 15,
        "quad": ((234, 180), (834, 153), (848, 447), (252, 502)),
        "marks": (
            (89, 203),
            (162, 201),
            (190, 194),
            (202, 268),
            (212, 415),
            (177, 486),
            (263, 520),
            (343, 511),
            (497, 495),
            (642, 482),
            (804, 466),
            (872, 167),
            (905, 267),
            (935, 154),
            (971, 206),
            (954, 435),
        ),
        "tracking_scale": 1,
    },
    "white": {
        "file": Path.home() / "Downloads/Video Project 3.mp4",
        "crop": (300, 306, 1140, 750),
        "key": 75,
        "quad": ((618, 497), (1220, 537), (1171, 876), (552, 816)),
        "marks": (
            (476, 500),
            (530, 504),
            (578, 520),
            (550, 670),
            (476, 658),
            (432, 796),
            (560, 828),
            (658, 836),
            (770, 846),
            (920, 858),
            (1054, 872),
            (1154, 890),
            (1264, 562),
            (1312, 572),
            (1350, 622),
            (1322, 734),
            (1336, 906),
        ),
        "tracking_scale": 2,
        "anchor": (485, 377, 925, 468),
    },
}


def frames(clip, *, first=0, count=None):
    """Decode a bounded RGB crop and retain every requested timestamp."""
    x, y, w, h = clip["crop"]
    limit = [] if count is None else ["-frames:v", str(count)]
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-ss",
        f"{first / 30:.8f}",
        "-i",
        str(clip["file"]),
        "-map",
        "0:v:0",
        "-vf",
        f"format=rgb24,crop={w}:{h}:{x}:{y}:exact=1",
        *limit,
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as pipe:
        while data := pipe.stdout.read(w * h * 3):
            if len(data) != w * h * 3:
                raise ValueError("Truncated Peak Hold video frame")
            yield np.frombuffer(data, np.uint8).reshape(h, w, 3)
        if pipe.wait():
            raise RuntimeError("Peak Hold video decode failed")


def coarse_shift(reference, current, box):
    """Use the full fixed Aux label to follow larger camera pans."""
    x0, y0, x1, y1 = box
    patch = reference[y0:y1, x0:x1].copy()
    patch -= patch.mean()
    patch /= max(np.linalg.norm(patch), 1)
    x, y = max(0, x0 - 55), max(0, y0 - 100)
    search = current[y : y1 + 100, x : x1 + 55]
    window = np.ones(patch.shape, np.float32) / patch.size
    mean = correlate(search, window, mode="valid", method="fft")
    variance = correlate(search**2, window, mode="valid", method="fft") - mean**2
    match = correlate(search, patch, mode="valid", method="fft")
    match /= np.sqrt(np.maximum(variance, 4) * patch.size)
    sy, sx = np.unravel_index(match.argmax(), match.shape)
    return np.array((x + sx - x0, y + sy - y0))


def measure(name):
    """Track the fixed indicators and verify the projected lamp cores."""
    clip = CLIPS[name]
    offset = np.array(clip["crop"][:2])
    scale = clip["tracking_scale"]
    (key,) = frames(clip, first=clip["key"], count=1)
    # The seed follows the physical edges and the 60 Hz–16 kHz printed legend.
    key_quad, quality = fit_grid(key, np.asarray(clip["quad"]) - offset, multistart=False)
    marks = (np.asarray(clip["marks"]) - offset) // scale
    reference = gray(key[::scale, ::scale])
    anchor = clip.get("anchor")
    if anchor is not None:
        anchor = (np.array(anchor) - np.tile(offset, 2)) // scale
    templates = []
    for x, y in marks:
        patch = reference[y - 10 : y + 11, x - 10 : x + 11].copy()
        patch -= patch.mean()
        patch /= max(float(patch.std()), 1) * patch.size
        templates.append(patch)
    quads, colours, errors = [], [], []
    print(name, quality, key_quad.round(2).tolist(), flush=True)
    for i, frame in enumerate(frames(clip)):
        image = gray(frame[::scale, ::scale])
        shift = 0 if anchor is None else coarse_shift(reference, image, anchor)
        quad, error = camera_motion(image, marks + shift, templates, key_quad / scale + shift)
        quad *= scale
        try:
            refined, _ = fit_grid(frame, quad, multistart=False)
            if np.linalg.norm(refined - quad, axis=1).max() <= 4:
                quad = refined
        except ValueError:
            pass
        signal, _ = read_cores(frame, quad)
        quads.append(quad)
        colours.append(signal)
        errors.append(error * scale)
        if i in REFERENCE_STILLS[name]:
            photo = corrected(frame, quad)
            pygame.image.save(
                pygame.surfarray.make_surface(photo.transpose(1, 0, 2)),
                OUT / f"{name}_reference_{i:03d}.png",
            )
    np.savez_compressed(
        OUT / f"{name}_cores.npz", quad=quads, rgb=colours, camera_error=errors
    )
    print(
        name, len(quads), "camera residuals [px]", np.percentile(errors, (50, 90, 100)), flush=True
    )


def observed_red(rgb):
    """Read the normal display before the separate mode-change wipe."""
    r, g, b = np.moveaxis(rgb[:RED_NORMAL_END], -1, 0)
    return (r > 112) & (r - g > 35) & (r - b > 20) & ~WHITE


def write_red_asset(rgb):
    """Keep one observed red period and resolve exposure blends between paired dots."""
    dots = observed_red(rgb)
    cycle = dots[RED_CYCLE_START : RED_CYCLE_START + RED_CYCLE_LENGTH].copy()
    travel = (XX >= 12) & (XX < 52) & (YY <= 9)
    # When the shutter catches two consecutive positions, keep one two-dot
    # shape in the interior. The expanding shapes next to the edges stay intact.
    for i, steady in enumerate(cycle):
        previous = dots[RED_CYCLE_START + i - 1]
        following = dots[RED_CYCLE_START + i + 1]
        mixed_rows = (
            ((steady & travel).sum(axis=1) == 4)
            & ((previous & travel).sum(axis=1) == 2)
            & ((following & travel).sum(axis=1) == 2)
        )
        mixed_rows &= np.all((steady == (previous | following)) | ~travel, axis=1)
        sites = travel & mixed_rows[:, None]
        steady[sites] = previous[sites]
    # The lower pair returns near frames 4 and 110, distinct from the main
    # 51-frame period. Keep the observed shapes of its first crossing.
    crossing = np.zeros((RED_CROSSING_LENGTH, 32, 64), np.uint8)
    for i in range(4, 44):
        starts = [x for x in range(8, 57, 4) if dots[i, 9, x] and dots[i, 9, x + 2]]
        if starts:
            x = max(starts)
            crossing[i, 9, x : x + 3 : 2] = 1

    def pack(poses):
        """Use the same bounded dot-table format as the other effects."""
        raw = poses.astype(np.uint8).tobytes()
        return {
            "fps": 30,
            "shape": list(poses.shape),
            "packed": base64.b85encode(zlib.compress(raw, 9)).decode("ascii"),
        }

    data = {"cycle": pack(cycle), "crossing": pack(crossing)}
    RED_ASSET.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def white_evidence(rgb):
    """Separate bright white cores from reflected red light and the dim glass."""
    r, g, b = np.moveaxis(rgb, -1, 0)
    intensity = 0.72 * g + 0.28 * b - 0.33 * r
    dark, bright = np.percentile(intensity[:, WHITE_REGION & WHITE], (13, 90), axis=1)
    threshold = dark + 0.66 * (bright - dark)
    return intensity - threshold[:, None, None]


def white_profiles(evidence):
    """Read paired white dots and four-column body levels from the recording."""
    use = WHITE[:, :4].ravel()
    rows = YY[:, :4].ravel()[use]
    heights = np.array([(h, p) for h in range(17) for p in range(h, 17)])
    body, peak = (32 - 2 * heights.T)[:, :, None]
    models = np.where((rows >= body) | (rows == peak), 1, -1)
    result = []
    for x in range(0, 64, 4):
        block = evidence[:, :, x : x + 4].reshape(-1, 128)[:, use]
        score = np.clip(block / 18, -1, 1) @ models.T
        result.append(heights[score.argmax(axis=1)])
    return np.stack(result, axis=1).transpose(2, 0, 1)


def white_fixture(white):
    """Render the current WHT-2 geometry from one independently measured mask."""
    body, peak = white_profiles(np.where(white[None, ...], 18, -18))
    return white_dots(body[0], peak[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip", choices=(*CLIPS, "write-red"))
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.clip == "write-red":
        with np.load(OUT / "red_cores.npz") as source:
            write_red_asset(source["rgb"])
    else:
        measure(args.clip)
