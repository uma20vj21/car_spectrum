"""Audit the sparse realtime implementation on whole regions, retaining gaps."""

import base64
import json
import os
import subprocess
import time
from dataclasses import asdict

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
import verify_dragon_x
from build_dragon_columns import ASSET, OUT, SOURCE
from prepare_dragon_x_reference import corrected
from review_dpx9000_effects import f1
from review_dpx9000_revision import rendered_sites
from verify_dragon_x import panels, to_rgb

from car_dsp_lab.controllers.embedded_engine import EmbeddedEngine
from car_dsp_lab.models.display_settings import DisplaySettings
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_dragon import DragonFlow


def source_frame(index):
    """Decode a reserved original exposure; do not generate intermediate shapes."""
    result = subprocess.check_output([
        "ffmpeg", "-v", "error", "-ss", str(index / 30), "-i", str(SOURCE),
        "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ])
    return np.frombuffer(result, np.uint8).reshape(884, 1570, 3)


def camera_input(dragon, red, white):
    """Annotate current heights at each position, without joining adjacent columns.

    Where only red is readable, infer its lower edge. Extra white produced by
    that inference remains in the full comparison and is never masked away.
    """
    edge = np.full(64, 33., float)
    for x in range(64):
        rows = np.flatnonzero(white[:, x])
        if len(rows):
            edge[x] = max(5, rows.min() - (1 if len(rows) == 1 else 0))
    for left in dragon.stroke_positions():
        x0, x1 = max(0, left), min(64, left + dragon.stroke_width)
        if x1 <= x0:
            continue
        centre = min(63, max(0, left + dragon.stroke_width // 2))
        if white[:, centre].any():
            continue
        rows = np.nonzero(red[:, x0:x1])[0]
        if len(rows):
            edge[centre] = min(33, max(5, rows.max() + 1))
    return np.clip((33 - edge) / 28, 0, 1) ** (1 / .85)


def compare(renderer, config, output=OUT):
    """Keep every animated column in the score; exclude only the fixed floor row."""
    observed = np.load(OUT / "observed.npz")
    art = json.loads(ASSET.read_text(encoding="utf-8"))
    records = []
    for index in range(1, len(observed["red"]), 2):
        expected = (observed["red"][index].copy(), observed["white"][index].copy())
        # Row 31 contains the fixed floor/legend in this optical registration.
        for layer in expected:
            layer[31] = False
        span = art["span"]
        period = art["period_columns"]
        nominal = (art["source"]["template_origin"] + span - 1 +
                   np.floor(index / 30 * art["speed_columns_s"] + 1e-8)) % period
        candidates = []
        for offset in range(-3, 4):
            dragon = DragonFlow()
            phase = (nominal + offset) % period
            dragon.heads = [phase] + ([phase + period] if phase + period < 64 + span - 1 else [])
            score = f1(dragon.red_columns(), expected[0].any(axis=0))["f1"]
            candidates.append((score, -abs(offset), dragon))
        _, _, dragon = max(candidates, key=lambda item: item[:2])
        dragon.level = camera_input(dragon, *expected)
        dragon.white_visible = True
        visual = Visual9000(Info9000("text", "Dragon"), dragon.render(1), dragon.render(2))
        canvas = renderer.canvas([0] * 11, visual=visual)
        actual = list(rendered_sites(canvas, config.center_roi))
        for layer in actual:
            layer[31] = False
        scores = {name: f1(a, b) for name, a, b in zip(("red", "white"), actual, expected)}
        scores["combined"] = f1(np.stack(actual), np.stack(expected))
        if index in (25, 37, 109, 121, 193, 217):
            app = to_rgb(pygame.transform.smoothscale(canvas.subsurface(config.center_roi), (1280, 640)))
            camera = corrected(source_frame(index), observed["quad"][index])
            overlay = ((app.astype(float) + camera) / 2).astype(np.uint8)
            panels(output / f"overlay_{index:03d}.png", [camera, app, overlay],
                   [f"原動画 {index / 30:.3f}s・形状補完なし", "23列・白3行の実際の描画", "50% OverRay"])
        records.append({"native_frame": index, "time_s": index / 30,
                        "construction_frame": False, "scores": scores,
                        "source_state": "dragon" if index < 263 else "mode_transition",
                        "phase_tolerance_columns": 3,
                        "input": "Camera-annotated values, including red-only lower-edge inference"})
    return records


def immediate_changes(renderer, config):
    """Record a high-to-low-to-zero change on successive 60Hz input frames."""
    flow = DragonFlow()
    images = []
    records = []
    for index, level in enumerate((.8, .15, 0)):
        values = np.zeros(64)
        values[31:34] = level
        flow.advance(np.full(11, level), np.zeros(4), 1 / 60, surface=values)
        visual = Visual9000(Info9000("text", "Dragon"), flow.render(1), flow.render(2))
        canvas = renderer.canvas([0] * 11, visual=visual)
        image = to_rgb(pygame.transform.smoothscale(canvas.subsurface(config.center_roi), (1280, 640)))
        images.append(image)
        records.append({"frame": index, "value": level, "upper_row": int(flow.upper_edge()[32]),
                        "white_cores": int(visual.white.sum())})
    panels(OUT / "realtime_step.png", images,
           ["入力0.8", "次のフレーム・入力0.15", "さらに次・無音"])
    return records


def embedded_check(output=OUT):
    """Check the real PCM-to-display path without opening an audio endpoint."""
    settings = DisplaySettings(model="dpx9000", analyzer_9000=5, red_9000=5,
                               white_9000=5, custom_9000=False)
    packet = {"model": "dpx9000", "epoch": 1, "play_opening": False, "source": "AUX",
              "display": asdict(settings), "pcm": "", "pcm_rate": 48000,
              "parent": {"dsp_enabled": False, "sound_field": "k_bypass",
                         "eq": {"name": "Flat", "gains": [0.] * 9, "enabled": False}}}
    engine = EmbeddedEngine(packet)
    now = [time.monotonic()]
    engine.controller.clock = lambda: now[0]
    engine.controller.last_time = now[0]
    engine.controller.character_clock.clock = lambda: now[0]
    engine.controller.character_clock.origin = now[0]
    samples = np.sin(2 * np.pi * 1000 * np.arange(4096) / 48000)
    records = []
    try:
        for frame in range(3):
            amplitude = (.06, .002, 0)[frame]
            pcm = np.column_stack([amplitude * samples] * 2).astype("<f4")
            packet["pcm"] = base64.b64encode(pcm.tobytes()).decode()
            now[0] += 1 / 60
            engine.apply(packet)
            image = engine.render((1080, 540))
            pygame.image.save(image, output / f"embedded_realtime_step_{frame}.png")
            rows, columns = np.nonzero(engine.controller.visual.white)
            records.append({"frame": frame, "amplitude": amplitude,
                            "white_top_row": int(rows.min()) if len(rows) else None,
                            "white_cores": len(rows),
                            "peak_column": float(columns[rows <= rows.min() + 1].mean())
                            if len(rows) else None,
                            "other_mode_smoothed_max": float(engine.controller.analyzer.surface.max())})
        if not (records[0]["white_top_row"] < records[1]["white_top_row"] and
                records[2]["white_cores"] == 0 and records[2]["other_mode_smoothed_max"] > 0):
            raise AssertionError("The integrated Dragon retained a previous high value")
    finally:
        engine.controller.close()
    result = {"passed": True, "audio_output": False, "tone_hz": 1000, "records": records}
    (output / "embedded_realtime_step.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def aggregate_scores(comparisons):
    """Count every compared site in the specified source interval."""
    aggregate = {}
    for colour in ("red", "white", "combined"):
        counts = {key: sum(item["scores"][colour][key] for item in comparisons)
                  for key in ("tp", "fp", "fn")}
        aggregate[colour] = {**counts, "f1": 2 * counts["tp"] /
                             max(1, 2 * counts["tp"] + counts["fp"] + counts["fn"])}
    return aggregate


def main():
    """Keep numerical limitations visible instead of selecting only readable columns."""
    pygame.font.init()
    config, photo = load_reference()
    renderer = verify_dragon_x.ReferenceRenderer(config, photo)
    comparisons = compare(renderer, config)
    dragon_frames = [item for item in comparisons if item["source_state"] == "dragon"]
    aggregate = aggregate_scores(dragon_frames)
    report = {"whole_region_comparisons": comparisons, "aggregate_scores": aggregate,
              "all_frames_including_transition": aggregate_scores(comparisons),
              "source_scope": {"dragon_heldout_frames": len(dragon_frames),
                               "all_heldout_frames": len(comparisons),
                               "first_transition_frame": 263,
                               "boundary_evidence": "transition_boundary.png",
                               "reason": "At frame 263 diagonal mode-change wipe enters from the left"},
              "realtime_step": immediate_changes(renderer, config),
              "embedded_pcm_path": embedded_check(),
              "scope": "All 64 animated columns; fixed floor row excluded; no readable-column filter",
              "factory_audio_law": "Not identified; static camera input checks geometry only"}
    (OUT / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    verify_dragon_x.OUT = OUT
    verify_dragon_x.preview(renderer, config)
    print(json.dumps({"source_scope": report["source_scope"], "aggregate_scores": aggregate,
                      "realtime_step": report["realtime_step"],
                      "embedded_pcm_path": report["embedded_pcm_path"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
