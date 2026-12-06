"""Review real Pygame cores against fixed native-camera observations.

The builder is not the comparison oracle. This reader uses a separate aperture
and threshold, no pose fitting or time search, and scores all physical sites.
Unknown Atlas/DSP sound-response laws are not certified by image similarity.
"""

import argparse
import json
import os
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from prepare_dpx9000_batch import frame as new_frame
from review_dpx9000_effects import f1, rectify, source_frame
from scipy.ndimage import gaussian_filter, map_coordinates
from study_dpx9000_remaining import HD_TIMES, card, render

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import SOUND_FIELDS, Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_modes import ASSETS
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/final_batch"


def independent_cores(rgb, quad):
    """Sample a fixed smaller core aperture; keep warm light and score all sites."""
    yy, xx = coordinates(quad, 64, 32)
    smooth = gaussian_filter(rgb.astype(float), (0.30, 0.30, 0))
    values = np.max(
        [
            np.stack(
                [map_coordinates(smooth[..., c], [yy + dy, xx + dx], order=1) for c in range(3)], -1
            )
            for dy, dx in ((0, 0), (-0.50, 0), (0.50, 0), (0, -0.50), (0, 0.50))
        ],
        0,
    )
    r, g, b = np.moveaxis(values, -1, 0)
    y, x = np.indices((32, 64))
    white = (x + y) % 2 == 0
    # The earlier 720p camera has strong cyan halos at G~180/B~175.
    # Retain its previously measured bright-core calibration (215/205),
    # including warm white. Do not count that halo as another emitter.
    green, blue = (215, 205) if rgb.shape[1] == 1276 else (180, 165)
    return (r > 205) & (r - b > 45) & ~white, (g > green) & (b > blue) & white


def reference(item, index):
    """Seek the labelled timestamp directly, with no best-pose substitution."""
    second = item["start_s"] + index / item["fps"]
    rgb = (
        new_frame(second)
        if item["source"] == "instagram_new"
        else source_frame(item["source"], second)
    )
    return rgb, second


