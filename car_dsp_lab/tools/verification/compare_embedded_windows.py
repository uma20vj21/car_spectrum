"""Compare retained device artwork with actual Flutter window captures.

Only one integer translation is fitted. Dynamic header/analysis cells are
excluded from this static-art comparison, not counted as matching black space.
"""

import base64
import json
import os
from dataclasses import asdict

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from scipy.ndimage import binary_dilation

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.embedded_engine import EmbeddedEngine
from car_dsp_lab.models.display_settings import DisplaySettings

OUT = PROJECT_ROOT / "reports/embedded_spectrum_20261115"


def rgb(surface):
    """Read row-major RGB once for deterministic numerical comparison."""
    return pygame.surfarray.array3d(surface).transpose(1, 0, 2)


def picture(values):
    """Convert report pixels back to a surface without lossy encoding."""
    return pygame.surfarray.make_surface(np.asarray(values, np.uint8).transpose(1, 0, 2))


def reference(model, size):
    """Use the approved renderer with AUX source indicators and DSP OFF."""
    packet = {
        "model": model, "epoch": 1, "display": asdict(DisplaySettings()),
        "parent": {"dsp_enabled": False, "sound_field": "k_bypass",
                   "eq": {"name": "Flat", "gains": [0.] * 9, "enabled": False}},
        "source": "AUX", "play_opening": False, "media": {}, "pcm_rate": 48000,
        "pcm": base64.b64encode(np.zeros((4096, 2), "<f4").tobytes()).decode(),
    }
    engine = EmbeddedEngine(packet)
    image = rgb(engine.render(size))
    mask = np.zeros((size[1], size[0]), bool)
    if model == "dpx9000":
        source_width, source_height = engine.renderer.background.get_size()
        x, y, width, height = engine.renderer.config.center_roi
        # Leave the top character/text tube and all moving red/white cells out.
        rectangles = ((10, y, x - 20, source_height - y - 5),
                      (x + width + 8, y, source_width - x - width - 18, source_height - y - 5),
                      (x, y + height + 14, width, source_height - y - height - 24))
    else:
        data = engine.renderer.selected.data
        source_width, source_height = data["canvas"]
        cells = np.asarray(data["cells"])
        x, y = cells[:, 2].min(), cells[:, 3].min()
        right = (cells[:, 2] + cells[:, 4]).max()
        bottom = (cells[:, 3] + cells[:, 5]).max()
        rectangles = ((10, 190, x - 20, source_height - 200),
                      (right + 10, 190, source_width - right - 20, source_height - 200),
                      (x, bottom + 10, right - x, source_height - bottom - 20))
    regions = []
    for rect in rectangles:
        x, y, width, height = (float(value) for value in rect)
        left, top = round(x * size[0] / source_width), round(y * size[1] / source_height)
        right = round((x + width) * size[0] / source_width)
        bottom = round((y + height) * size[1] / source_height)
        mask[top:bottom, left:right] = True
        regions.append((left, top, right, bottom))
    return image, mask, regions


def compare(model, size):
    """Fit location only; inspect core agreement with a one-screen-pixel margin."""
    expected, mask, regions = reference(model, size)
    screen = rgb(pygame.image.load(str(OUT / f"native_{model[3:]}_aux.png")))
    height, width = expected.shape[:2]
    core = mask & (expected.max(axis=2) > 80)
    best = (float("inf"), 0, 0)
    for top in range(100, 157):
        for left in range(130, 155):
            actual = screen[top:top + height, left:left + width]
            score = np.mean(np.abs(actual[core].astype(float) - expected[core]))
            if score < best[0]:
                best = float(score), left, top
    _score, left, top = best
    actual = screen[top:top + height, left:left + width]
    measured = mask & (actual.max(axis=2) > 80)
    one_pixel = np.ones((3, 3), bool)
    recall = (core & binary_dilation(measured, structure=one_pixel)).sum() / core.sum()
    precision = (measured & binary_dilation(core, structure=one_pixel)).sum() / measured.sum()
    f1 = 2 * precision * recall / (precision + recall)
    result = {"model": model, "frame_size": size, "window_translation": [left, top],
              "native_comparison_regions": regions, "reference_active_pixels": int(core.sum()),
              "precision_with_1px_margin": float(precision), "recall_with_1px_margin": float(recall),
              "foreground_f1_with_1px_margin": float(f1), "criterion": 0.9,
              "passed": bool(f1 >= 0.9)}
    panels = []
    for values in (actual, expected):
        view = np.zeros_like(values)
        view[mask] = values[mask]
        panels.append(picture(view))
    overlay = np.zeros_like(expected)
    overlay[..., 0] = np.where(core, 220, 0)
    overlay[..., 1] = np.where(measured, 220, 0)
    overlay[..., 2] = np.where(measured, 220, 0)
    panels.append(picture(overlay))
    sheet = pygame.Surface((width * 3, height + 35))
    font = pygame.font.SysFont("arial", 16)
    for index, (panel, label) in enumerate(zip(panels, (
        "Actual window / static regions", "Retained Pygame artwork", "Overlay: red reference / cyan window"
    ))):
        sheet.blit(font.render(label, True, "white"), (index * width + 8, 5))
        sheet.blit(panel, (index * width, 35))
    pygame.image.save(sheet, str(OUT / f"{model}_native_overlay.png"))
    return result


def main():
    """Write reproducible comparison evidence; no application settings change."""
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    results = [compare("dpx9000", (754, 377)), compare("dpx910", (754, 351))]
    data = {"scope": "Native window versus retained approved renderer, static side/frequency artwork only. One translation, no per-region deformation. Dynamic music/title states excluded. This is not proof of factory font identity.",
            "comparisons": results}
    (OUT / "native_overlay.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results))
    if not all(result["passed"] for result in results):
        raise SystemExit("Native artwork comparison did not meet the criterion")


if __name__ == "__main__":
    main()
