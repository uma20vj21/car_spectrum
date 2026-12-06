"""Reproducible photo overlays, still-mode review, frame timing and optional live PCM QA."""

import argparse
import json
import os
import subprocess
import sys
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import distance_transform_edt, gaussian_filter
from scipy.signal import find_peaks

from car_dsp_lab.audio.reference_audio import ReferenceOutput, tone
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import MODE_NAMES, MODES, Profile910
from car_dsp_lab.views.dpx910_skin import Skin910
from car_dsp_lab.views.dpx910_view import View910

REPORT = PROJECT_ROOT / "reports/reference_910"


def pixels(surface):
    return pygame.surfarray.array3d(surface).transpose(1, 0, 2).astype(float)


def save_rgb(name, data):
    surface = pygame.surfarray.make_surface(
        np.clip(data, 0, 255).astype(np.uint8).transpose(1, 0, 2)
    )
    pygame.image.save(surface, str(REPORT / name))


def photo_review(c, skin):
    reference = pixels(skin.reference)
    rendered = skin.render(c.tick())
    model = pixels(rendered)
    pygame.image.save(rendered, str(REPORT / "final_tuner.png"))
    save_rgb("overlay_tuner.png", 0.5 * reference + 0.5 * model)
    chroma = np.maximum(
        reference[..., 1] - reference[..., 0],
        np.minimum(reference[..., 0], reference[..., 1]) - reference[..., 2],
    )
    contrast = reference.mean(2) - gaussian_filter(reference.mean(2), 6)
    source_lit = (reference[..., 1] > 195) & ((chroma > 45) | (contrast > 20))
    app_lit = model.max(2) > 90
    regions = {
        "left": (slice(210, 604), slice(12, 255)),
        "right": (slice(204, 604), slice(1340, 1590)),
    }
    measures = {}
    disagreement = np.zeros_like(reference)
    for name, roi in regions.items():
        source, app = source_lit[roi], app_lit[roi]
        distances = distance_transform_edt(~app)
        values = distances[source]
        measures[name] = {
            "reference_emitter_pixels": int(source.sum()),
            "coverage_within_2px": float((values <= 2).mean()),
            "p95_distance_px": float(np.percentile(values, 95)),
            "max_distance_px": float(values.max()),
        }
        disagreement[roi] = source[..., None] * (255, 0, 100) + app[..., None] * (0, 180, 130)
    save_rgb("overlay_side_contours.png", disagreement)
    # All-on is an application inspection pattern, never evidence of an actual all-on test.
    frame = c.tick()
    frame.main_cells = np.ones((26, 18))
    all_on = skin.render(frame)
    pygame.image.save(all_on, str(REPORT / "calibration_all_on_APP_ONLY.png"))
    save_rgb("overlay_all_cells.png", 0.5 * reference + 0.5 * pixels(all_on))
    return measures


def mode_review(c, skin):
    c.handle("provider_manual")
    contact = pygame.Surface((1600, 5 * 390))
    contact.fill((0, 0, 0))
    official = pygame.Surface((1600, 10 * 390))
    official.fill((0, 0, 0))
    font = pygame.font.SysFont("meiryo", 18)
    result = {}
    for index, mode in enumerate(MODES):
        c.state.analyzer_mode = index
        frame = c.tick()
        canvas = skin.render(frame)
        pygame.image.save(canvas, str(REPORT / f"mode_{mode}.png"))
        image = pygame.transform.smoothscale(canvas, (800, 372))
        x, y = index % 2 * 800, index // 2 * 390
        contact.blit(image, (x, y + 18))
        contact.blit(font.render(MODE_NAMES[index], True, (220, 240, 240)), (x + 10, y))
        source_path = REPORT / f"research/manual/mode_{mode}.png"
        if source_path.is_file():
            source = pygame.transform.smoothscale(pygame.image.load(str(source_path)), (800, 372))
            official.blit(source, (0, index * 390 + 18))
            official.blit(image, (800, index * 390 + 18))
            official.blit(
                font.render(
                    f"{MODE_NAMES[index]} / manual (left), app (right)", True, (220, 240, 240)
                ),
                (10, index * 390),
            )
        result[mode] = {
            "lit_cells": int(frame.main_cells.sum()),
            "mismatches_vs_official_json": int(
                np.count_nonzero(frame.main_cells != c.profile.examples[mode])
            ),
        }
    pygame.image.save(contact, str(REPORT / "modes_contact.png"))
    pygame.image.save(official, str(REPORT / "official_vs_app.png"))
    return result