def main():
    """Export overlays, actual screens and a separate temporal/count audit."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--part", choices=("images", "motion", "all"), default="all")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    display = Display9000(config)
    results = []
    fields = json.loads((ASSETS / "sound_fields.json").read_text(encoding="utf-8"))
    revision = json.loads((ASSETS / "review_art.json").read_text(encoding="utf-8"))
    batch = json.loads((ASSETS / "batch_art.json").read_text(encoding="utf-8"))
    if args.part in ("images", "all"):
        for key, data in fields["scenes"].items():
            item = data["motion"]
            engine = display.sound_fields[key]
            n = len(engine.motion.frames)
            sheet = pygame.Surface((1920, 3 * 348))
            for j, index in enumerate((n // 4, n // 2, 3 * n // 4)):
                raw, second = reference(item, index)
                expected = independent_cores(raw, item["quad_xy"])
                age = index / item["fps"]
                visual = Visual9000(
                    Info9000("dsp", SOUND_FIELDS[key]),
                    engine.geometry.at(age, 1),
                    engine.geometry.at(age, 2),
                )
                canvas, panel, actual = render(renderer, config, visual)
                score = [f1(a, e) for a, e in zip(actual, expected)]
                results.append({"name": key, "time_s": second, "red": score[0], "white": score[1]})
                aid = rectify(raw, item["quad_xy"], (640, 320))
                sheet.blit(card(f"{SOUND_FIELDS[key]} {second:.3f}s", aid, panel), (0, j * 348))
                if j == 1:
                    pygame.image.save(canvas, str(OUT / f"screen_{key}.png"))
            pygame.image.save(sheet, str(OUT / f"overlay_{key}.png"))
        # Retained HD colour identities plus repaired legacy/special layers.
        cases = [(name, second) for name, second in HD_TIMES.items() if name not in ("white_1",)]
        cases += [
            (name, None)
            for name in ("drumming", "dynamics", "source_tuner", "source_aux", "opening", "driving")
        ]
        for name, second in cases:
            item = batch["sequences"].get(name, revision["sequences"].get(name))
            sequence = display.patterns.sequences[name]
            index = (
                len(sequence.frames) // 2
                if second is None
                else round((second - item["start_s"]) * item["fps"])
            )
            raw, second = reference(item, index)
            expected = independent_cores(raw, item["quad_xy"])
            if name in ("source_tuner", "source_aux", "opening"):
                cells = sequence.frames[index]
                red, white = (cells & 1) > 0, (cells & 2) > 0
            else:
                red = display.patterns.motion[name].at(index / sequence.fps, 1)
                white = display.patterns.motion[name].at(index / sequence.fps, 2)
            canvas, panel, actual = render(
                renderer, config, Visual9000(Info9000("text", name), red, white)
            )
            bits = (
                (0,) if name.startswith("red_") else (1,) if name.startswith("white_") else (0, 1)
            )
            scores = {
                "red" if bit == 0 else "white": f1(actual[bit], expected[bit]) for bit in bits
            }
            results.append({"name": name, "time_s": second, **scores})
            pygame.image.save(
                card(f"{name} {second:.3f}s", rectify(raw, item["quad_xy"], (640, 320)), panel),
                str(OUT / f"overlay_{name}.png"),
            )
        # Quiet Atlas is a shape fixture; the band law is tested separately.
        quad = json.loads(
            (
                PROJECT_ROOT / "reports/reference_9000/final_batch_research/calibration.json"
            ).read_text(encoding="utf-8")
        )["quad_xy"]
        for second in (0, 0.1, 0.2):
            raw = new_frame(second)
            expected = independent_cores(raw, quad)[1]
            visual = Visual9000(
                Info9000("text", "Atlas"), display.patterns.empty, display.patterns.atlas.base
            )
            _, panel, actual = render(renderer, config, visual)
            results.append(
                {"name": "Atlas quiet shape", "time_s": second, "white": f1(actual[1], expected)}
            )
            pygame.image.save(
                card(f"Atlas shape {second}s", rectify(raw, quad, (640, 320)), panel),
                str(OUT / f"overlay_atlas_{second}.png"),
            )
        # Full-window text/scene placement, using actual display actions.
        display.action("skip")
        display.action("disp")
        for label, action, band in (
            ("tuner", None, 0),
            ("clock", "clock", 0),
            ("eq_curve", "eq_preset", 0),
            ("eq_60", "eq_more", 0),
            ("eq_4k", "eq_more", 6),
            ("eq_16k", "eq_more", 8),
        ):
            display.state.eq_band = band
            if action:
                display.action(action)
            visual = display.tick(display.elapsed + 3, [12] * 11, 4, np.ones(11))
            pygame.image.save(
                renderer.canvas([12] * 11, visual=visual), str(OUT / f"screen_{label}.png")
            )
        (OUT / "image_scores.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        failed = [
            r for r in results if any(v["f1"] < 0.90 for k, v in r.items() if k in ("red", "white"))
        ]
        print(json.dumps({"image_cases": len(results), "failed": failed}), flush=True)
    if args.part in ("motion", "all"):
        records = []
        began = time.perf_counter()
        for name, motion in display.patterns.motion.items():
            if name.startswith("preset_") or name in (
                "source_disc",
                "source_tuner",
                "source_aux",
                "opening",
                "colour_wipe",
                "white_1",
                "white_2",
                "white_10",
                "red_7",
            ):
                continue
            seq = motion.sequence
            bits = (1,) if name.startswith("red_") else (2,) if name.startswith("white_") else (1,2)
            for bit in bits:
                failures = []
                for index in range(len(seq.frames)):
                    a = int(motion.at(index / seq.fps, bit).sum())
                    b = int(motion.at(((index + 1) % len(seq.frames)) / seq.fps, bit).sum())
                    for fraction in (0.25, 0.5, 0.75):
                        mask = motion.at((index + fraction) / seq.fps, bit)
                        count = int(mask.sum())
                        if not min(a, b) <= count <= max(a, b):
                            failures.append([index, fraction, a, count, b])
                records.append({"name": name, "bit": bit, "count_violations": failures})
        (OUT / "motion_audit.json").write_text(
            json.dumps({"runtime_s": time.perf_counter() - began,
                        "scope":"Actual normal-loop point motion; excludes procedural Atlas/mountain/bars/frame and held entry/source artwork",
                        "cases": records}, indent=2),
            encoding="utf-8",
        )
        print(
            json.dumps(
                {
                    "motion_cases": len(records),
                    "violations": sum(len(r["count_violations"]) for r in records),
                }
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
