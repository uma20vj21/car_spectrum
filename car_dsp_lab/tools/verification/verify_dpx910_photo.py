"""Compare rendered fixed graphics to the retained real photograph, not AI text.

Source-photo brightness is calibrated against the local glass and emitter core.
Foreground silhouette IoU and character bounds exclude large black padding.
No per-letter shift, rotation, stretching, or tolerance dilation is allowed.
"""

import argparse
import hashlib
import json
import os
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from scipy.ndimage import label

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import ASSETS, Profile910
from car_dsp_lab.views.dpx910_skin import Skin910

REPORT = PROJECT_ROOT / "reports/reference_910/skin_quality"


def bounds(mask):
    """Measure the occupied width and height in original photo pixels."""
    yy, xx = np.where(mask)
    return (
        [int(xx.min()), int(yy.min()), int(xx.max() - xx.min() + 1), int(yy.max() - yy.min() + 1)]
        if len(xx)
        else None
    )


def source_component(mask, actual):
    """Check each source-photo component in its frozen box, without local fitting."""
    groups, count = label(mask, np.ones((3, 3), bool))
    entries = []
    for index in range(1, count + 1):
        expected = groups == index
        if expected.sum() < 3:
            continue
        x, y, w, h = bounds(expected)
        # Compare the complete component box with one empty pixel around it.
        # Adjacent components are never translated or merged to improve scores.
        x0, x1 = max(0, x - 1), min(mask.shape[1], x + w + 1)
        y0, y1 = max(0, y - 1), min(mask.shape[0], y + h + 1)
        a, b = mask[y0:y1, x0:x1], actual[y0:y1, x0:x1]
        union = (a | b).sum()
        entries.append(
            {
                "box": [x, y, w, h],
                "iou": float((a & b).sum() / union) if union else 1.0,
                "bounds_equal": bounds(a) == bounds(b),
            }
        )
    return entries


