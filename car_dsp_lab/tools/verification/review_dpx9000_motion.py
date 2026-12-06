"""Review current held-step camel motion without overwriting historical reports."""

import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame
import verify_character_display as review
from review_dpx9000_effects import OUT

from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer


def main():
    """Retain the same one-second phase offset; never fit each frame separately."""
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    review.FOLDER = OUT
    result = {
        "photo_cells": review.photo_checks(scene, renderer),
        "video": review.video_checks(scene, renderer),
        "scope": "Held-step motion; B/D poses and obscured photo points remain provisional",
    }
    (OUT / "character_results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {**result, "video": {k: v for k, v in result["video"].items() if k != "tracking"}},
            ensure_ascii=False,
        )
    )
    pygame.quit()


if __name__ == "__main__":
    main()
