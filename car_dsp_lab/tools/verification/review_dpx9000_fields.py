"""Compare actual held DSP playback to the larger HD source and audit silence."""

import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from review_dpx9000_effects import f1, rectify, source_frame
from scipy.ndimage import gaussian_filter, map_coordinates
from study_dpx9000_remaining import card, render

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_modes import ASSETS
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/dsp_review_20261113"


def read_cores(rgb, quad):
    """Use the already established HD camera colour calibration and a narrow core."""
    y, x = coordinates(quad, 64, 32)
    smooth = gaussian_filter(rgb.astype(float), (0.4, 0.4, 0))
    v = np.max(
        [
            np.stack(
                [map_coordinates(smooth[..., c], [y + dy, x + dx], order=1) for c in range(3)], -1
            )
            for dy, dx in ((0, 0), (-0.8, 0), (0.8, 0), (0, -0.8), (0, 0.8))
        ],
        0,
    )
    r, g, b = np.moveaxis(v, -1, 0)
    white = np.indices((32, 64)).sum(0) % 2 == 0
    return (
        ~white & (r > 195) & (r - g > 20) & (r - b > 45),
        white & (g > 175) & (b > 150) & (g >= r * 0.8) & (b >= r * 0.75),
    )


def main():
    """Review source-timed playback, not merely whether an input mask draws."""
    pygame.display.init()
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    display = Display9000(config)
    metadata = json.loads((ASSETS / "sound_fields.json").read_text(encoding="utf-8"))
    scores = []
    for key, data in metadata["scenes"].items():
        engine = display.sound_fields[key]
        seq = engine.motion
        indices = sorted(
            {
                0,
                len(seq.frames) // 4,
                len(seq.frames) // 2,
                3 * len(seq.frames) // 4,
                len(seq.frames) - 1,
            }
        )
        sheet = pygame.Surface((1920, len(indices) * 348))
        for row, index in enumerate(indices):
            engine.reset()
            age = engine.entry_s + index / seq.fps
            red, white = engine.render(age, 0, age, animate=True)
            item = data["motion"]
            second = item["start_s"] + index / item["fps"]
            raw = source_frame("youtube", second)
            expected = read_cores(raw, item["quad_xy"])
            canvas, panel, actual = render(
                renderer, config, Visual9000(Info9000("dsp", data["name"]), red, white)
            )
            score = {
                "key": key,
                "phase": "normal",
                "source_time_s": second,
                "red": f1(actual[0], expected[0]),
                "white": f1(actual[1], expected[1]),
            }
            scores.append(score)
            sheet.blit(
                card(
                    f"{data['name']} HD {second:.3f}s / silent playback",
                    rectify(raw, item["quad_xy"], (640, 320)),
                    panel,
                ),
                (0, row * 348),
            )
            if row == 2:
                pygame.image.save(canvas, str(OUT / f"screen_{key}.png"))
        pygame.image.save(sheet, str(OUT / f"overlay_{key}.png"))
        # Entry starts with this selection's curtain, rather than the preceding
        # source field. Check the start, reveal and final entry states separately.
        item = data["entry"]
        sheet = pygame.Surface((1920, 3 * 348))
        for row, index in enumerate((0, item["shape"][0] // 2, item["shape"][0] - 1)):
            engine.reset()
            age = index / item["fps"]
            red, white = engine.render(age, 0, age, animate=True)
            second = item["start_s"] + age
            raw = source_frame("youtube", second)
            expected = read_cores(raw, item["quad_xy"])
            _, panel, actual = render(
                renderer, config, Visual9000(Info9000("dsp", data["name"]), red, white)
            )
            scores.append(
                {
                    "key": key,
                    "phase": "entry",
                    "source_time_s": second,
                    "red": f1(actual[0], expected[0]),
                    "white": f1(actual[1], expected[1]),
                }
            )
            sheet.blit(
                card(
                    f"{data['name']} selection {second:.3f}s",
                    rectify(raw, item["quad_xy"], (640, 320)),
                    panel,
                ),
                (0, row * 348),
            )
        pygame.image.save(sheet, str(OUT / f"entry_{key}.png"))
        print(key, flush=True)
    # Real display forwarding in silence, all eleven scenes and their timeout.
    silent = []
    for key in display.sound_fields:
        d = Display9000(config)
        d.action("skip")
        d.begin_scene(key, preview=True)
        poses = set()
        for t in np.arange(0, 6, 1 / 60):
            frame = d.tick(t, [0] * 11, 0, np.zeros(11))
            if t > 2:
                poses.add(frame.red.tobytes() + frame.white.tobytes())
        d.tick(10, [0] * 11, 0, np.zeros(11))
        silent.append(
            {
                "key": key,
                "normal_poses_in_silence": len(poses),
                "expires_at_10s": not d.state.dsp_active,
                "parent_dsp_still_off": not d.state.dsp_enabled,
            }
        )
    failed = [r for r in scores if min(r["red"]["f1"], r["white"]["f1"]) < 0.9]
    report = {
        "scope": "Fixed source times; actual render(animate=True) and actual Pygame pixels. Camera bloom is not a shape target.",
        "scores": scores,
        "silent_visits": silent,
        "failed": failed,
        "excluded_unqualified_exposures": {
            key: item["excluded_exposures"]
            for key, item in metadata["scenes"].items()
            if item.get("excluded_exposures")
        },
    }
    (OUT / "review.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"cases": len(scores), "failed": failed, "silent": silent}), flush=True)


if __name__ == "__main__":
    main()
