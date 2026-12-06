"""Review the revised runtime against independently decoded reference samples.

The native reader, centre measurement and thresholds are independent of the
asset builder. Observed poses use the original 30Hz timestamps. Unobserved 60Hz
intermediates cannot be proved against a 30fps movie. The tool reports failures
rather than changing calibration or relaxing thresholds.
"""

import json
import os
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from review_dpx9000_effects import f1, rectify, save, source_frame
from review_peak_hold import white_fixture
from scipy.ndimage import map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/review_revision"
# Fixed emitter centres, calibrated globally on glass contrast, not per picture.
QUAD = [(677.1, 375.5), (1225.25, 375.5), (1225.25, 654.35), (677.1, 654.35)]
TIMES = {
    "red_1": 205.20,
    "red_2": 208.20,
    "red_3": 212.00,
    "red_4": 215.80,
    "red_5": 220.40,
    "red_6": 224.20,
    "red_8": 233.40,
    "red_9": 238.40,
    "red_10": 243.20,
    "white_1": 209.00,
    "white_3": 254.40,
    "white_4": 260.40,
    "white_5": 264.00,
    "white_6": 268.00,
    "white_7": 272.40,
    "white_8": 278.00,
    "white_9": 282.00,
}


def reference_sites(rgb):
    """Measure original pixels at the calibrated cores, before any enlargement."""
    y, x = np.meshgrid(
        np.linspace(QUAD[0][1], QUAD[2][1], 65)[1::2],
        np.linspace(QUAD[0][0], QUAD[2][0], 129)[1::2],
        indexing="ij",
    )
    values = np.max(
        [
            np.stack(
                [
                    map_coordinates(rgb[..., c].astype(float), [y + dy, x + dx], order=1)
                    for c in range(3)
                ],
                -1,
            )
            for dy, dx in ((0, 0), (0.5, 0), (-0.5, 0), (0, 0.5), (0, -0.5))
        ],
        axis=0,
    )
    r, g, b = np.moveaxis(values, -1, 0)
    yy, xx = np.indices((32, 64))
    sites = (xx + yy) % 2 == 0
    # A fixed, independently selected bright-core test, deliberately not the
    # builder's thresholds. Do not count all the surrounding black as a match.
    return (r > 200) & (r - g > 20) & (r - b > 50) & ~sites, (g > 180) & (b > 165) & sites


def rendered_sites(surface, roi):
    """Read actual Pygame pixels rather than declaring the input mask rendered."""
    rgb = pygame.surfarray.array3d(surface.subsurface(roi)).transpose(1, 0, 2)
    y, x = np.meshgrid(
        (np.arange(32) + 0.5) * roi[3] / 32, (np.arange(64) + 0.5) * roi[2] / 64, indexing="ij"
    )
    values = np.stack(
        [map_coordinates(rgb[..., c].astype(float), [y, x], order=1) for c in range(3)], -1
    )
    r, g, b = np.moveaxis(values, -1, 0)
    return (r > 115) & (r - g > 50) & (r - b > 50), (g > 140) & (b > 130) & (g > r * 0.95)


def analytic_cases(display, renderer, config):
    """Check geometry using camera-annotated heights, not a claim of matching PCM.

    The photographed input spectrum is unknown. Isolating contour geometry from
    its input lets this check find a wrong baseline/column count independently.
    These two fixtures must never be reported as recovered sound-response laws.
    """
    results = []
    for name, second in (("white_2", 251), ("white_10", 287)):
        source = source_frame("youtube", second)
        expected = reference_sites(source)[1]
        patterns = display.patterns
        if name == "white_2":
            mask = white_fixture(expected)
        else:
            # Row 31 is the separate fixed floor/legend, outside the bars.
            expected[31] = False
            levels = []
            for band in range(11):
                rows = np.nonzero(expected[:, 5 + 5 * band : 9 + 5 * band])[0]
                levels.append(28 - rows.min() if len(rows) else 0)
            mask = patterns.bars(levels, peaks=False)
        actual = renderer.canvas(
            [0] * 11, visual=Visual9000(Info9000("text", name.upper()), np.zeros((32, 64)), mask)
        )
        drawn = rendered_sites(actual, config.center_roi)[1]
        score = f1(drawn, expected)
        results.append(
            {
                "name": name,
                "time_s": second,
                **score,
                "passed": score["f1"] >= 0.90,
                "method": "Camera-annotated contour heights; current PCM identity not tested",
            }
        )
        camera = rectify(source, QUAD, (1280, 640))
        app = pygame.surfarray.array3d(
            pygame.transform.smoothscale(actual.subsurface(config.center_roi), (1280, 640))
        ).transpose(1, 0, 2)
        save(((camera.astype(float) + app) / 2).astype(np.uint8), OUT / f"overlay_{name}.png")
    from fit_reference_frame import target

    for second, step in ((25, 8), (26, 0)):
        camera, truth, valid = target(second)
        mask = patterns.frame.at(step) * ~patterns.stagger
        actual = renderer.canvas(
            [0] * 11,
            visual=Visual9000(Info9000("text", "RED-7"), mask.astype(float), np.zeros((32, 64))),
        )
        drawn = rendered_sites(actual, config.center_roi)[0]
        expected = truth & ~patterns.stagger
        score = f1(drawn & valid, expected & valid)
        results.append(
            {
                "name": "red_7",
                "time_s": second,
                **score,
                "passed": score["f1"] >= 0.90,
                "method": "25/26s independently rectified frame; white-occluded sites excluded",
                "excluded_white_sites": int(np.count_nonzero(~valid)),
            }
        )
        app = pygame.surfarray.array3d(
            pygame.transform.smoothscale(actual.subsurface(config.center_roi), (384, 192))
        ).transpose(1, 0, 2)
        save(((camera + app) / 2).astype(np.uint8), OUT / f"overlay_red_7_{second}.png")
    return results


