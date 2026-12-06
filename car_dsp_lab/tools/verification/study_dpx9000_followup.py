"""Prepare the second visual review without changing runtime code or assets.

Keep source bytes, weakly denoised/deskewed reading aids, and the current
renderer separate. Enlarging a photograph does not recover factory ROM dots.
"""

import hashlib
import json
import os
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from review_dpx9000_effects import rectify, save, source_frame

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import Info9000, State9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_modes import ASSETS
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/followup"
HD = [(677.1, 375.5), (1225.25, 375.5), (1225.25, 654.35), (677.1, 654.35)]
IG = [(604, 288), (847, 287), (849, 409.5), (603, 410.5)]
ATTACHMENTS = (
    ("foreign_pattern", "711f1899-e82c-4262-b65a-df64c280079b", None),
    ("opening_current", "44023d03-f65d-4e7b-b35f-d1ec57abebbc", None),
    ("opening_reference", "23f6ddde-e6c3-4097-b969-c5334216f6a9", None),
    (
        "driving_reference",
        "fd15371f-3d29-4986-be82-e7c318905b0c",
        [(32, 25), (155, 24), (158, 85), (30, 89)],
    ),
)


def attachments():
    """Retain the supplied originals and independent, non-generative reading aids."""
    folder = OUT / "user_originals"
    folder.mkdir(parents=True, exist_ok=True)
    result = []
    for name, identifier, quad in ATTACHMENTS:
        source = Path("C:/Users/34gtr/AppData/Local/Temp") / f"codex-clipboard-{identifier}.png"
        raw = source.read_bytes()
        (folder / f"{name}.png").write_bytes(raw)
        image = pygame.image.load(source)
        w, h = image.get_size()
        rgb = pygame.surfarray.array3d(image).transpose(1, 0, 2)
        corners = quad or [(0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1)]
        size = (1280, 640) if quad else (w * 3, h * 3)
        save(rectify(rgb, corners, size), OUT / f"{name}_restored_aid.png")
        result.append(
            {
                "name": name,
                "source_size": [w, h],
                "sha256": hashlib.sha256(raw).hexdigest(),
                "quad_xy": corners,
                "aid_size": size,
                "processing": "Weak spatial denoise sigma .35, homography, enlargement; no invented detail",
            }
        )
    return result


def baseline():
    """Capture the real current rendering path before any approved follow-up edit."""
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    display = Display9000(config)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    font = pygame.font.SysFont("meiryo", 17)
    sheet = pygame.Surface((3 * 640, 4 * 355))
    sheet.fill((0, 0, 0))
    for row, (source, second, age, label) in enumerate(
        (
            ("youtube", 12.8, 0.4, "Opening 12.8s"),
            ("youtube", 13.2, 0.8, "Opening 13.2s"),
            ("youtube", 13.5, 1.1, "Opening 13.5s"),
            ("instagram", 132.0, 0.6, "Driving 132.0s"),
        )
    ):
        if source == "youtube":
            visual = display.tick(age, [0] * 11, 0, np.ones(11))
        else:
            state = State9000(analyzer=12, custom=False)
            display.patterns.active = True
            display.patterns.red_phase = display.patterns.white_phase = age
            red, white = display.patterns.render(state, age, [15] * 11, 4, np.ones(11))
            visual = Visual9000(Info9000("text", "Driving"), red, white)
        drawn = renderer.canvas([0] * 11, visual=visual)
        app = pygame.surfarray.array3d(
            pygame.transform.smoothscale(drawn.subsurface(config.center_roi), (1280, 640))
        ).transpose(1, 0, 2)
        camera = rectify(
            source_frame(source, second), HD if source == "youtube" else IG, (1280, 640)
        )
        overlay = ((app.astype(float) + camera) / 2).astype(np.uint8)
        for col, (title, rgb) in enumerate(
            (("source", camera), ("current app", app), ("50% overlay", overlay))
        ):
            save(rgb, OUT / f"baseline_{row}_{title.replace(' ', '_').replace('%', 'pct')}.png")
            sheet.blit(
                font.render(f"{label} / {title}", True, (240, 245, 245)),
                (col * 640 + 4, row * 355 + 3),
            )
            sheet.blit(
                pygame.transform.smoothscale(
                    pygame.surfarray.make_surface(rgb.transpose(1, 0, 2)), (640, 320)
                ),
                (col * 640, row * 355 + 29),
            )
    pygame.image.save(sheet, str(OUT / "baseline_comparison.png"))
    return {
        "opening_upper_sha256": hashlib.sha256(
            display.patterns.sequences["opening_upper"].frames.tobytes()
        ).hexdigest(),
        "assets_sha256": {
            name: hashlib.sha256((ASSETS / name).read_bytes()).hexdigest()
            for name in ("effects.json", "review_art.json")
        },
        "sequences_needing_revision": ["opening (central only)", "driving", "colour_wipe"],
        "baseline_is_acceptance": False,
    }


def main():
    """Record evidence and current preferences; never restore an obsolete setting."""
    pygame.display.init()
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    report = {
        "attachments": attachments(),
        "baseline": baseline(),
        "runtime_modified": False,
        "source_frames": "Retained YouTube/Instagram originals",
    }
    preferences = PROJECT_ROOT / "backups/reference9000_display.json"
    if preferences.exists():
        report["preferences_at_followup"] = json.loads(preferences.read_text(encoding="utf-8"))
    (OUT / "study.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({"attachments": len(report["attachments"]), "runtime_modified": False}))
    pygame.quit()


if __name__ == "__main__":
    main()
