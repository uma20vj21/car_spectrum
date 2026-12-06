"""Historical comparison for the withdrawn contour-completion candidate.

Use verify_dragon_realtime.py for the user-approved sparse B implementation.
Only the panel/preview helpers below are reused by that current verifier.

Camera-annotated sound heights isolate geometry, not the unknown factory audio
transfer law. Report full-image scores and readable-column scores separately.
"""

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
from prepare_dragon_x_reference import ATTACHMENTS, OUT, WHITE, corrected, read, sharp
from review_dpx9000_effects import f1
from review_dpx9000_revision import rendered_sites
from scipy.optimize import LinearConstraint, minimize

from car_dsp_lab.models.display_settings import DisplaySettings
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_dragon import DragonFlow
from car_dsp_lab.views.reference_view import ReferenceRenderer


def annotate(red, white):
    """Infer the missing line between readable cores, with one fixed fitting rule.

    White coordinates have four times the weight of red lower-edge estimates.
    The gradient constraint completes the contour rather than fitting camera
    dropouts as intentional holes. This is a corrected candidate, not raw fact.
    """
    rx, ry, wx, wy = [], [], [], []
    for x in range(64):
        rows, pale = np.flatnonzero(red[:, x]), np.flatnonzero(white[:, x])
        if len(rows) >= 8 and np.ptp(rows) == 16:
            rx.append(x)
            ry.append(rows.max() + 1)
        if len(pale):
            wx.append(x)
            wy.append(pale.min())
    rx, ry, wx, wy = map(np.asarray, (rx, ry, wx, wy))

    def objective(top):
        """Prefer observed white while keeping the red lower edge consistent."""
        return (np.sum((top[rx] - ry) ** 2) + 4 * np.sum((top[wx] - wy) ** 2)
                + .03 * np.sum(np.diff(top, n=2) ** 2))

    result = minimize(objective, np.full(64, 25.), method="SLSQP",
                      constraints=[LinearConstraint(np.diff(np.eye(64), axis=0), -1, 1)],
                      bounds=[(6, 30)] * 64, options={"maxiter": 200, "ftol": 1e-7})
    if not result.success:
        raise RuntimeError(f"Contour completion did not converge: {result.message}")
    return result.x


def panels(path, images, labels, width=560, *, height=None):
    """Save a labelled side-by-side aid, including an unmodified 50% OverRay."""
    font = pygame.font.SysFont("meiryo", 17)
    height = width // 2 if height is None else height
    sheet = pygame.Surface((width * len(images), height + 28))
    sheet.fill((0, 0, 0))
    for i, (rgb, title) in enumerate(zip(images, labels)):
        surface = pygame.surfarray.make_surface(rgb.transpose(1, 0, 2))
        sheet.blit(pygame.transform.smoothscale(surface, (width, height)), (i * width, 28))
        sheet.blit(font.render(title, True, (230, 240, 240)), (i * width + 4, 2))
    pygame.image.save(sheet, path)


def to_rgb(surface):
    """Read the final surface after the real display renderer has drawn it."""
    return pygame.surfarray.array3d(surface).transpose(1, 0, 2)


