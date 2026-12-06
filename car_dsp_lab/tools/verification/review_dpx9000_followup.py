"""Compare the actual Pygame output with registered native camera cores.

The reference classifier is separate from the asset builder. It reads original
movie pixels at fixed emitter coordinates, not the generated point table.
Report per-colour foreground F1; unlit background never inflates the score.
"""

import hashlib
import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from rebuild_dpx9000_followup import HD, IG, OUT
from review_dpx9000_effects import occupancy, rectify, save, source_frame
from scipy.ndimage import map_coordinates

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer


def camera_points(rgb, quad, source):
    """Classify native core apertures without the builder's denoising or repair."""
    yy, xx = coordinates(quad, 64, 32)
    aperture = np.max(
        [
            np.stack(
                [
                    map_coordinates(rgb[..., c].astype(float), [yy + dy, xx + dx], order=1)
                    for c in range(3)
                ],
                -1,
            )
            for dy, dx in ((0, 0), (0.55, 0), (-0.55, 0), (0, 0.55), (0, -0.55))
        ],
        0,
    )
    r, g, b = np.moveaxis(aperture, -1, 0)
    y, x = np.indices((32, 64))
    sites = (x + y) % 2 == 0
    red = (r > 230) & (r - b > (35 if source == "youtube" else 40)) & ~sites
    white = (
        (g > (210 if source == "youtube" else 225))
        & (b > (190 if source == "youtube" else 200))
        & sites
    )
    return red, white


def f1(seen, expected):
    """Count foreground errors explicitly, including every extra or missing core."""
    tp = int(np.count_nonzero(seen & expected))
    fp = int(np.count_nonzero(seen & ~expected))
    fn = int(np.count_nonzero(~seen & expected))
    return {
        "f1": 2 * tp / max(1, 2 * tp + fp + fn) if seen.any() or expected.any() else 1.0,
        "true_positive": tp,
        "extra": fp,
        "missing": fn,
    }


def supplied_holdouts(renderer, config, display):
    """Review supplied stills not used for emitter fitting; do not score unknown phase."""
    views = []
    sources = (
        ("opening", 24, "opening_reference", [(0, 0), (377, 0), (377, 197), (0, 197)]),
        ("driving", 36, "driving_reference", [(32, 25), (155, 24), (158, 85), (30, 89)]),
    )
    sheet = pygame.Surface((1920, 2 * 345))
    sheet.fill((0, 0, 0))
    font = pygame.font.SysFont("meiryo", 15)
    for row, (name, index, filename, quad) in enumerate(sources):
        original = pygame.image.load(OUT / "user_originals" / f"{filename}.png")
        source = rectify(pygame.surfarray.array3d(original).transpose(1, 0, 2), quad, (640, 320))
        cells = display.patterns.sequences[name].frames[index]
        visual = Visual9000(
            Info9000("empty"), ((cells & 1) > 0).astype(float), ((cells & 2) > 0).astype(float)
        )
        canvas = renderer.canvas([0] * 11, visual=visual)
        app = pygame.surfarray.array3d(
            pygame.transform.smoothscale(canvas.subsurface(config.center_roi), (640, 320))
        ).transpose(1, 0, 2)
        overlay = ((source.astype(float) + app) / 2).astype(np.uint8)
        for col, (label, image) in enumerate(
            (
                ("supplied still", source),
                ("Pygame / similar pose", app),
                ("structural overlay / phase unknown", overlay),
            )
        ):
            sheet.blit(
                font.render(f"{name}: {label}", True, (230, 240, 240)), (col * 640 + 3, row * 345)
            )
            sheet.blit(
                pygame.surfarray.make_surface(image.transpose(1, 0, 2)), (col * 640, row * 345 + 25)
            )
        views.append(
            {
                "name": name,
                "image": filename,
                "point_fitting_input": False,
                "phase_exact": False,
                "use": "Visible structure only; no numeric F1 claim",
            }
        )
    pygame.image.save(sheet, str(OUT / "supplied_holdout_comparison.png"))
    return views


