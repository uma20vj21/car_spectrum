"""Measure the supplied CARTUNE video; preserve original frames alongside enhancements."""

import hashlib
import json
import os
import subprocess

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import binary_dilation, label, map_coordinates, uniform_filter1d
from scipy.signal import butter, sosfilt

from car_dsp_lab.common.paths import PROJECT_ROOT

FOLDER = PROJECT_ROOT / "reports/reference_9000/video_study"
RATE = 15


def frame_box(rgb):
    r, g, b = rgb.astype(float).transpose(2, 0, 1)
    red = (r > 75) & (r > g * 1.55) & (r > b * 1.35)
    groups, _ = label(binary_dilation(red, structure=np.ones((9, 9))))
    sizes = np.bincount(groups.ravel())
    sizes[0] = 0
    best = groups == sizes.argmax()
    ys, xs = np.nonzero(red & best)
    if not len(xs):
        raise ValueError("Red frame was not found")
    return int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)


def rectify(rgb, box, size=(384, 192)):
    x0, y0, x1, y1 = box
    r, g, b = rgb.astype(float).transpose(2, 0, 1)
    red = (r > 75) & (r > 1.55 * g) & (r > 1.35 * b)
    w, h = x1 - x0, y1 - y0

    def edge_line(points, lower):
        xy = np.array(points, float)
        slope, intercept = np.polyfit(xy[:, 0], xy[:, 1], 1)
        intercept += np.quantile(xy[:, 1] - (slope * xy[:, 0] + intercept), 0.1 if lower else 0.9)
        return slope, intercept

    top, bottom, left, right = [], [], [], []
    for xx in range(x0 + round(w * 0.18), x1 - round(w * 0.18)):
        ys = np.flatnonzero(red[y0:y1, xx]) + y0
        if len(ys):
            top.append((xx, ys.min()))
            bottom.append((xx, ys.max()))
    for yy in range(y0 + round(h * 0.2), y1 - round(h * 0.2)):
        xs = np.flatnonzero(red[yy, x0:x1]) + x0
        if len(xs):
            left.append((yy, xs.min()))
            right.append((yy, xs.max()))
    ta, tb = edge_line(top, True)
    ba, bb = edge_line(bottom, False)
    la, lb = edge_line(left, True)
    ra, rb = edge_line(right, False)

    def corner(a, b, c, d):
        yy = (a * d + b) / (1 - a * c)
        return c * yy + d, yy

    corners = [
        corner(ta, tb, la, lb),
        corner(ta, tb, ra, rb),
        corner(ba, bb, ra, rb),
        corner(ba, bb, la, lb),
    ]
    matrix = []
    values = []
    for (u, v), (sx, sy) in zip(((0, 0), (1, 0), (1, 1), (0, 1)), corners):
        matrix.extend(([u, v, 1, 0, 0, 0, -sx * u, -sx * v], [0, 0, 0, u, v, 1, -sy * u, -sy * v]))
        values.extend((sx, sy))
    coefficients = np.linalg.solve(matrix, values)
    u, v = np.meshgrid(np.linspace(0, 1, size[0]), np.linspace(0, 1, size[1]))
    den = coefficients[6] * u + coefficients[7] * v + 1
    x = (coefficients[0] * u + coefficients[1] * v + coefficients[2]) / den
    y = (coefficients[3] * u + coefficients[4] * v + coefficients[5]) / den
    return np.stack([map_coordinates(rgb[..., c], [y, x], order=1) for c in range(3)], axis=2)


def save_rgb(path, rgb):
    pygame.image.save(pygame.surfarray.make_surface(rgb.transpose(1, 0, 2)), str(path))


