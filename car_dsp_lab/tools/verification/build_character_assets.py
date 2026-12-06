"""Build reviewed dot masks/textures; never ship analysis video or infer hidden pixels silently."""

import hashlib
import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT

ASSETS = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000"
OUTPUT = PROJECT_ROOT / "reports/reference_9000/character_build"
PITCH = (6.65, 6.7)

# Transcribed against the enlarged photo. Ground is deliberately a separate layer.
LEFT = [
    "",
    "1:5 12:16",
    "1:6 10:17",
    "3:6 9:18",
    "3:6 8:20",
    "3:6 7:23",
    "3:20 23",
    "4:20 24",
    "6:11 12:16 17:20 25",
    "8:10 17:20",
    "8:10 17 19",
    "5 7:10 16 19",
    "6:8 9 16 19",
    "7 9 15 19",
    "7 9 13:15 18:20",
    "6:8 9 13:15 17:20",
    "",
    "",
]
RIGHT = [
    "",
    "1:4",
    "1:6",
    "3:5 9:14",
    "3:5 8:16 21:23",
    "2:5 7:17 20:24",
    "2:5 7:18 18:23",
    "2:20",
    "2:18",
    "3:9 10:13 14:18",
    "6:8 15:17",
    "6:8 15",
    "5:7 8 14",
    "5 8:10 14 17:19",
    "5 10 14 18:20",
    "4:6 10 14 19",
    "3:6 13:15",
    "4",
]
STRAIGHT = LEFT[:9] + [
    "8:10 17:19",
    "8:10 10 16:18 19",
    "7:9 11 15:17 19:21",
    "7:9 12 14:16 20",
    "6:8 12:14 13:15 20",
    "6:8 13:15 19:21",
    "5:8 12:15 18:21",
    "",
    "",
]
STRAIGHT[5:9] = ["3:6 7:26", "3:20", "4:20", "6:11 12:16 17:20"]
OPEN = LEFT[:9] + [
    "7:9 10 17:19",
    "6:8 10:12 16 18:20",
    "5:7 11:13 16 19:21",
    "5:7 12 15 20:22",
    "4:6 12:14 14:16 20:22",
    "3:5 13:15 21:23",
    "2:5 12:15 20:24",
    "",
    "",
]


def mask(segments, width):
    rows = np.zeros((len(segments), width), bool)
    for y, tokens in enumerate(segments):
        for token in tokens.split():
            ends = [int(t) for t in token.split(":")]
            start, stop = ends if len(ends) == 2 else (ends[0], ends[0] + 1)
            rows[y, start:stop] = True
    return rows