def main():
    """Verify proposal or installed assets and save overlays plus machine-readable evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    folder = ASSETS if args.installed else REPORT / "proposed_assets"
    meta = json.loads((folder / "photo_quality.json").read_text(encoding="utf-8"))
    source_path = PROJECT_ROOT / meta["source"]
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    source = pygame.image.load(str(source_path)).convert(32)
    original = pygame.surfarray.array3d(source).transpose(1, 0, 2)
    profile = Profile910(folder / "profile.json")
    controller = Controller910(profile, no_audio=True, clock=lambda: 0, output=Mock())
    controller.set_dsp_enabled(True)
    skin = Skin910(profile, appearance="photo")
    rendered = skin.fitted(controller.tick(), (2400, 1116)).copy()
    actual_rgb = pygame.surfarray.array3d(rendered).transpose(1, 0, 2)
    regions = json.loads(
        (PROJECT_ROOT / "docs/reference/dpx910/fixed_regions.json").read_text(encoding="utf-8")
    )["regions"]
    entries = []
    edge_a, edge_b = np.zeros((1116, 2400), bool), np.zeros((1116, 2400), bool)
    catalog = pygame.Surface((1700, 45 + len(regions) * 122))
    catalog.fill((0, 0, 0))
    font = pygame.font.SysFont("meiryo", 18)
    catalog.blit(
        font.render(
            "Real photo / actual rendered photo layer / silhouette overlay (no local fitting)",
            True,
            (210, 225, 225),
        ),
        (5, 5),
    )
    for i, region in enumerate(regions):
        name = region["name"]
        if name == "dsp":
            continue  # The user explicitly selected the independent restored logo.
        rect = [round(v * meta["scale"]) for v in region["rect"]]
        x, y, w, h = rect
        dim = region.get("always_dim", False)
        parent = "frequency" if name.startswith("frequency_") else name
        if dim:
            low, high = meta["dim_calibrations"][name]["green_levels"]
            cutoff = 9.5
        else:
            low, high = meta["calibrations"][parent]["green_levels"]
            cutoff = 118
        # The dim coating uses 19 green levels: its exact half intensity is
        # 9.5 and rounds to 10. Keep that boundary in the source classification.
        source_green = original[y : y + h, x : x + w, 1]
        expected = source_green >= (low + high) / 2 if dim else source_green > (low + high) / 2
        actual = actual_rgb[y : y + h, x : x + w, 1] > cutoff
        if region.get("negative", False):
            expected, actual = ~expected, ~actual
        union = int((expected | actual).sum())
        iou = float((expected & actual).sum() / union) if union else 1.0
        components = source_component(expected, actual)
        entries.append(
            {
                "name": name,
                "text": region["text"],
                "rect": rect,
                "dim": dim,
                "source_green_threshold": (low + high) / 2,
                "rendered_green_threshold": cutoff,
                "foreground_iou": iou,
                "bounds_equal": bounds(expected) == bounds(actual),
                "source_components": components,
            }
        )
        edge_a[y : y + h, x : x + w] |= expected
        edge_b[y : y + h, x : x + w] |= actual
        overlay = np.zeros((h, w, 3), np.uint8)
        overlay[expected] = (225, 75, 150)
        overlay[actual] = (75, 225, 205)
        overlay[expected & actual] = (230, 235, 235)
        over = pygame.surfarray.make_surface(overlay.transpose(1, 0, 2))
        top = 40 + i * 122
        catalog.blit(font.render(f"{name}  {iou:.2%}", True, (210, 225, 225)), (5, top))
        for left, patch in (
            (360, source.subsurface(rect)),
            (790, rendered.subsurface(rect)),
            (1220, over),
        ):
            catalog.blit(pygame.transform.scale(patch, (w * 2, h * 2)), (left, top))
    overlay = np.zeros((1116, 2400, 3), np.uint8)
    overlay[edge_a] = (225, 75, 150)
    overlay[edge_b] = (75, 225, 205)
    overlay[edge_a & edge_b] = (230, 235, 235)
    pygame.image.save(
        pygame.surfarray.make_surface(overlay.transpose(1, 0, 2)),
        str(REPORT / "fixed_shape_overlay.png"),
    )
    pygame.image.save(catalog, str(REPORT / "fixed_regions_overlay.png"))
    photographic = source.copy()
    rendered.set_alpha(128)
    photographic.blit(rendered, (0, 0))
    pygame.image.save(photographic, str(REPORT / "photo_overlay.png"))
    rendered.set_alpha(None)
    pygame.image.save(rendered, str(REPORT / "body_hd_2400.png"))
    for width in (1280, 1920):
        pygame.image.save(
            skin.fitted(controller.tick(), (width, round(width * 744 / 1600))),
            str(REPORT / f"body_hd_{width}.png"),
        )
    visible = [e for e in entries if not e["dim"]]
    result = {
        "basis": "Retained real-photo silhouettes, local glass/core brightness calibration. AI letter shapes rejected.",
        "installed": args.installed,
        "source_sha256_matches": hashlib.sha256(source_path.read_bytes()).hexdigest()
        == meta["source_sha256"],
        "no_geometric_tolerance": True,
        "regions": entries,
        "visible_minimum_iou": min(e["foreground_iou"] for e in visible),
        "all_visible_regions_99": all(
            e["foreground_iou"] >= 0.99 and e["bounds_equal"] for e in visible
        ),
        "all_dim_regions_99": all(
            e["foreground_iou"] >= 0.99 and e["bounds_equal"] for e in entries if e["dim"]
        ),
        "all_component_bounds_equal": all(
            c["bounds_equal"] and c["iou"] >= 0.99 for e in entries for c in e["source_components"]
        ),
        "note": "Brightness-normalized camera-photo agreement is not a recovery of undocumented hardware masks or font firmware.",
    }
    (REPORT / "photo_verification.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    controller.close()
    pygame.quit()
    print(
        json.dumps(
            {
                "minimum": result["visible_minimum_iou"],
                "failed": [
                    [e["name"], round(e["foreground_iou"], 4), e["bounds_equal"]]
                    for e in entries
                    if e["foreground_iou"] < 0.99 or not e["bounds_equal"]
                ],
            }
        )
    )
    passed = all(
        result[key]
        for key in (
            "all_visible_regions_99",
            "all_dim_regions_99",
            "all_component_bounds_equal",
            "source_sha256_matches",
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
