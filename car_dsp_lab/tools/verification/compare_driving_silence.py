"""Compare Driving's rendered car to screenshot 2 and its road across a pause."""

import argparse
import json
import os
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from review_dpx9000_effects import f1
from review_dpx9000_revision import rendered_sites

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum
from car_dsp_lab.views.reference_view import ReferenceRenderer

REFERENCE = PROJECT_ROOT / "docs/reference/dpx9000/driving_car_20261206.png"
# The registered screenshot has 15 pixels per cell, with the car in this rectangle.
PITCH = 15
CAR = pygame.Rect(25 * PITCH, 25 * PITCH, 13 * PITCH, 7 * PITCH)


def save_panels(path, entries, width):
    """Keep each picture's aspect ratio and print a caption above it."""
    first = entries[0][1]
    size = width, round(width * first.get_height() / first.get_width())
    sheet = pygame.Surface((width * len(entries), size[1] + 32))
    font = pygame.font.SysFont("meiryo", 19)
    for index, (caption, surface) in enumerate(entries):
        x = index * width
        sheet.blit(font.render(caption, True, "white"), (x + 5, 2))
        sheet.blit(pygame.transform.smoothscale(surface, size), (x, 32))
    pygame.image.save(sheet, str(path))


def compare(out):
    """Feed tone and zero PCM through the analyzer and capture the displayed pixels."""
    config, photo = load_reference()
    display = Display9000(config)
    display.action("skip")
    display.action("mode_previous")
    spectrum = ReferenceSpectrum(config)
    renderer = ReferenceRenderer(config, photo)
    samples = np.arange(config.fft_size) / config.sample_rate
    mono = (0.2 * np.sin(2 * np.pi * 440 * samples)).astype(np.float32)
    tone = np.column_stack((mono, mono))
    silence = np.zeros_like(tone)

    def capture(time, pcm):
        """Return the actual pixels and lit sites at the requested display time."""
        targets = spectrum.targets(pcm)
        heights = spectrum.follow(targets, time - display.elapsed)
        frame = display.tick(
            time, heights, 0, targets, atlas_motion_targets=spectrum.atlas_motion_target
        )
        canvas = renderer.canvas(heights, visual=frame)
        panel = pygame.transform.smoothscale(
            canvas.subsurface(config.center_roi), (64 * PITCH, 32 * PITCH)
        )
        red, white = rendered_sites(canvas, config.center_roi)
        return panel, red, white

    capture(1.0, silence)
    capture(1.1, tone)
    before, before_red, before_white = capture(1.1 + 31 / 60, tone)
    _, first_red, first_white = capture(1.1 + 32 / 60, silence)
    held, held_red, held_white = capture(4.0, silence)
    _, restart_red, restart_white = capture(4.1, tone)
    moving, moving_red, _ = capture(4.45, tone)
    display.action("source_ALL_OFF")
    _, dark_red, dark_white = capture(4.5, silence)

    reference = pygame.image.load(str(REFERENCE))
    if reference.get_size() != CAR.size:
        raise ValueError("The screenshot crop does not match the calibrated grid.")
    pixels = pygame.surfarray.array3d(reference).transpose(1, 0, 2)
    cores = pixels[PITCH // 2::PITCH, PITCH // 2::PITCH].astype(float)
    r, g, b = np.moveaxis(cores, -1, 0)
    expected = np.zeros((32, 64), bool)
    expected[25:32, 25:38] = (g > 125) & (b > 115) & (g > 0.7 * r)
    crop = held.subsurface(CAR)
    overlay = pygame.Surface(CAR.size)
    overlay.blit(reference, (0, 0))
    half = crop.copy()
    half.set_alpha(128)
    overlay.blit(half, (0, 0))
    save_panels(out / "car_overlay.png", [
        ("画像2の車", reference), ("無音時のアプリ", crop), ("50% 重ね合わせ", overlay),
    ], 390)
    save_panels(out / "road_hold.png", [
        ("音が切れる直前", before), ("無音中", held), ("再開して0.35秒後", moving),
    ], 480)

    # A single source picture gives the car shape. Each road is compared to its own last pose.
    car_score = f1(held_white & ~dark_white, expected)
    road_differences = [
        int(np.count_nonzero(road != before_red)) for road in (first_red, held_red, restart_red)
    ]
    outside = np.ones((32, 64), bool)
    outside[25:32, 25:38] = False
    checks = {
        "reference_has_33_car_dots": int(expected.sum()) == 33,
        "rendered_car_matches_at_least_90_percent": car_score["f1"] >= 0.90,
        "only_the_car_is_white_from_first_quiet_frame": (
            np.array_equal(first_white, held_white) and not np.any(held_white & ~dark_white & outside)
        ),
        "red_road_is_lit_and_holds_until_restart": (
            bool(np.any(held_red & ~dark_red)) and not any(road_differences)
        ),
        "road_moves_after_restart": not np.array_equal(moving_red, held_red),
        "rings_return_on_restart": (
            np.array_equal(before_white, restart_white)
            and bool(np.any(restart_white & outside & ~dark_white))
        ),
    }
    result = {
        "car": car_score,
        "changed_red_dots_at_stop_hold_restart": road_differences,
        "checks": checks,
    }
    (out / "comparison.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Car match: {car_score['f1']:.2%}. Changed red dots at stop / hold / restart: {road_differences}")
    for name, passed in checks.items():
        print(f"{'PASS' if passed else 'FAIL'}  {name}")
    return all(checks.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    output = parser.parse_args().out
    output.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    try:
        passed = compare(output)
    finally:
        pygame.quit()
    raise SystemExit(0 if passed else 1)
