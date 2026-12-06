"""Verify current audio causality separately from source-controlled dot geometry.

The geometry fixtures use fixed observed poses, not recovered factory PCM.
All tones stay in memory; the tool opens no audio device or visible window.
"""

import base64
import json
import os
import statistics
import time
from dataclasses import asdict

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from review_dpx9000_effects import f1, rectify, source_frame
from review_dpx9000_revision import QUAD, reference_sites, rendered_sites

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.embedded_engine import EmbeddedEngine
from car_dsp_lab.models.aux_media import AuxMedia
from car_dsp_lab.models.display_settings import DisplaySettings
from car_dsp_lab.models.dpx9000 import Info9000, State9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_modes import Patterns9000
from car_dsp_lab.processing.dpx9000_contours import AudioContours9000
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/artist_audio_response_20261116"


def tone(config, hz, amplitude):
    """Compute a real stereo FFT, with no phase-cancellation or audio output."""
    analysis = ReferenceSpectrum(config)
    mono = amplitude * np.sin(
        2 * np.pi * hz * np.arange(config.fft_size) / config.sample_rate
    )
    target = analysis.targets(np.column_stack((mono, -mono)))
    return target, analysis.surface_target * config.steps, analysis.atlas_target


def advance(patterns, sound, dt=1 / 60):
    """Drive the same public update used by the embedded main application."""
    target, surface, bands = sound
    heights = np.rint(target * patterns.config.steps).astype(int)
    patterns.advance(heights, target, dt, surface=surface, atlas_targets=bands)
    return heights


def image(renderer, red, white, title="テスト Song / 歌手 Artist"):
    """Use the actual font, background and centre renderer for every probe."""
    frame = Visual9000(Info9000("aux", title, value="1:05"), red, white,
                       source="AUX", dsp_enabled=False)
    return renderer.canvas([0] * 11, visual=frame)


def dot_picture(mask, colour):
    """Make a sharp ten-pixel grid for a numerical-core overlay, without glow."""
    result = pygame.Surface((640, 320))
    for row, col in np.argwhere(mask):
        pygame.draw.circle(result, colour, (int(col) * 10 + 5, int(row) * 10 + 5), 3)
    return result


