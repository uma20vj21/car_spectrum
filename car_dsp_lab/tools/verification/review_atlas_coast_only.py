"""Compare the reported Atlas defect with revised coast-only drawing."""

import json
import os
import shutil
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from review_atlas_center import (
    OUT as ORIGINAL_REPORT,
)
from review_atlas_center import (
    RECORDING,
    SAVED_LAYOUT,
    frames,
    masks,
    preview,
    previous_atlas,
    register,
    rhythm_pcm,
    write_probe,
)
from review_dpx9000_effects import f1, rectify
from review_dpx9000_revision import rendered_sites
from verify_dragon_x import panels, to_rgb

from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_atlas import AtlasMotion
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = ORIGINAL_REPORT.with_name("atlas_coast_only_20261122")
ATTACHMENTS = (
    ("2ebc548c-4c31-4134-bf69-8767768b3f64", [(14, 15), (499, 15), (499, 252), (14, 252)],
     ((0, 0), (0, 0), (0, 0), (0, 1), (0, 0))),
    ("2ba70eba-6fa5-493a-a2c6-bae0d79f352b", [(8, 5), (489, 5), (489, 243), (8, 243)],
     ((0, 0), (1, 2), (0, 0), (0, 1), (2, 1))),
)


def draw(atlas, white, renderer, config):
    """Read dots from real output pixels after compositing."""
    visual = Visual9000(Info9000("text", "Atlas"), atlas.red, white)
    surface = renderer.canvas(np.zeros(11), visual=visual)
    drawn = rendered_sites(surface, config.center_roi)
    np.testing.assert_array_equal(drawn[0], atlas.red > 0)
    np.testing.assert_array_equal(drawn[1], white > 0)
    panel = pygame.transform.smoothscale(surface.subsurface(config.center_roi), (1280, 640))
    return to_rgb(panel), drawn[1]


def attachments(previous, atlas, renderer, config):
    """Match the exact old output and compare the same movement choices today."""
    results = []
    for index, (name, seed, old_pose) in enumerate(ATTACHMENTS, 1):
        source = Path(os.environ["TEMP"]) / f"codex-clipboard-{name}.png"
        path = OUT / f"original_{index:02d}.png"
        if not path.is_file():
            shutil.copy2(source, path)
        rgb = to_rgb(pygame.image.load(path))
        quad, _ = register(rgb, seed, atlas.red > 0)
        red, observed = masks(rgb, quad)
        steps = tuple(step for step, _ in old_pose)
        previous.poses_now = old_pose
        np.testing.assert_array_equal(red, previous.red > 0)
        np.testing.assert_array_equal(observed, previous.render() > 0)
        previous.poses_now = tuple((step, 0) for step in steps)
        extra = np.argwhere(observed & ~(previous.render() > 0))
        atlas.steps_now = steps
        app, expected = draw(atlas, atlas.render(), renderer, config)
        camera = rectify(rgb, quad, (1280, 640))
        blend = ((camera.astype(float) + app) / 2).astype(np.uint8)
        panels(OUT / f"attachment_{index:02d}_overlay.png", [camera, app, blend],
               [f"添付{index}の旧表示", "同じ移動段階の修正後", "50% Overlay"], width=480)
        results.append({"attachment": index, "shown_steps": list(steps), "white_before": int(observed.sum()),
                        "white_after": int(expected.sum()), "extra_sites_before_yx": extra.tolist(),
                        "floor_endpoint_before": bool(observed[31, 43]), "floor_endpoint_after": bool(expected[31, 43]),
                        "stray_floor_dot_before": bool(observed[29, 45]), "stray_floor_dot_after": bool(expected[29, 45])})
    if not (results[1]["stray_floor_dot_before"] and not results[1]["stray_floor_dot_after"]):
        raise AssertionError("The reported detached floor dot was not corrected")
    return results


def hardware(previous, atlas, renderer, config):
    """Use the same annotated poses to compare geometry against the hardware."""
    stills = np.load(ORIGINAL_REPORT / "attachment_masks.npz")
    recording = np.load(ORIGINAL_REPORT / "recording_masks.npz")
    crop = tuple(recording["crop"].tolist())
    raw, = frames(RECORDING, 135, 1, crop)
    index = 135 - int(recording["start"])
    cases = []
    for i, choice in ((6, (2, 0, 0, 0, 0)), (7, (0, 0, 0, 0, 2))):
        rgb = to_rgb(pygame.image.load(ORIGINAL_REPORT / "attachments" / f"original_{i:02d}.png"))
        cases.append((str(i), f"前回の実機画像{i}", rgb, stills["quad"][i - 1], stills["white"][i - 1], choice))
    cases.append(("4p50", "実機録画 4.50秒", raw, recording["quad"][index] - crop[:2],
                  recording["white"][index], (2, 2, 0, 0, 0)))
    results = []
    for key, label, rgb, quad, observed, steps in cases:
        previous.poses_now = tuple((step, 0) for step in steps)
        atlas.steps_now = steps
        camera = rectify(rgb, quad, (1280, 640))
        app, drawn = draw(atlas, atlas.render(), renderer, config)
        panels(OUT / f"hardware_{key}_overlay.png", [camera, app, ((camera.astype(float) + app) / 2).astype(np.uint8)],
               [label, "修正後の輪郭", "50% Overlay"], width=480)
        results.append({"source": label, "old_outline": f1(previous.render() > 0, observed),
                        "new_outline": f1(drawn, observed)})
    return results


def main():
    """Keep the original pictures, reconstructed poses and comparison video together."""
    OUT.mkdir(exist_ok=True)
    pygame.font.init()
    config, photo = load_reference()
    renderer = ReferenceRenderer(config, photo)
    atlas = AtlasMotion()
    previous = previous_atlas(SAVED_LAYOUT)
    np.testing.assert_array_equal(atlas.base, previous.base)
    np.testing.assert_array_equal(atlas.entry_frames, previous.entry_frames)
    comparisons = attachments(previous, atlas, renderer, config)
    reference = hardware(previous, atlas, renderer, config)
    pcm = rhythm_pcm()
    probe = write_probe(pcm, OUT)
    evidence = preview(pcm, probe, output=OUT, prior_motion=previous_atlas(SAVED_LAYOUT))
    assert max(evidence["white_dots_after"]) == int(atlas.base.sum())
    report = {"attachments": comparisons, "hardware_geometry": reference, "embedded_pcm": evidence,
              "rest_white_dots": int(atlas.base.sum()), "fixed_white_dots": int(atlas.fixed.sum())}
    (OUT / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"attachments": comparisons, "hardware_geometry": reference,
                      "audio_dots_before": [min(evidence["white_dots_before"]), max(evidence["white_dots_before"])],
                      "audio_dots_after": [min(evidence["white_dots_after"]), max(evidence["white_dots_after"])]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