def write_json(name, data):
    (ASSETS / name).write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    photo = pygame.image.load(str(ASSETS / "display_photo.png"))
    rgb = pygame.surfarray.array3d(photo).transpose(1, 0, 2)
    light = np.minimum(rgb[..., 1], rgb[..., 2]).astype(float)
    shapes = {}

    def shape(name, rows, anchor=(0, 0), source=None, origin=None, photo_rows=9):
        rows = np.asarray(rows, bool)
        confidence = np.full(rows.shape, 1 if source is None else 2, np.uint8)
        if origin is not None:
            cy, cx = np.indices(rows.shape)
            observed = map_coordinates(
                light, [origin[1] + cy * PITCH[1], origin[0] + cx * PITCH[0]], order=1
            )
            # Even a visually reviewed boundary may be ambiguous after resampling.
            ambiguous = (rows & (observed < 200)) | (~rows & (observed > 60))
            confidence[ambiguous] = 1
        # Behind the horizon, foreground membership cannot be read from a single photo.
        if source and name.startswith("walk_"):
            confidence[photo_rows:14] = 1
            confidence[12, 10:14] = 0
            if name == "walk_a":
                confidence[:3, 26] = 0  # A star lies inside the crop but is not part of the camel.
        points = []
        for y, x in np.argwhere(rows):
            px, py = float(x * PITCH[0]), float(y * PITCH[1])
            if origin is not None:
                xx, yy = np.meshgrid(np.arange(-2, 3), np.arange(-2, 3))
                weights = np.maximum(
                    0,
                    map_coordinates(light, [yy + origin[1] + py, xx + origin[0] + px], order=1)
                    - 60,
                )
                if weights.sum():
                    px += float(np.sum(xx * weights) / weights.sum())
                    py += float(np.sum(yy * weights) / weights.sum())
            points.append([int(x), int(y), round(px, 3), round(py, 3)])
        shapes[name] = {
            "rows": ["".join("1" if b else "0" for b in row) for row in rows],
            "confidence": ["".join(map(str, row)) for row in confidence],
            "points": points,
            "anchor": list(anchor),
            "source": source
            or {
                "type": "restored",
                "video_s": [0.533, 1.467, 3.333, 5.667],
                "note": "Video silhouette reconstruction; hidden dot membership is provisional.",
            },
            "photo_origin": origin,
        }

    shape(
        "walk_a",
        mask(LEFT, 27),
        (12 * PITCH[0], 15 * PITCH[1]),
        {
            "type": "photo_reviewed",
            "rect": [502, 46, 171, 111],
            "note": "Visible head, hump, tail and feet reviewed; horizon overlaps remain inferred.",
        },
        (502, 49),
    )
    shape(
        "walk_c",
        mask(RIGHT, 27),
        (12 * PITCH[0], 17 * PITCH[1]),
        {
            "type": "photo_reviewed",
            "rect": [1227, 40, 160, 120],
            "note": "Visible pose reviewed separately from walk_a.",
        },
        (1227, 44),
    )
    shape("walk_b", mask(STRAIGHT, 27), (12 * PITCH[0], 15 * PITCH[1]))
    shape("walk_d", mask(OPEN, 27), (12 * PITCH[0], 15 * PITCH[1]))

    yy, xx = np.indices((9, 9))
    disk = ((xx - 4) ** 2 + (yy - 4) ** 2) <= 20
    for name, rows in {
        "full": disk,
        "half": disk & (xx >= 4),
        "crescent": disk & (((xx - 2) ** 2 + (yy - 4) ** 2) > 17),
        "dark": np.zeros_like(disk),
    }.items():
        shape(
            "moon_" + name,
            rows,
            source={
                "type": "photo_reviewed" if name == "full" else "restored",
                "video_s": [0, 1, 2, 3, 5, 6],
            },
            origin=(234, 38) if name == "full" else None,
        )
    yy, xx = np.indices((10, 19))
    edge = (xx == 9 - yy) | (xx == 9 + yy)
    for name, rows in {
        "full": edge | ((xx >= 9 - yy) & (xx <= 9)),
        "outline": edge,
        "sparse": edge & (yy % 2 == 0),
    }.items():
        shape(
            "pyramid_" + name,
            rows,
            source={
                "type": "photo_reviewed" if name == "full" else "restored",
                "video_s": [0, 1, 2, 3, 6],
            },
            origin=(1433, 53) if name == "full" else None,
        )
    for name, rows in {
        "dot": [[1]],
        "cross": [[0, 1, 0], [1, 1, 1], [0, 1, 0]],
        "diamond": [[0, 1, 0], [1, 0, 1], [0, 1, 0]],
    }.items():
        shape("star_" + name, rows, (0, 0) if name == "dot" else PITCH)

    ground = [
        [72, 103],
        [151, 111],
        [221, 117],
        [293, 124],
        [365, 132],
        [421, 140],
        [499, 133],
        [536, 126],
        [609, 121],
        [660, 116],
        [734, 109],
        [848, 117],
        [932, 125],
        [1000, 132],
        [1054, 140],
        [1095, 148],
        [1185, 140],
        [1253, 133],
        [1290, 125],
        [1356, 118],
        [1432, 118],
        [1517, 114],
        [1583, 123],
        [1657, 130],
        [1724, 138],
        [1748, 138],
    ]
    calibration = json.loads(
        (PROJECT_ROOT / "reports/reference_9000/character_study/measurements.json").read_text(
            encoding="utf-8"
        )
    )["photo"]
    grid = {
        "version": 1,
        "roi": [12, 10, 1752, 158],
        "pitch": PITCH,
        "columns": 265,
        "rows": 24,
        "x_centers": [x - 12 for x in calibration["x_centers"]],
        "y_centers": [y - 10 for y in calibration["y_centers"]],
        "render_scale": 1.0,
        "texture": "character_texture.png",
        "shapes": "character_shapes.json",
        "motion": "character_motion.json",
        "provenance": "Photo-space calibration, not confirmed hardware pixel count; static photo 10b78cb1 and CARTUNE first video.",
        "ground_steps": ground,
    }
    stars = [
        [88, 67, "dot"],
        [150, 76, "cross"],
        [459, 83, "dot"],
        [680, 57, "cross"],
        [973, 96, "dot"],
        [988, 116, "cross"],
        [1114, 105, "dot"],
        [1133, 91, "dot"],
        [1152, 99, "dot"],
        [1133, 132, "dot"],
        [1177, 57, "dot"],
        [1590, 66, "dot"],
        [1671, 96, "dot"],
        [1734, 75, "dot"],
    ]
    motion = {
        "version": 1,
        "speed_width_per_s": 0.0597674959,
        "spacing_px": 725.0,
        "origin_anchor": [581.8, 149.5],
        "alternate_y": 8.4,
        "gait": [
            [0.491666667, "walk_a"],
            [0.491666667, "walk_b"],
            [0.491666667, "walk_c"],
            [0.491666667, "walk_d"],
        ],
        "background_period_s": 6.933333333,
        "background_offset_s": 0.34,
        "moon": [
            [0, "moon_full"],
            [0.19, "moon_half"],
            [0.34, "moon_crescent"],
            [0.44, "moon_dark"],
            [0.53, "moon_crescent"],
            [0.69, "moon_half"],
            [0.84, "moon_full"],
        ],
        "pyramid": [
            [0, "pyramid_full"],
            [0.25, "pyramid_outline"],
            [0.34, "pyramid_sparse"],
            [0.55, "pyramid_outline"],
            [0.7, "pyramid_full"],
        ],
        "moon_position": [234, 38],
        "pyramid_position": [1433, 53],
        "stars": stars,
        "provenance": "Time-driven approximation. Background and gait clocks are independent; sound coupling and hidden pixels are unverified. Photo composition is time zero, not video time zero.",
    }
    write_json("character_grid.json", grid)
    write_json(
        "character_shapes.json",
        {
            "version": 1,
            "confidence_key": {"0": "unknown", "1": "restored", "2": "photo_reviewed"},
            "shapes": shapes,
        },
    )
    write_json("character_motion.json", motion)

    # The emitter's optical profile is measured from an isolated horizon dot.
    patch = rgb[95:112, 73:90].astype(float)
    patch = np.maximum(0, patch - np.percentile(patch, 8, axis=(0, 1)))
    intensity = patch.mean(axis=2)
    cy, cx = np.unravel_index(intensity.argmax(), intensity.shape)
    y, x = np.mgrid[-8:9, -8:9]
    patch = np.stack(
        [
            map_coordinates(patch[..., c], [y + cy, x + cx], order=1, mode="constant")
            for c in range(3)
        ],
        axis=2,
    )
    # Keep a compact core and continuous soft halo, free from neighboring bright dots.
    r = np.hypot(x, y)
    optical = np.clip(np.exp(-((r / 3.1) ** 4)) + 0.65 * np.exp(-0.5 * (r / 5.0) ** 2), 0, 1)
    optical = gaussian_filter(optical, 0.3)
    texture = np.clip(0.9 * optical[..., None] * (235, 255, 255) + 0.1 * patch, 0, 255).astype(
        np.uint8
    )
    pygame.image.save(
        pygame.surfarray.make_surface(texture.transpose(1, 0, 2)),
        str(ASSETS / "character_texture.png"),
    )
    grid["texture_sha256"] = hashlib.sha256(
        (ASSETS / "character_texture.png").read_bytes()
    ).hexdigest()
    write_json("character_grid.json", grid)
    print(json.dumps({"shapes": len(shapes), "output": str(ASSETS)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
