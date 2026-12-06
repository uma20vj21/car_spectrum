"""Measure the upper display without changing the running application.

Reference photos and video frames are evidence, never generated character poses.
Outputs are research artifacts under reports/reference_9000/character_study.
"""

import argparse
import hashlib
import json
import os
import subprocess

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import map_coordinates
from scipy.signal import find_peaks
from study_reference_video import frame_box, save_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT

FOLDER = PROJECT_ROOT / "reports/reference_9000/character_study"
SOURCE = PROJECT_ROOT / "reports/reference_9000/video_study/source.mp4"
PHOTO = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/display_photo.png"
TOP = (12, 10, 1752, 158)
PARTS = {
    "moon": (227, 28, 70, 71),
    "camel_left": (502, 46, 171, 111),
    "camel_right": (1227, 40, 160, 120),
    "pyramid": (1428, 46, 132, 77),
}


def text(surface, message, xy, size=16, color=(210, 225, 235)):
    font = pygame.font.SysFont("meiryo", size)
    surface.blit(font.render(message, True, color), xy)


def photo_study():
    surface = pygame.image.load(str(PHOTO))
    rgb = pygame.surfarray.array3d(surface).transpose(1, 0, 2)
    gray = rgb.astype(float).mean(axis=2)
    x, y, w, h = TOP
    horizontal = gray[10:32, x : x + w].mean(axis=0)
    xs, _ = find_peaks(horizontal, distance=4, prominence=0.5)
    xs += x
    vertical = np.percentile(gray[:175, x : x + w], 25, axis=1)
    ys, _ = find_peaks(vertical, distance=4, prominence=0.4)
    ys = ys[(ys >= y) & (ys < y + h)]
    patches = []
    for start in (20, 320, 700, 1000, 1400):
        line = gray[16:34, start : start + 200].mean(axis=0)
        points, _ = find_peaks(line, distance=4, prominence=0.8)
        pitch = np.polyfit(np.arange(len(points)), points, 1)[0]
        patches.append({"x": start, "pitch_px": float(pitch), "count": len(points)})
    annotation = pygame.Surface((1774, 240))
    annotation.fill((4, 6, 10))
    annotation.blit(surface.subsurface((0, 0, 1774, 180)), (0, 30))
    text(annotation, "Photo reference: cyan emitters / separate upper display", (12, 4), 19)
    for name, rectangle in PARTS.items():
        box = pygame.Rect(rectangle).move(0, 30)
        pygame.draw.rect(annotation, (255, 190, 65), box, 1)
        text(annotation, name, (box.x, 213), 15)
    pygame.image.save(annotation, str(FOLDER / "photo_inventory.png"))
    pygame.image.save(surface.subsurface((0, 0, 1774, 180)), str(FOLDER / "photo_top.png"))
    zoom = pygame.Surface((1050, 430))
    zoom.fill((4, 6, 10))
    for index, name in enumerate(("camel_left", "camel_right")):
        rect = pygame.Rect(PARTS[name])
        # Nearest-neighbor is an inspection zoom; it invents no new detail.
        image = pygame.transform.scale(surface.subsurface(rect), (rect.w * 3, rect.h * 3))
        left = index * 525
        text(zoom, f"{name}: 3x original pixels", (left + 6, 6), 17)
        zoom.blit(image, (left, 35))
    pygame.image.save(zoom, str(FOLDER / "camel_pixels.png"))
    grid = surface.subsurface((0, 0, 1774, 180)).copy()
    for yy in ys:
        for xx in xs:
            pygame.draw.circle(grid, (215, 140, 45), (int(xx), int(yy)), 1)
    pygame.image.save(grid, str(FOLDER / "photo_grid_candidates.png"))
    return {
        "photo_sha256": hashlib.sha256(PHOTO.read_bytes()).hexdigest(),
        "roi_xywh": TOP,
        "apparent_columns": len(xs),
        "apparent_rows": len(ys),
        "scope": "image-space peak counts; not verified hardware resolution",
        "x_centers": xs.tolist(),
        "y_centers": ys.tolist(),
        "local_horizontal_pitch": patches,
        "parts_xywh": PARTS,
    }