def main():
    """Save source/app overlays, per-core differences, and unchanged-header proof."""
    pygame.display.init()
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    display = Display9000(config)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    cases = []
    for index in (0, 6, 12, 18, 24, 30, 33, 48, 72, 96, 111, 116):
        cases.append(("opening", index))
    for index in (0, 3, 6, 8, 9, 12, 15, 17):
        cases.append(("colour_wipe", index))
    for index in (0, 6, 12, 18, 24, 30, 36, 42, 48, 54, 60, 66, 71):
        cases.append(("driving", index))
    art = json.loads((photo.parent / "review_art.json").read_text(encoding="utf-8"))
    rows = []
    sheets = {name: [] for name in ("opening", "colour_wipe", "driving")}
    font = pygame.font.SysFont("meiryo", 16)
    for name, index in cases:
        item = art["sequences"][name]
        age = index / 30
        second = item["start_s"] + age
        source = item["source"]
        quad = HD if source == "youtube" else IG
        rgb = source_frame(source, second)
        expected = camera_points(rgb, quad, source)
        if name == "opening":
            display.action("skip")
            display.elapsed = 0
            display.action("opening")
            visual = display.tick(age, [0] * 11, 0, np.zeros(11))
        elif name == "colour_wipe":
            display.action("skip")
            display.elapsed = 0
            display.action("mode_next")
            visual = display.tick(age, [15] * 11, 4, np.ones(11))
        else:
            motion = display.patterns.motion[name]
            visual = Visual9000(Info9000("text", "Driving"), motion.at(age, 1), motion.at(age, 2))
        canvas = renderer.canvas([0] * 11, visual=visual)
        app = pygame.surfarray.array3d(canvas.subsurface(config.center_roi)).transpose(1, 0, 2)
        seen = occupancy(app, source, rendered=True)
        scores = {colour: f1(a, b) for colour, a, b in zip(("red", "white"), seen, expected)}
        rows.append(
            {
                "name": name,
                "frame": index,
                "source_s": second,
                "red": scores["red"],
                "white": scores["white"],
            }
        )
        source_aid = rectify(rgb, quad, (640, 320))
        app_aid = pygame.surfarray.array3d(
            pygame.transform.smoothscale(canvas.subsurface(config.center_roi), (640, 320))
        ).transpose(1, 0, 2)
        overlay = ((source_aid.astype(float) + app_aid) / 2).astype(np.uint8)
        diff = np.full((32, 64, 3), 10, np.uint8)
        for a, b in zip(seen, expected):
            diff[a & b] = (100, 120, 120)
            diff[a & ~b] = (255, 50, 140)
            diff[~a & b] = (255, 230, 20)
        entry = pygame.Surface((4 * 640, 345))
        entry.fill((0, 0, 0))
        difference = pygame.surfarray.array3d(
            pygame.transform.scale(
                pygame.surfarray.make_surface(diff.transpose(1, 0, 2)), (640, 320)
            )
        ).transpose(1, 0, 2)
        for col, (title, image) in enumerate(
            (
                ("source", source_aid),
                ("Pygame", app_aid),
                ("50% overlay", overlay),
                ("core difference", difference),
            )
        ):
            entry.blit(
                font.render(f"{name} {second:.3f}s / {title}", True, (230, 240, 240)),
                (col * 640 + 3, 0),
            )
            entry.blit(pygame.surfarray.make_surface(image.transpose(1, 0, 2)), (col * 640, 25))
        sheets[name].append(entry)
        if (name, index) in (
            ("opening", 24),
            ("opening", 33),
            ("driving", 30),
            ("driving", 48),
            ("colour_wipe", 8),
        ):
            save(overlay, OUT / f"overlay_{name}_{index}.png")
            pygame.image.save(canvas, str(OUT / f"app_{name}_{index}.png"))
    for name, entries in sheets.items():
        sheet = pygame.Surface((2560, len(entries) * 345))
        for i, entry in enumerate(entries):
            sheet.blit(entry, (0, i * 345))
        pygame.image.save(sheet, str(OUT / f"comparison_{name}.png"))
    baseline = json.loads((OUT / "study.json").read_text(encoding="utf-8"))["baseline"]
    header_hash = hashlib.sha256(
        display.patterns.sequences["opening_upper"].frames.tobytes()
    ).hexdigest()
    report = {
        "reference": "Original camera cores, separate classifier; no background accuracy",
        "thresholds_fixed": True,
        "camera_calibration": {"youtube": HD, "instagram": IG},
        "samples": rows,
        "opening_upper_unchanged": header_hash == baseline["opening_upper_sha256"],
        "minimum_f1": min(r[colour]["f1"] for r in rows for colour in ("red", "white")),
        "factory_pcm_response_verified": False,
    }
    report["supplied_holdout_review"] = supplied_holdouts(renderer, config, display)
    report["minimum_by_layer"] = {
        name: min(r[colour]["f1"] for r in rows if r["name"] == name for colour in ("red", "white"))
        for name in sheets
    }
    report["sampled_cores_passed"] = (
        report["minimum_f1"] >= 0.9 and report["opening_upper_unchanged"]
    )
    (OUT / "visual_scores.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "samples": len(rows),
                "minimum_f1": report["minimum_f1"],
                "header_unchanged": report["opening_upper_unchanged"],
                "failures": [r for r in rows if min(r[c]["f1"] for c in ("red", "white")) < 0.9],
            }
        )
    )
    pygame.quit()


if __name__ == "__main__":
    main()