def main():
    source = FOLDER / "source.mp4"
    frames = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(source),
            "-vf",
            f"fps={RATE},crop=480:270:400:210",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    frames = np.frombuffer(frames, np.uint8).reshape(-1, 270, 480, 3)
    audio = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-f",
            "f32le",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    pcm = np.frombuffer(audio, "<f4")
    boxes, measures, maps, white_maps = [], [], [], []
    for index, rgb in enumerate(frames):
        box = frame_box(rgb)
        boxes.append(box)
        view = rectify(rgb, box).astype(float)
        r, g, b = view.transpose(2, 0, 1)
        red = (r > 75) & (r > g * 1.55) & (r > b * 1.35)
        # This area is above the photographed white bars; their occlusion cannot thin it.
        top = red[:48, 60:324]
        depth = np.percentile(np.where(top, np.arange(48)[:, None], 0).max(axis=0), 80)
        measures.append(depth)
        score = np.maximum(0, r - 0.6 * g - 0.6 * b)
        cells = score.reshape(32, 6, 64, 6).max(axis=(1, 3))
        maps.append(cells)
        white_score = np.minimum(g, b) - 0.35 * r
        white_maps.append(white_score.reshape(32, 6, 64, 6).max(axis=(1, 3)))
        if index in (25 * RATE, 26 * RATE):
            second = index // RATE
            save_rgb(FOLDER / f"rectified_{second}.png", view.astype(np.uint8))
            save_rgb(FOLDER / f"rectified_{second}_large.png", rectify(rgb, box, (1152, 576)))
    times = np.arange(len(frames)) / RATE
    measured = np.asarray(measures)
    features = {}
    for lo, hi in ((30, 100), (100, 300), (300, 1000), (1000, 4000), (4000, 12000)):
        filtered = sosfilt(butter(3, [lo, hi], fs=48000, btype="bandpass", output="sos"), pcm)
        energy = np.sqrt(np.maximum(0, uniform_filter1d(filtered * filtered, 2400)))
        features[f"{lo}-{hi}"] = np.interp(times, np.arange(len(energy)) / 48000, energy)
    candidates = []
    for name, feature in features.items():
        for delay in range(-5, 6):
            shifted = np.interp(times - delay / RATE, times, feature)
            valid = (times > 1) & (times < 29)
            corr = float(np.corrcoef(measured[valid], shifted[valid])[0, 1])
            candidates.append({"band": name, "delay_s": delay / RATE, "correlation": corr})
    candidates.sort(key=lambda c: abs(c["correlation"]), reverse=True)
    cell_maps = np.array(maps)
    core_threshold = cell_maps.max(axis=(1, 2))[:, None, None] * 0.5
    top_rows = (cell_maps[:, :9, 10:54] > core_threshold).sum(axis=(1, 2)) / 44
    whites = np.array(white_maps) > 95
    whites[:, :4] = False
    whites[:, 30:] = False
    first = np.where(whites, np.arange(32)[None, :, None], 32).min(axis=1)
    heights = np.where(first == 32, 0, 30 - first)
    visual_correlations = {}
    valid = (times > 1) & (times < 29)
    for name, lo, hi in (
        ("low_columns", 5, 20),
        ("middle_columns", 20, 40),
        ("high_columns", 40, 60),
    ):
        visual_correlations[name] = float(
            np.corrcoef(top_rows[valid], heights[:, lo:hi].mean(axis=1)[valid])[0, 1]
        )
    np.savez_compressed(
        FOLDER / "measurements.npz",
        times=times,
        depth=measured,
        boxes=np.array(boxes),
        maps=np.array(maps),
        white_maps=np.array(white_maps),
        **features,
    )
    result = {
        "source_url": "https://cartune.co.jp/notes/2X1z2GKzMm",
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "frames": len(frames),
        "measurement_fps": RATE,
        "depth_25": float(measured[25 * RATE]),
        "depth_26": float(measured[26 * RATE]),
        "depth_min": float(measured.min()),
        "depth_max": float(measured.max()),
        "best_audio_correlations": candidates[:12],
        "red_frame_vs_white_bar_height_correlation": visual_correlations,
        "caution": "Correlation with the camera microphone is not proof of the device's DSP filter design.",
    }
    (FOLDER / "analysis.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