def compare_stills(renderer, config):
    """Audit all three stills, retaining uncertain and repaired areas explicitly."""
    results, cards = [], []
    for number, (_, title, _) in enumerate(ATTACHMENTS, 1):
        prefix = OUT / "attachments" / f"{number}_{title}"
        measured = np.load(f"{prefix}_cores.npz")
        red, white, values = measured["red"], measured["white"], measured["rgb"]
        top = annotate(red, white)
        dragon = DragonFlow()
        dragon.level = np.clip((30 - top) / 24, 0, 1) ** (1 / .85)
        dragon.white_visible = True
        columns = np.flatnonzero(red.any(axis=0))
        dragon.heads = [float(columns.max())]
        dragon.passage_columns = int(columns.max() - columns.min() + 1)
        visual = Visual9000(Info9000("text", "Dragon"), dragon.render(1), dragon.render(2))
        canvas = renderer.canvas([0] * 11, visual=visual)
        drawn = rendered_sites(canvas, config.center_roi)
        app = to_rgb(pygame.transform.smoothscale(canvas.subsurface(config.center_roi), (1280, 640)))
        pygame.image.save(canvas, f"{prefix}_actual_app.png")
        # This independent, stricter bright-core test is fixed for all stills.
        r, g, b = np.moveaxis(values, -1, 0)
        reference = ((r > 180) & (r - g > 45) & (r - b > 60) & ~WHITE,
                     (g > 155) & (b > 145) & (g > r * .7) & WHITE)
        colour_results = []
        for bit, actual, expected in zip((1, 2), drawn, reference):
            counts = expected.sum(axis=0)
            readable = counts >= 8 if bit == 1 else counts == 2
            full = f1(actual, expected)
            visible = f1(actual[:, readable], expected[:, readable])
            if not readable.any():
                raise AssertionError("No complete readable columns in the independent observation")
            colour_results.append({"colour": "red" if bit == 1 else "white",
                                   "full_observed_f1": full,
                                   "readable_column_f1": visible,
                                   "readable_columns": np.flatnonzero(readable).tolist(),
                                   "readable_reference_cores": int(expected[:, readable].sum()),
                                   "all_reference_cores": int(expected.sum()),
                                   "rendered_cores": int(actual.sum()),
                                   "readable_passed_90pct": visible["f1"] >= .9})
        source = read(f"{prefix}_original.png")
        camera = corrected(source, measured["quad"])
        # The raw core map does not fill missing columns; the actual app does.
        cores = to_rgb(sharp(*reference))
        blend = ((app.astype(float) + camera) / 2).astype(np.uint8)
        core_blend = ((app.astype(float) + cores) / 2).astype(np.uint8)
        panels(f"{prefix}_overlay.png", [camera, app, blend],
               [f"補正した原画像 {title}", "実際のPygame描画・補完あり", "50% OverRay"])
        panels(f"{prefix}_core_overlay.png", [cores, app, core_blend],
               ["判読した原画像のコア・補完なし", "実際の描画・欠けの補完あり", "50% OverRay"])
        np.savez_compressed(f"{prefix}_annotation.npz", upper=top,
                            observed_red=red, observed_white=white)
        pygame.image.save(sharp(*drawn), f"{prefix}_reconstruction_candidate.png")
        results.append({"attachment": number, "time_label": title, "colours": colour_results})
        cards.extend([camera, app, blend])
    sheet = pygame.Surface((1680, 3 * 308))
    for row, (_, title, _) in enumerate(ATTACHMENTS):
        for col, rgb in enumerate(cards[row * 3:row * 3 + 3]):
            pic = pygame.surfarray.make_surface(rgb.transpose(1, 0, 2))
            sheet.blit(pygame.transform.smoothscale(pic, (560, 280)), (col * 560, row * 308 + 28))
            label_ = (f"補正原画像 {title}", "実際の描画・補完", "50% OverRay")[col]
            sheet.blit(pygame.font.SysFont("meiryo", 17).render(label_, True, "white"),
                       (col * 560 + 4, row * 308 + 2))
    pygame.image.save(sheet, OUT / "comparison_all.png")
    return results


def transport_measurement():
    """Fit the first clear leading edge, with the measurement interval disclosed."""
    frames = np.load(OUT / "motion_0p1s.npz")["red"]
    records = json.loads((OUT / "motion_0p1s.json").read_text(encoding="utf-8"))
    times, edges = [], []
    for mask, record in zip(frames, records):
        second = record["requested_s"]
        columns = np.flatnonzero(mask.sum(axis=0) >= 3)
        if 7.6 <= second <= 9.4 and len(columns):
            times.append(second)
            edges.append(int(columns.max()))
    speed, offset = np.polyfit(times, edges, 1)
    return {"interval_s": [7.6, 9.4], "sample_count": len(times),
            "measured_leading_edge_columns_per_s": float(speed),
            "estimated_entry_s": float(-offset / speed),
            "app_columns_per_s": DragonFlow().speed,
            "speed_error_percent": float(abs(DragonFlow().speed - speed) / speed * 100),
            "limits": "Later exposures have severe multiplexing losses; 4s recurrence is approximate"}