def night_review(c, skin):
    """A separate night photo checks lit thickness, with local pitch normalization.

    P5 has a different lens/perspective. This crop comparison is an optical
    approximation review, not a claim of whole-panel photometric registration.
    """
    source = pygame.transform.smoothscale(
        pygame.image.load(str(REPORT / "research/rectified/kikai_full_display_front.png")),
        (1200, 558),
    )
    reference = source.subsurface((577, 174, 86, 293)).copy()
    before = pygame.image.load(str(REPORT / "iteration_05_all_on.png"))
    before = pygame.transform.smoothscale(before.subsurface((744, 200, 118, 414)), (86, 293))
    frame = c.tick()
    frame.main_cells = np.ones((26, 18))
    current = skin.render(frame)
    after = pygame.transform.smoothscale(current.subsurface((744, 200, 118, 414)), (86, 293))
    crops = [reference, before, after]
    heights = []
    for crop in crops:
        green = pixels(crop)[:, 11:31, 1].mean(1)
        centers = find_peaks(green, distance=8, prominence=15)[0]
        values = []
        for center in centers:
            low, high = max(0, center - 5), min(len(green), center + 6)
            window = green[low:high]
            threshold = window.min() + (window.max() - window.min()) * 0.5
            values.append(int((window > threshold).sum()))
        heights.append(
            {"detected_lit_rows": len(centers), "median_half_height_px": float(np.median(values))}
        )
    canvas = pygame.Surface((3 * 300, 930))
    canvas.fill((0, 0, 0))
    font = pygame.font.SysFont("meiryo", 16)
    for i, (crop, title) in enumerate(
        zip(
            crops, ("P5 actual night photo", "Before: thin unlit mask", "After: emission expansion")
        )
    ):
        canvas.blit(font.render(title, True, (220, 240, 240)), (i * 300 + 8, 4))
        canvas.blit(pygame.transform.smoothscale(crop, (258, 879)), (i * 300 + 20, 35))
    pygame.image.save(canvas, str(REPORT / "night_emission_comparison.png"))
    return dict(zip(("P5_reference", "before", "after"), heights))


def performance(c, view):
    c.handle("provider_procedural")
    c.select_input("tone_1000")
    screen = pygame.Surface((1280, 850))
    values = []
    # Move the logical clock so this measures changing frames, not the static-frame cache.
    now = [c.clock()]
    c.clock = lambda: now[0]
    for i in range(150):
        now[0] += 1 / 60
        if i % 15 == 0:
            c.state.analyzer_mode = i // 15
        started = time.perf_counter()
        c.tick()
        view.draw(screen, c)
        if i >= 10:
            values.append((time.perf_counter() - started) * 1000)
    pygame.image.save(screen, str(REPORT / "final_controls.png"))
    c.clock = time.monotonic
    return {
        "frames": len(values),
        "median_ms": float(np.median(values)),
        "p95_ms": float(np.percentile(values, 95)),
        "max_ms": float(max(values)),
        "includes": "PCM FFT + state + 1600x744 composition + 1280x850 full control view; excludes OS present",
    }


def lifecycle():
    environment = {**os.environ, "SDL_VIDEODRIVER": "dummy", "PYTHONDONTWRITEBYTECODE": "1"}
    log = PROJECT_ROOT / "logs/dpx910_lifecycle.log"
    with log.open("wb") as output:
        child = subprocess.Popen(
            [sys.executable, "-m", "car_dsp_lab", "--reference-910", "--no-audio", "--parent-pipe"],
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=output,
            cwd=PROJECT_ROOT,
            env=environment,
        )
        time.sleep(2)
        before = child.poll()
        child.stdin.close()
        result = child.wait(timeout=10)
    return {"running_before_eof": before is None, "exit_code_after_eof": result}


def live_audio(profile):
    # Generated quiet fixtures only; loopback PCM stays in the bounded in-memory history.
    output = ReferenceOutput(volume=0.06)
    c = Controller910(profile, output=output)
    c.select_input("system")
    result = []
    try:
        time.sleep(0.6)
        for name in ("tone_100", "tone_1000", "tone_8000"):
            output.play(tone(name))
            best = np.zeros(9)
            lit = 0
            for _ in range(55):
                time.sleep(0.02)
                frame = c.tick()
                best = np.maximum(best, c.spectrum.values)
                lit = max(lit, int(frame.main_cells.sum()))
            result.append(
                {
                    "generated_fixture": name,
                    "peak_group": int(best.argmax()),
                    "maximum_normalized_level": float(best.max()),
                    "maximum_lit_cells": lit,
                }
            )
            output.stop()
            time.sleep(0.3)
        status = c.live_input.status
    finally:
        c.close()
    return {
        "status": status,
        "fixtures": result,
        "all_responded": all(x["maximum_lit_cells"] > 0 for x in result),
        "distinct_peak_groups": len({x["peak_group"] for x in result}),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-audio", action="store_true")
    args = parser.parse_args()
    REPORT.mkdir(parents=True, exist_ok=True)
    pygame.font.init()
    profile = Profile910()
    c = Controller910(profile, no_audio=True)
    try:
        skin = Skin910(profile)
        result = {
            "photo_side_geometry": photo_review(c, skin),
            "night_cell_emission": night_review(c, skin),
            "manual_examples": mode_review(c, skin),
            "performance": performance(c, View910(skin)),
            "lifecycle": lifecycle(),
        }
    finally:
        c.close()
    if args.live_audio:
        result["live_audio"] = live_audio(profile)
        (REPORT / "live_audio.json").write_text(
            json.dumps(result["live_audio"], ensure_ascii=False, indent=2), encoding="utf-8"
        )
    elif (REPORT / "live_audio.json").is_file():
        result["previous_live_audio_result"] = "live_audio.json (separate earlier live run)"
    (REPORT / "verification.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["lifecycle"]["running_before_eof"] or result["lifecycle"]["exit_code_after_eof"]:
        return 1
    if any(v["mismatches_vs_official_json"] for v in result["manual_examples"].values()):
        return 1
    if args.live_audio and not result["live_audio"]["all_responded"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