def main():
    """Export overlays, actual renderer scores and measured draw-time evidence."""
    pygame.display.init()
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    display = Display9000(config)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    metadata = json.loads((photo.parent / "review_art.json").read_text(encoding="utf-8"))
    results, durations = [], []
    font = pygame.font.SysFont("meiryo", 17)
    sheet = pygame.Surface((4 * 655, 5 * 370))
    sheet.fill((5, 7, 10))
    for i, (name, second) in enumerate(TIMES.items()):
        source = source_frame("youtube", second)
        bit = 1 if name.startswith("red") else 2
        elapsed = second - metadata["sequences"][name]["start_s"]
        mask = display.patterns.motion[name].at(elapsed, bit)
        empty = np.zeros((32, 64), np.float32)
        visual = Visual9000(
            Info9000("text", name.upper()), mask if bit == 1 else empty, mask if bit == 2 else empty
        )
        start = time.perf_counter()
        actual = renderer.canvas([15] * 11, visual=visual)
        durations.append((time.perf_counter() - start) * 1000)
        drawn = rendered_sites(actual, config.center_roi)[0 if bit == 1 else 1]
        expected = reference_sites(source)[0 if bit == 1 else 1]
        score = f1(drawn, expected)
        result = {
            "name": name,
            "time_s": second,
            "elapsed_s": elapsed,
            **score,
            "expected_lit": int(expected.sum()),
            "actual_lit": int(drawn.sum()),
            "passed": score["f1"] >= 0.90,
        }
        results.append(result)
        camera = rectify(source, QUAD, (1280, 640))
        app = pygame.surfarray.array3d(
            pygame.transform.smoothscale(actual.subsurface(config.center_roi), (1280, 640))
        ).transpose(1, 0, 2)
        overlay = ((camera.astype(float) + app) / 2).astype(np.uint8)
        save(overlay, OUT / f"overlay_{name}.png")
        # Blue source / yellow renderer: perfect sites become neutral white.
        diff = np.zeros((32, 64, 3), np.uint8)
        diff[expected] = (0, 140, 255)
        diff[drawn] = np.maximum(diff[drawn], (255, 190, 0))
        diff[expected & drawn] = (255, 255, 255)
        save(np.repeat(np.repeat(diff, 12, axis=0), 12, axis=1), OUT / f"difference_{name}.png")
        x, y = i % 4 * 655, i // 4 * 370
        sheet.blit(
            font.render(f"{name}  {second:.3f}s  F1={score['f1']:.3f}", True, (225, 240, 240)),
            (x + 4, y + 3),
        )
        sheet.blit(
            pygame.transform.smoothscale(
                pygame.surfarray.make_surface(overlay.transpose(1, 0, 2)), (640, 320)
            ),
            (x + 4, y + 33),
        )
        print(json.dumps(result), flush=True)
    pygame.image.save(sheet, str(OUT / "revision_overlays.png"))
    results += analytic_cases(display, renderer, config)
    report = {
        "results": results,
        "all_tested_passed": all(r["passed"] for r in results),
        "calibration": {
            "quad": QUAD,
            "per_picture_warp": False,
            "black_margins_counted": False,
            "source_rate": 30,
        },
        "draw_ms": {"mean": float(np.mean(durations)), "p95": float(np.percentile(durations, 95))},
        "not_scored": [
            "live PCM height identity (factory input unavailable)",
            "R7 bass envelope; its endpoint geometry alone is scored",
            "factory font ROM and unknown cheetah dots",
        ],
        "complete": False,
    }
    (OUT / "revision_scores.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    pygame.quit()


if __name__ == "__main__":
    main()
