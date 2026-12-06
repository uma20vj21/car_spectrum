"""Inspect bold-letter defects and Aquamarine loops without installing changes.

Keep native photographs, denoised/registered aids and actual Pygame output
separate. This tool records evidence; it does not write application assets.
"""

import json
import os
import shutil

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from rebuild_dpx9000_art import HD, HEADER, decode
from review_dpx9000_effects import rectify, source_frame
from scipy.ndimage import gaussian_filter, label
from study_dpx9000_remaining import core_points

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.dpx9000 import Info9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_modes import ASSETS
from car_dsp_lab.views.dpx9000_text import Text9000

OUT = PROJECT_ROOT / "reports/reference_9000/bold_aquamarine_20261115"
USER = "C:/Users/34gtr/AppData/Local/Temp/codex-clipboard-0ab758de-6ea5-4ac2-88ce-ea1c2683d846.png"


def image(rgb):
    """Convert analysis RGB into a surface without changing its shape."""
    return pygame.surfarray.make_surface(np.asarray(rgb, np.uint8).transpose(1, 0, 2))


def holes(mask):
    """List enclosed dark regions; large letter counters are intentional holes."""
    regions, count = label(~mask, np.ones((3, 3)))
    result = []
    for index in range(1, count + 1):
        y, x = np.nonzero(regions == index)
        if (
            (x == 0).any()
            or (x == mask.shape[1] - 1).any()
            or (y == 0).any()
            or (y == mask.shape[0] - 1).any()
        ):
            continue
        result.append(
            {
                "area": len(x),
                "bounds_xywh": [int(x.min()), int(y.min()), int(np.ptp(x) + 1), int(np.ptp(y) + 1)],
            }
        )
    return result


def diagonal(mask):
    """Report phase concentration, without treating this diagnostic as a verdict."""
    yy, xx = np.indices(mask.shape)
    best = (0, 0, 0)
    for sign in (-1, 1):
        for period in range(7, 17):
            phase = (xx + sign * yy) % period
            values = np.bincount(phase[mask], minlength=period)
            ratio = float(np.sort(values)[-3:].sum() / max(1, mask.sum()))
            if ratio > best[0]:
                best = ratio, sign, period
    return {"top_three_phase_fraction": best[0], "sign": best[1], "period": best[2]}


def main():
    """Save time-labelled source contacts, whole-loop diagnostics and font masks."""
    OUT.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    font = pygame.font.SysFont("arial", 17)
    text = Text9000()
    config, _ = load_reference()
    display = Display9000(config)
    revision = json.loads((ASSETS / "review_art.json").read_text(encoding="utf-8"))
    hall = json.loads((ASSETS / "hall_header.json").read_text(encoding="utf-8"))
    shutil.copy2(USER, OUT / "user_eq_current.png")
    user = pygame.surfarray.array3d(pygame.image.load(USER)).transpose(1, 0, 2)
    pygame.image.save(
        pygame.transform.scale(
            image(gaussian_filter(user.astype(float), (0.35, 0.35, 0))),
            (user.shape[1] * 5, user.shape[0] * 5),
        ),
        str(OUT / "user_eq_denoised_aid.png"),
    )
    records = {}
    for name, rows in (("EQ", revision["header"]["bold_eq"]["rows"]), ("Hall", hall["hall_rows"])):
        mask = np.array([[v == "1" for v in row] for row in rows])
        records[name] = {"grid_wh": list(mask.shape[::-1]), "enclosed_dark_regions": holes(mask)}
        pygame.image.save(
            pygame.transform.scale(
                image(mask[..., None] * np.array((190, 255, 248))),
                (mask.shape[1] * 8, mask.shape[0] * 8),
            ),
            str(OUT / f"current_{name}_mask.png"),
        )
    for name, info in (("EQ", Info9000("eq", "Pops")), ("Hall", Info9000("dsp", "Theater"))):
        pygame.image.save(text.render(info), str(OUT / f"current_{name}_header.png"))
    eq_times = (153.6, 154.1, 155, 156.0)
    headers = pygame.Surface((1640, len(eq_times) * 202))
    for index, second in enumerate(eq_times):
        raw = source_frame("youtube", second)
        headers.blit(
            font.render(f"YouTube {second:g}s / registered header", True, (235, 245, 245)),
            (3, index * 202),
        )
        headers.blit(image(rectify(raw, HEADER, (1640, 174))), (0, index * 202 + 25))
    pygame.image.save(headers, str(OUT / "eq_source_headers.png"))
    # See the source before/after both loop limits, not just a chosen middle pose.
    red_times = (218, 218.1, 218.2, 220.8, 221.0, 221.2, 221.4, 221.6, 221.7, 221.8)
    sheet = pygame.Surface((1920, len(red_times) * 348))
    for row, second in enumerate(red_times):
        raw = source_frame("youtube", second)
        reference = image(rectify(raw, HD, (640, 320)))
        red, _ = core_points(raw, HD)
        source_cores = decode(red.astype(np.uint8))
        sequence = display.patterns.sequences["red_5"]
        age = (
            max(0, second - sequence.data_start)
            if hasattr(sequence, "data_start")
            else max(0, second - 218)
        )
        actual = display.patterns.motion["red_5"].at(age, 1)
        current = decode(actual.astype(np.uint8))
        for column, (title, picture) in enumerate(
            (
                ("source", reference),
                ("source red cores", source_cores),
                ("current red replay", current),
            )
        ):
            sheet.blit(
                font.render(f"{second:.3f}s / {title}", True, (235, 245, 245)),
                (column * 640 + 3, row * 348),
            )
            sheet.blit(pygame.transform.scale(picture, (640, 320)), (column * 640, row * 348 + 26))
    pygame.image.save(sheet, str(OUT / "red_loop_source_contact.png"))
    loop_records = {}
    for name, bit in (("red_5", 1), ("white_5", 2)):
        seq = display.patterns.sequences[name]
        values = []
        for i, frame in enumerate(seq.frames):
            mask = frame & bit > 0
            values.append({"index": i, "points": int(mask.sum()), **diagonal(mask)})
        a = display.patterns.motion[name].at(0.45, bit)
        b = display.patterns.motion[name].at(0.45 + seq.duration, bit)
        loop_records[name] = {
            "duration_s": seq.duration,
            "frame_count": len(seq.frames),
            "exact_repeat": bool(np.array_equal(a, b)),
            "frames": values,
        }
    # Source-fitted circles expose actual measured centre/radius changes.
    rings = revision["sequences"]["white_5"]
    stats = [
        [i / rings["fps"], circles]
        for i, circles in enumerate(rings.get("circles", []))
        if i % 5 == 0
    ]
    report = {
        "status": "research only; no application source/assets/preferences modified",
        "fonts": records,
        "loops": loop_records,
        "source_circle_samples": stats,
        "source_times": {"red_contact": red_times, "EQ_headers": eq_times},
        "uncertainty": "Recorded bubble geometry is observable; its precise factory audio response is not recovered from these short video-only sources.",
    }
    (OUT / "research.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "font_regions": records,
                "loop_periods": {
                    k: (v["duration_s"], v["exact_repeat"]) for k, v in loop_records.items()
                },
            }
        )
    )


if __name__ == "__main__":
    main()
