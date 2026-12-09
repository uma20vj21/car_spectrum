"""Measure the user-selected skin without redrawing its fixed lettering."""

import hashlib
import json
import os
import shutil

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import find_objects, label

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx910 import ASSETS

SOURCE = PROJECT_ROOT / "docs/reference/dpx910/selected_skin/selected.png"

# These rectangles describe independent lamps, not replacement typography.
LAMPS = {
    "att": [24, 690, 109, 48],
    "dsp": [215, 730, 162, 101],
    "tuner": [1622, 683, 197, 140],
    "source": [379, 742, 104, 83],
    "loudness": [486, 746, 178, 77],
    "repeat": [665, 746, 173, 77],
    "scan": [839, 745, 177, 78],
    "random": [1017, 745, 181, 78],
    "close_left": [50, 248, 149, 42],
    "close_right": [1635, 243, 155, 43],
    "open_left": [51, 647, 135, 41],
    "open_right": [1642, 643, 138, 40],
    "front_left": [164, 332, 125, 44],
    "front_right": [1544, 327, 127, 45],
    "rear_left": [162, 558, 127, 44],
    "rear_right": [1540, 552, 127, 47],
    "seat_left": [178, 377, 98, 69],
    "seat_right": [1558, 371, 101, 71],
    "lr_left": [110, 446, 180, 47],
    "lr_right": [1545, 442, 179, 48],
}

REVIEW = {
    **LAMPS,
    "inactive_seat_left": [181, 494, 91, 65],
    "inactive_seat_right": [1561, 489, 96, 64],
    "ATT_MENU_MONO_AF_ST": [24, 690, 219, 137],
    "CD_MD_inputs": [1200, 739, 425, 85],
    "left_arc": [78, 247, 183, 440],
    "right_arc": [1567, 244, 195, 439],
}
for _name, _x in zip(
    ("60", "120", "250", "500", "1k", "2k", "4k", "8k", "16k"),
    (341, 472, 606, 741, 891, 1025, 1159, 1296, 1422),
):
    REVIEW["frequency_" + _name] = [_x, 691, 72, 42]


def components(rgb, rect, *, gray=False):
    """Measure isolated original pixels; reject nearby arcs and round dots."""
    x, y, w, h = rect
    part = rgb[y : y + h, x : x + w].astype(float)
    mask = (part[..., 1] > 35) & (np.ptp(part, axis=2) < 18) if gray else part[..., 1] > 120
    objects = find_objects(label(mask)[0])
    boxes = []
    for rows, cols in objects:
        width, height = cols.stop - cols.start, rows.stop - rows.start
        if width > 18 and 3 <= height <= (8 if gray else 14):
            boxes.append([x + cols.start, y + rows.start, width, height])
    return boxes


def build():
    """Publish the unchanged image and measured dynamic coordinates together."""
    source = pygame.image.load(str(SOURCE))
    rgb = pygame.surfarray.array3d(source).transpose(1, 0, 2)
    boxes = components(rgb, [310, 233, 1220, 462], gray=True)
    if len(boxes) != 468:
        raise ValueError(f"中央セルを468箇所検出できません: {len(boxes)}")
    boxes.sort(key=lambda rect: rect[0] + rect[2] / 2)
    cells = []
    for col in range(18):
        column = sorted(boxes[col * 26 : (col + 1) * 26], key=lambda rect: rect[1])
        if max(r[0] for r in column) - min(r[0] for r in column) > 5:
            raise ValueError("セルの列が分離できません。")
        cells.extend([row, col, *rect] for row, rect in enumerate(column))
    sides = {}
    for name, rect in (("left", [12, 290, 145, 358]), ("right", [1673, 286, 149, 361])):
        measured = sorted(components(rgb, rect), key=lambda item: item[1])
        if len(measured) != 17:
            raise ValueError(f"左右の17段を検出できません: {name}/{len(measured)}")
        sides[name] = [[x - 4, y - 4, w + 8, h + 8] for x, y, w, h in measured]
    data = {
        "version": 1,
        "file": "selected_skin.png",
        "source": str(SOURCE.relative_to(PROJECT_ROOT)),
        "sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "canvas": list(source.get_size()),
        "info_rect": [25, 5, 1793, 151],
        "info_clear_rect": [16, 4, 1810, 156],
        "blank_grid_tile": [1313, 20, 476, 112],
        "cells": cells,
        "sides": sides,
        "lamps": LAMPS,
        "review_regions": REVIEW,
        "basis": "User-selected enhanced design, not a claim of physical-device recovery",
    }
    shutil.copy2(SOURCE, ASSETS / data["file"])
    (ASSETS / "selected_skin.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "canvas": data["canvas"],
                "cells": len(cells),
                "sides": {k: len(v) for k, v in sides.items()},
                "sha256": data["sha256"],
            }
        )
    )
    return data


if __name__ == "__main__":
    build()