def preview(renderer, config):
    """Record the real app renderer with changing sound-shaped inputs, no audio output."""
    width, height, fps, duration = 960, 480, 30, 8
    path = OUT / "dragon_runtime_preview.mp4"
    process = subprocess.Popen([
        "ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{width}x{height}", "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264",
        "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path),
    ], stdin=subprocess.PIPE)
    dragon = DragonFlow()
    cards = pygame.Surface((4 * 480, 2 * 270))
    font = pygame.font.SysFont("meiryo", 17)
    sample_columns = np.arange(64)
    # Heights are test fixtures chosen to show separate red/white mechanisms.
    # This is labelled a test input, never presented as recovered factory PCM.
    for frame in range(fps * duration):
        second = frame / fps
        bass = .17 + .35 * (int(second * 2) % 2)
        treble = .12 + .3 * (int(second * 3) % 3) / 2
        values = (.05 + bass * np.exp(-((sample_columns - 13) / 9) ** 2)
                  + treble * np.exp(-((sample_columns - 44) / 9) ** 2))
        dragon.advance(np.full(11, values.max()), np.zeros(4), 1 / fps, surface=values)
        visual = Visual9000(Info9000("text", "Dragon"), dragon.render(1), dragon.render(2))
        canvas = renderer.canvas([0] * 11, visual=visual)
        panel = pygame.transform.smoothscale(canvas.subsurface(config.center_roi), (width, height))
        process.stdin.write(to_rgb(panel).tobytes())
        if frame % fps == 0:
            i = frame // fps
            cards.blit(pygame.transform.smoothscale(panel, (480, 240)), (i % 4 * 480, i // 4 * 270 + 28))
            cards.blit(font.render(f"試験入力 {second:.1f}s", True, "white"),
                       (i % 4 * 480 + 4, i // 4 * 270 + 2))
    process.stdin.close()
    if process.wait():
        raise RuntimeError("Preview encoding failed")
    pygame.image.save(cards, OUT / "runtime_timeline.png")


def embedded_check():
    """Exercise the Windows worker's real PCM-to-image path without audio devices."""
    from car_dsp_lab.controllers.embedded_engine import EmbeddedEngine

    pcm_time = np.arange(4096) / 48000
    pcm = np.column_stack([.025 * np.sin(2 * np.pi * 1000 * pcm_time)] * 2).astype("<f4")
    packet = {"model": "dpx9000", "epoch": 1, "play_opening": False, "source": "AUX",
              "display": asdict(DisplaySettings(model="dpx9000", analyzer_9000=5,
                                                red_9000=5, white_9000=5, custom_9000=False)),
              "pcm": base64.b64encode(pcm.tobytes()).decode(), "pcm_rate": 48000,
              "parent": {"dsp_enabled": False, "sound_field": "k_bypass",
                         "eq": {"name": "Flat", "gains": [0.] * 9, "enabled": False}}}
    engine = EmbeddedEngine(packet)
    now = [time.monotonic()]
    engine.controller.clock = lambda: now[0]
    engine.controller.last_time = now[0]
    engine.controller.character_clock.clock = lambda: now[0]
    engine.controller.character_clock.origin = now[0]
    records = []
    try:
        for frame in range(181):
            now[0] += 1 / 60
            engine.apply(packet)
            image = engine.render((1080, 540))
            if frame in (60, 120, 180):
                pygame.image.save(image, OUT / f"embedded_worker_{frame // 60}s.png")
                visual = engine.controller.visual
                rows, cols = np.nonzero(visual.white)
                records.append({"second": frame // 60,
                                "white_cores": int(visual.white.sum()),
                                "red_cores": int(visual.red.sum()),
                                "peak_column": float(cols[rows <= rows.min() + 1].mean()),
                                "red_columns": np.flatnonzero(visual.red.any(axis=0)).tolist()})
        if any(abs(item["peak_column"] - records[0]["peak_column"]) > 1 for item in records[1:]):
            raise AssertionError("Embedded Dragon white drifted horizontally on a constant tone")
        if records[0]["red_columns"] == records[-1]["red_columns"]:
            raise AssertionError("Embedded Dragon red did not advance")
        return {"passed": True, "audio_output": False, "tone_hz": 1000,
                "pcm_amplitude": .025, "records": records}
    finally:
        engine.controller.close()


def main():
    """Keep static shape evidence separate from temporal and audio causality tests."""
    pygame.font.init()
    config, photo = load_reference()
    renderer = ReferenceRenderer(config, photo)
    report = {"stills": compare_stills(renderer, config),
              "transport": transport_measurement(),
              "embedded_pcm_path": embedded_check(),
              "method": "Camera-annotated input isolates geometry; no claim of factory audio identity",
              "completion": "Missing white columns and exposure gaps are completed as requested",
              "score_scope": "90% criterion applies only to fully readable columns; full raw scores retained"}
    (OUT / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    preview(renderer, config)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
