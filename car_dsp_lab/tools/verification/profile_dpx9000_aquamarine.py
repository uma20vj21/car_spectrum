"""Measure inaudible FFT/controller/Pygame work for live Aquamarine bubbles.

This is unpaced processing cost, not a claim about native presentation FPS.
No sound endpoint, user preferences or PCM recording is opened.
"""

import json
import os
import time
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame

from car_dsp_lab.audio.reference_audio import ReferenceClip
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer, ReferenceView


def main():
    """Use the same varying synthetic PCM and fixed 60Hz logical clock for all sizes."""
    pygame.display.init()
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    out = PROJECT_ROOT / "reports/reference_9000/bold_aquamarine_20261115"
    seconds = np.arange(48000 * 4) / 48000
    pcm = (0.2 + 0.25 * (np.sin(seconds * 2 * np.pi * 2) > 0)) * np.sin(seconds * 2 * np.pi * 1000)
    records = []
    for size in ((640, 480), (1280, 904), (1920, 1080)):
        now = [0.0]
        controller = ReferenceController(
            config,
            no_audio=True,
            clock=lambda now=now: now[0],
            character_scene=scene,
            output=Mock(no_audio=True),
        )
        controller.display.action("skip")
        controller.display.state.custom = False
        controller.display.state.analyzer = 4
        controller.clip = ReferenceClip(
            pcm.astype(np.float32)[:, None], "inaudible synthetic PCM", True
        )
        controller.mode = "wav"
        view = ReferenceView(ReferenceRenderer(config, photo, character_scene=scene))
        screen = pygame.Surface(size)
        costs = []
        try:
            for frame in range(300):
                now[0] = frame / 60
                started = time.perf_counter()
                controller.tick()
                view.draw(screen, controller)
                if frame >= 60:
                    costs.append((time.perf_counter() - started) * 1000)
            records.append(
                {
                    "viewport": size,
                    "rendered_frames": 240,
                    "work_mean_ms": float(np.mean(costs)),
                    "work_p95_ms": float(np.percentile(costs, 95)),
                    "objects": len(controller.display.patterns.bubbles.items),
                    "white_dots": int(controller.visual.white.sum()),
                    "kind": "Unpaced FFT/controller/Pygame work cost; not native presentation FPS",
                    "under_16_67ms": bool(np.percentile(costs, 95) < 1000 / 60),
                }
            )
            if size == (1280, 904):
                pygame.image.save(screen, str(out / "pcm_aquamarine_screen.png"))
        finally:
            controller.close()
    (out / "pcm_render_profile.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(json.dumps(records), flush=True)
    return 0 if all(item["under_16_67ms"] for item in records) else 1


if __name__ == "__main__":
    raise SystemExit(main())
