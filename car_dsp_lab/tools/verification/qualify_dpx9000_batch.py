"""Qualify EQ timing, fitted-layer quality and canonical upper glyphs."""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from prepare_dpx9000_batch import frame as new_frame
from rebuild_dpx9000_art import HD
from review_dpx9000_batch import OUT, independent_cores
from review_dpx9000_effects import f1, rectify, source_frame
from review_dpx9000_revision import rendered_sites
from study_dpx9000_eq import curve_rows
from study_dpx9000_remaining import card, render

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import EQ_EXAMPLES, Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.dpx9000_text import Text9000
from car_dsp_lab.views.reference_view import ReferenceRenderer, fit_rect


def main():
    """Keep static core scores, exposure-straddled transitions and fit QA separate."""
    pygame.display.init()
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    d = Display9000(config)
    results = {"static_eq": [], "transition": [], "fitted_quality": []}
    quad = json.loads(
        (OUT.parent / "final_batch_research/calibration.json").read_text(encoding="utf-8")
    )["quad_xy"]
    for name, second, source in (
        ("Rock", 149, "new"),
        ("Flat", 161, "new"),
        ("Pops", 154, "youtube"),
        ("Dance", 157, "youtube"),
        ("Vocal", 161, "youtube"),
        ("Flat", 163, "youtube"),
    ):
        raw = new_frame(second) if source == "new" else source_frame(source, second)
        q = quad if source == "new" else HD
        expected = independent_cores(raw, q)
        red, white = d.patterns.eq_curve(EQ_EXAMPLES[name])
        canvas, panel, actual = render(
            renderer, config, Visual9000(Info9000("eq", name), red, white)
        )
        rows, confidence = curve_rows(*expected)
        drawn_rows, _ = curve_rows(*actual)
        results["static_eq"].append(
            {
                "name": name,
                "source": source,
                "time_s": second,
                "red": f1(actual[0], expected[0]),
                "white": f1(actual[1], expected[1]),
                "camera_rows": rows,
                "camera_row_confidence": confidence,
                "app_rows": drawn_rows,
                "nine_heights_match": rows == drawn_rows,
            }
        )
        pygame.image.save(
            card(f"EQ {name} {source} {second}s", rectify(raw, q, (640, 320)), panel),
            str(OUT / f"overlay_eq_{source}_{name}.png"),
        )
    sheet = pygame.Surface((1920, 5 * 348))
    for i in range(5):
        second = 156.4 + i / 30
        age = (i + 1) / 30
        raw = source_frame("youtube", second)
        expected = independent_cores(raw, HD)
        red, white = (
            d.patterns.eq_sweep(EQ_EXAMPLES["Pops"], EQ_EXAMPLES["Dance"], age)
            if age < 1 / 6
            else d.patterns.eq_curve(EQ_EXAMPLES["Dance"])
        )
        _, panel, actual = render(renderer, config, Visual9000(Info9000("eq", "Dance"), red, white))
        results["transition"].append(
            {
                "source_time_s": second,
                "app_age_s": age,
                "camera_bright_columns": np.flatnonzero(expected[1].sum(0) > 10).tolist(),
                "app_bright_columns": np.flatnonzero(actual[1].sum(0) > 10).tolist(),
                "raw_exposure_red": f1(actual[0], expected[0]),
                "raw_exposure_white": f1(actual[1], expected[1]),
            }
        )
        sheet.blit(
            card(f"EQ sweep {second:.3f}s / app {age:.3f}s", rectify(raw, HD, (640, 320)), panel),
            (0, i * 348),
        )
    pygame.image.save(sheet, str(OUT / "eq_sweep_overlay.png"))
    # Compare region-cached fitting with the full-photo scale at the exact same
    # source state, including all emitted cores. No quality downscale is used.
    visuals = []
    for kind in ("drumming", "driving"):
        motion = d.patterns.motion[kind]
        visuals.append(Visual9000(Info9000("text", kind), motion.at(0.6, 1), motion.at(0.6, 2)))
    visuals.append(Visual9000(Info9000("text", "Atlas"), d.patterns.empty, d.patterns.atlas.base))
    for size in ((640, 480), (1280, 872), (1920, 1080)):
        dest = fit_rect(renderer.background.get_size(), size)
        for visual in visuals:
            canvas = renderer.canvas([0] * 11, visual=visual)
            full = pygame.Surface(size)
            full.blit(pygame.transform.smoothscale(canvas, dest.size), dest)
            fitted = renderer.fitted([0] * 11, size, visual=visual)
            sx, sy = dest.w / canvas.get_width(), dest.h / canvas.get_height()
            x, y, w, h = config.center_roi
            roi = (
                dest.x + round(x * sx),
                dest.y + round(y * sy),
                round((x + w) * sx) - round(x * sx),
                round((y + h) * sy) - round(y * sy),
            )
            a, b = rendered_sites(fitted, roi), rendered_sites(full, roi)
            mae = float(
                np.abs(
                    pygame.surfarray.array3d(fitted).astype(float) - pygame.surfarray.array3d(full)
                ).mean()
            )
            results["fitted_quality"].append(
                {
                    "viewport": size,
                    "mode": visual.info.text,
                    "red": f1(a[0], b[0]),
                    "white": f1(a[1], b[1]),
                    "mean_rgb_difference_255": mae,
                }
            )
            if size == (1280, 872) and visual.info.text == "drumming":
                pygame.image.save(fitted, str(OUT / "fitted_drumming.png"))
    # Existing masters must remain byte-identical inside every rendered glyph.
    font = Text9000()
    glyphs = []
    for char, details in font.numerals.items():
        expected = pygame.surfarray.array3d(font.atlas.subsurface(details["atlas"]))
        actual = pygame.surfarray.array3d(font.glyph(char))[
            : expected.shape[0], font.numeric_top : font.numeric_top + expected.shape[1]
        ]
        glyphs.append(
            {
                "char": char,
                "pixel_equality": float((actual == expected).all(2).mean()),
                "width_px": actual.shape[0],
                "height_px": actual.shape[1],
            }
        )
    for char in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-/":
        expected = pygame.surfarray.array3d(font.points(font.bank[char]))
        actual = pygame.surfarray.array3d(font.glyph(char))
        glyphs.append(
            {
                "char": char,
                "pixel_equality": float((actual == expected).all(2).mean()),
                "width_px": actual.shape[0],
                "height_px": actual.shape[1],
            }
        )
    results["glyph_scope"] = (
        "Exact approved Chaparral/restored-aid masters; not factory alphabet identification"
    )
    results["common_glyphs"] = glyphs
    results["photometric_limitations"] = (
        "New EQ red cores are washed into neighbouring white light; report raw colour F1 rather than loosening the gate. "
        "Nine mark heights are independently measured; their six-column/two-row geometry remains calibrated from the clearer YouTube. "
        "Transition photographs straddle multiple poses; raw-exposure F1 is diagnostic and is not a 90% pass claim."
    )
    (OUT / "qualification.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "static_eq": results["static_eq"],
                "fitted_quality": results["fitted_quality"],
                "glyphs": len(glyphs),
                "glyph_min": min(v["pixel_equality"] for v in glyphs),
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