def transform(rgb):
    """Fit outer red-frame edges; extend the camera registration to the upper strip."""
    box = frame_box(rgb)
    x0, y0, x1, y1 = box
    r, g, b = rgb.astype(float).transpose(2, 0, 1)
    red = (r > 75) & (r > 1.55 * g) & (r > 1.35 * b)
    w, h = x1 - x0, y1 - y0

    def line(points, lower):
        xy = np.array(points, float)
        a, b = np.polyfit(xy[:, 0], xy[:, 1], 1)
        b += np.quantile(xy[:, 1] - a * xy[:, 0] - b, 0.1 if lower else 0.9)
        return a, b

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
    ta, tb = line(top, True)
    ba, bb = line(bottom, False)
    la, lb = line(left, True)
    ra, rb = line(right, False)

    def corner(a, b, c, d):
        yy = (a * d + b) / (1 - a * c)
        return c * yy + d, yy

    corners = [
        corner(ta, tb, la, lb),
        corner(ta, tb, ra, rb),
        corner(ba, bb, ra, rb),
        corner(ba, bb, la, lb),
    ]
    matrix, values = [], []
    for (u, v), (sx, sy) in zip(((0, 0), (1, 0), (1, 1), (0, 1)), corners):
        matrix.extend(([u, v, 1, 0, 0, 0, -sx * u, -sx * v], [0, 0, 0, u, v, 1, -sy * u, -sy * v]))
        values.extend((sx, sy))
    return np.linalg.solve(matrix, values)


def video_study():
    # Includes the full upper strip and the central red frame for registration.
    x0, y0, width, height = 320, 165, 660, 340
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(SOURCE),
            "-vf",
            f"crop={width}:{height}:{x0}:{y0}",
            "-r",
            "30",
            "-fps_mode",
            "cfr",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    u, v = np.meshgrid(
        (np.linspace(12, 1763, 1024) - 342) / 1132, (np.linspace(10, 167, 96) - 215) / 559
    )
    views = []
    while True:
        raw = process.stdout.read(width * height * 3)
        if not raw:
            break
        if len(raw) != width * height * 3:
            raise RuntimeError("Truncated decoded video frame")
        frame = np.frombuffer(raw, np.uint8).reshape(height, width, 3)
        # The reference red-frame fitting tool uses x=400,y=210,w=480,h=270.
        red_region = frame[45:315, 80:560]
        a = transform(red_region)
        denominator = a[6] * u + a[7] * v + 1
        xx = (a[0] * u + a[1] * v + a[2]) / denominator + 80
        yy = (a[3] * u + a[4] * v + a[5]) / denominator + 45
        view = np.stack(
            [map_coordinates(frame[..., c], [yy, xx], order=1) for c in range(3)], axis=2
        )
        views.append(view)
    error = process.stderr.read().decode("utf-8", errors="replace")
    if process.wait() != 0:
        raise RuntimeError(error)
    views = np.asarray(views)
    sheet = pygame.Surface((1024, 30 * 120))
    sheet.fill((4, 6, 10))
    for second in range(30):
        index = second * 30
        text(sheet, f"{second:02d}.000 s / CFR sample {index}", (8, second * 120 + 2), 15)
        sheet.blit(
            pygame.surfarray.make_surface(views[index].transpose(1, 0, 2)), (0, second * 120 + 23)
        )
        if second in (0, 1, 2, 3, 6, 7, 14, 21, 25, 26, 28, 29):
            save_rgb(FOLDER / f"upper_{second:02d}.png", views[index])
    pygame.image.save(sheet, str(FOLDER / "timeline_registered.png"))
    return views, {
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "frames": len(views),
        "fps": 30,
        "last_frame_s": (len(views) - 1) / 30,
        "time_scope": "30 Hz CFR analysis samples, source starts at 0.023222 s; timing uncertainty at least one source frame",
        "registration": "red-frame homography extended to photo upper ROI; residual camera error remains",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--photo-only", action="store_true")
    parser.add_argument("--keep-cache", action="store_true")
    args = parser.parse_args()
    FOLDER.mkdir(parents=True, exist_ok=True)
    pygame.font.init()
    report = {"photo": photo_study()}
    if not args.photo_only:
        views, report["video"] = video_study()
        if args.keep_cache:
            np.savez_compressed(FOLDER / "registered_upper.npz", frames=views)
    (FOLDER / "measurements.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                key: {k: v for k, v in value.items() if not k.endswith("centers")}
                for key, value in report.items()
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