def geometry(patterns, renderer):
    """Compare rendered fixed poses to independent, native-resolution core reads."""
    results = []
    # Historical 2026-11-16 source-art fixtures, no longer the live motion path.
    contours = AudioContours9000(patterns.config, patterns.sequences)
    for name, second, art, bit in (
        ("dragon_white", 268.0, contours.dragon, 2),
        ("circle_white", 282.0, contours.beams, 2),
        ("dragon_red", 224.2, contours.red, 1),
    ):
        source = source_frame("youtube", second)
        expected = reference_sites(source)[bit - 1]
        # Explicit zero-deformation/full-scale fixtures isolate native thickness
        # and emitters. They do not claim the movie's unknown audio was replayed.
        mask = art.scaled(art.known_columns) if bit == 1 else art.shifted(art.centres)
        red, white = (mask, patterns.empty) if bit == 1 else (patterns.empty, mask)
        actual_frame = image(renderer, red, white)
        actual = rendered_sites(actual_frame, renderer.roi)[bit - 1]
        score = f1(actual, expected)
        results.append({"name": name, "source_s": second, **score,
                        "criterion": 0.9, "passed": score["f1"] >= 0.9,
                        "scope": "Fixed source pose: zero white displacement / photo-observed active red bands at full scale; geometry only"})
        sheet = pygame.Surface((1920, 348))
        photo = pygame.surfarray.make_surface(
            np.uint8(rectify(source, QUAD, (640, 320))).transpose(1, 0, 2)
        )
        core = dot_picture(actual, (90, 250, 230) if bit == 2 else (255, 30, 30))
        over = dot_picture(expected, (255, 40, 50))
        over.blit(dot_picture(actual, (0, 220, 230)), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        font = pygame.font.SysFont("arial", 17)
        for i, (label, panel) in enumerate((
            ("Rectified / denoised source", photo), ("Actual rendered cores", core),
            ("Red: reference, cyan: application", over),
        )):
            sheet.blit(font.render(f"{name} {second}s | {label}", True, (235, 245, 245)),
                       (i * 640 + 4, 3))
            sheet.blit(panel, (i * 640, 28))
        pygame.image.save(sheet, str(OUT / f"{name}_overlay.png"))
    return results


def responses(config, renderer):
    """Repeat the recorded failing comparison and inspect settled/quiet behaviour."""
    results = []
    for mode, name in ((5, "Dragon"), (8, "Circle Beams")):
        patterns = [Patterns9000(config), Patterns9000(config)]
        sounds = [tone(config, 100, 0.06), tone(config, 8000, 0.25)]
        equal = nonempty = red_equal = 0
        for tick in range(240):
            masks = []
            for pattern, sound in zip(patterns, sounds):
                heights = advance(pattern, sound)
                masks.append(pattern.render(State9000(analyzer=mode, custom=False),
                                            (tick + 1) / 60, heights, 0, sound[0]))
            equal += int(np.array_equal(masks[0][1], masks[1][1]))
            red_equal += int(np.array_equal(masks[0][0], masks[1][0]))
            nonempty += int(bool(masks[0][1].any()))
        for label, (red, white) in zip(("bass", "treble"), masks):
            pygame.image.save(image(renderer, red, white), str(OUT / f"{name}_{label}.png"))
        poses = set()
        costs = []
        for tick in range(120):
            started = time.perf_counter()
            heights = advance(patterns[0], sounds[0])
            red, white = patterns[0].render(State9000(analyzer=mode, custom=False),
                                          4 + tick / 60, heights, 0, sounds[0][0])
            canvas = image(renderer, red, white)
            pygame.transform.smoothscale(canvas, (754, 377))
            costs.append((time.perf_counter() - started) * 1000)
            if tick >= 60:
                poses.add(white.tobytes() + (red.tobytes() if mode == 5 else b""))
        silence = (np.zeros(11), np.zeros(64), np.zeros(4))
        for _ in range(180):
            heights = advance(patterns[0], silence)
        quiet = patterns[0].render(State9000(analyzer=mode, custom=False), 9,
                                  heights, 0, silence[0])
        results.append({"mode": name, "frames": 240, "equal_white_frames": equal,
                        "equal_red_frames": red_equal, "nonempty_white_frames": nonempty,
                        "settled_white_or_dragon_poses": len(poses),
                        "quiet_lit_dots_after_3s": int(quiet[0].sum() + quiet[1].sum()),
                        "render_ms_median": statistics.median(costs),
                        "render_ms_p95": float(np.percentile(costs, 95)),
                        "performance_scope": "Update, original renderer and fit; no IPC or screen scanout"})
    return results


def artist_frames():
    """Render bounded bilingual artist labels through both real embedded engines."""
    for model, size in (("dpx9000", (754, 377)), ("dpx910", (754, 351))):
        media = AuxMedia.read({"title": "夜のドライブ Song", "artist": "歌手 Artist",
                               "position": 65, "timeline_available": True}, time.monotonic())
        packet = {"model": model, "epoch": 1, "display": asdict(DisplaySettings()),
                  "play_opening": False, "source": "AUX", "media": media.wire(),
                  "pcm_rate": 48000,
                  "pcm": base64.b64encode(np.zeros((4096, 2), "<f4").tobytes()).decode(),
                  "parent": {"dsp_enabled": False, "sound_field": "k_bypass",
                             "eq": {"name": "Flat", "gains": [0.] * 9, "enabled": False}}}
        engine = EmbeddedEngine(packet)
        engine.render(size)
        # A controlled scroll offset shows the artist while time stays fixed.
        controller = engine.controller.display if model == "dpx9000" else engine.controller
        controller.aux_started -= 7
        pygame.image.save(engine.render(size), str(OUT / f"aux_artist_{model}.png"))


def main():
    """Write separate shape, response and metadata evidence; fail on shape loss."""
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    config, photo = load_reference()
    patterns, renderer = Patterns9000(config), ReferenceRenderer(config, photo)
    report = {"date": "2026-11-16", "geometry": geometry(patterns, renderer),
              "responses": responses(config, renderer),
              "scope": "Approved audio approximation; no claim of recovered factory frequency law"}
    artist_frames()
    (OUT / "verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not all(item["passed"] for item in report["geometry"]):
        raise SystemExit("Source geometry criterion failed; inspect overlays before completion.")


if __name__ == "__main__":
    main()
