"""Record real Pygame output from sound through silence and top-edge exit.

The new silence behaviour is the user's request. Original-footage overlays
validate unchanged circle geometry, not an undocumented factory silence law.
"""

import hashlib
import json
import os
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
import verify_dpx9000_bold_aquamarine as geometry
from study_dpx9000_remaining import render

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_bubbles import Bubble
from car_dsp_lab.processing.dpx9000_modes import ASSETS
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/bubble_tail_20261115"
BACKUP = PROJECT_ROOT / "backups/dpx9000_bubble_tail_20261115"


def silence_timeline(config, renderer):
    """Feed real 1 kHz PCM then select silence; no sound device is opened."""
    now = [0.0]
    controller = ReferenceController(
        config, no_audio=True, output=Mock(no_audio=True), clock=lambda: now[0]
    )
    records, checks, panels = [], [], []
    try:
        display = controller.display
        display.action("skip")
        display.state.custom, display.state.analyzer = False, 4
        controller.select("tone_1000")
        for frame in range(121):
            now[0] = frame / 60
            controller.tick()
        live = list(display.patterns.bubbles.items)
        identities = {id(item) for item in live}
        previous_y = {id(item): item.y for item in live}
        controller.select("silence")
        for frame in range(301):
            now[0] = 2 + frame / 60
            controller.tick()
            items = display.patterns.bubbles.items
            checks.append(all(id(item) in identities for item in items))
            checks.append(all(item.y <= previous_y[id(item)] + 1e-9 for item in items))
            previous_y = {id(item): item.y for item in items}
            if frame not in (0, 45, 90, 135, 180, 300):
                continue
            age = frame / 60
            named = controller.visual
            _, panel, actual = render(renderer, config, named)
            display.state.custom, display.state.white, display.state.red = True, 4, 11
            custom = display.tick(display.elapsed, [0] * 11, 0, np.zeros(11))
            _, custom_panel, custom_cores = render(renderer, config, custom)
            display.state.custom = False
            same = np.array_equal(actual[1], custom_cores[1])
            checks.append(same)
            records.append(
                {
                    "silence_s": age,
                    "objects": len(items),
                    "white_sites": int(actual[1].sum()),
                    "silence_gate_active": display.patterns.active,
                    "named_matches_independent_wht5": same,
                    "centres_xy": [[round(b.x, 3), round(b.y, 3)] for b in items],
                }
            )
            panels.append((f"Silence +{age:g}s | {len(items)} objects", panel, custom_panel))
        checks.extend(
            (
                records[1]["white_sites"] > 0,
                not records[1]["silence_gate_active"],
                records[-1]["objects"] == 0,
                records[-1]["white_sites"] == 0,
            )
        )
        font = pygame.font.SysFont("arial", 22)
        sheet = pygame.Surface((1280, len(panels) * 344))
        for row, (title, panel, custom_panel) in enumerate(panels):
            for column, (name, current) in enumerate(
                (("Aquamarine", panel), ("WHT-5", custom_panel))
            ):
                sheet.blit(
                    font.render(f"{name} | {title}", True, (220, 255, 250)),
                    (column * 640 + 8, row * 344 + 4),
                )
                sheet.blit(
                    pygame.transform.smoothscale(current, (640, 316)),
                    (column * 640, row * 344 + 28),
                )
        pygame.image.save(sheet, str(OUT / "silence_timeline.png"))
        return {
            "input": "2s real 1 kHz PCM then silence, audio output disabled",
            "frames": records,
            "all_checks_pass": all(checks),
        }
    finally:
        controller.close()


def top_edge(config, renderer):
    """Keep the lower rim visible after the circle centre crosses the top."""
    engine = geometry.AquamarineBubbles()
    circle = Bubble(31.4, 15.2, 7.25, 18, 0)
    engine.items = [circle]
    result = []
    sheet = pygame.Surface((1600, 188))
    font = pygame.font.SysFont("arial", 19)
    for frame in range(121):
        if frame:
            engine.advance(0, 1 / 60, active=False)
        if frame in (0, 45, 60, 75, 120):
            _, panel, actual = render(
                renderer,
                config,
                Visual9000(Info9000("empty"), np.zeros((32, 64)), engine.render()),
            )
            column = len(result)
            sheet.blit(
                font.render(f"Silent +{frame / 60:g}s | y={circle.y:.1f}", True, (220, 255, 250)),
                (column * 320 + 3, 2),
            )
            sheet.blit(pygame.transform.smoothscale(panel, (320, 158)), (column * 320, 27))
            result.append(
                {
                    "second": frame / 60,
                    "centre_y": round(circle.y, 3),
                    "objects": len(engine.items),
                    "visible_sites": int(actual[1].sum()),
                }
            )
    assert result[2]["centre_y"] < 0 and result[2]["visible_sites"] > 0
    assert result[-1]["objects"] == 0 and result[-1]["visible_sites"] == 0
    pygame.image.save(sheet, str(OUT / "top_edge_timeline.png"))
    return result


def main():
    """Keep temporal behaviour, source-image geometry and asset checks separate."""
    OUT.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    before = json.loads((BACKUP / "manifest.json").read_text(encoding="utf-8"))
    assets = {
        name: hashlib.sha256((ASSETS / name).read_bytes()).hexdigest() == digest
        for name, digest in before["artwork_hashes"].items()
    }
    geometry.OUT = OUT
    circles = geometry.circle_review(renderer, config)
    report = {
        "timeline": silence_timeline(config, renderer),
        "top_edge": top_edge(config, renderer),
        "unchanged_artwork": assets,
        "source_circle_overlays": circles,
        "scope": "Circle geometry uses measured poses plus separately observed seed objects. Silence tail is user-requested; factory sound law and random phase are not claimed.",
    }
    passed = (
        report["timeline"]["all_checks_pass"]
        and all(assets.values())
        and all(item["f1"] >= 0.9 for item in circles)
    )
    report["passed"] = passed
    (OUT / "verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "passed": passed,
                "circle_cases": len(circles),
                "min_circle_f1": min(item["f1"] for item in circles),
                "unchanged_artwork": all(assets.values()),
                "silent_0_75s_white_sites": report["timeline"]["frames"][1]["white_sites"],
                "final_objects": report["timeline"]["frames"][-1]["objects"],
            }
        ),
        flush=True,
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
