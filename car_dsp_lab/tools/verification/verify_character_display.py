"""Export photo/video overlays, reviewed-cell checks and full-render timing under reports."""

import hashlib
import json
import os
import subprocess
import time
from dataclasses import replace

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer, ReferenceView

FOLDER = PROJECT_ROOT / "reports/reference_9000/character_build"


def label(surface, text, xy, size=16):
    font = pygame.font.SysFont("meiryo", size)
    surface.blit(font.render(text, True, (206, 225, 235)), xy)


def save(surface, name):
    pygame.image.save(surface, str(FOLDER / name))


def rgb(surface):
    return pygame.surfarray.array3d(surface).transpose(1, 0, 2)


def surface(array):
    return pygame.surfarray.make_surface(np.asarray(array, np.uint8).transpose(1, 0, 2))


def overlay(a, b):
    # Bright source in magenta, application in cyan; agreement appears white.
    aa, bb = np.minimum(a[..., 1], a[..., 2]), np.minimum(b[..., 1], b[..., 2])
    return surface(np.stack((aa, bb, np.maximum(aa, bb)), axis=2))


def photo_checks(scene, renderer):
    photo = rgb(renderer.background)
    light = np.minimum(photo[..., 1], photo[..., 2]).astype(float)
    data = json.loads(
        (scene.texture_path.parent / "character_shapes.json").read_text(encoding="utf-8")
    )
    cells = {}
    sheet = pygame.Surface((1774, 180 * 3 + 3 * 28))
    sheet.fill((3, 6, 9))
    raw = renderer.background.subsurface((0, 0, 1774, 180))
    frame = renderer.canvas(
        [0] * renderer.config.band_count, character_state=scene.sample(0)
    ).subsurface((0, 0, 1774, 180))
    for row, (caption, image) in enumerate(
        (
            ("Supplied photograph", raw),
            ("Application at photo composition / t=0", frame),
            ("Overlay: source magenta / application cyan", overlay(rgb(raw), rgb(frame))),
        )
    ):
        label(sheet, caption, (10, row * 208 + 4))
        sheet.blit(image, (0, row * 208 + 28))
    save(sheet, "photo_comparison.png")
    poses = pygame.Surface((1100, 510))
    poses.fill((3, 6, 9))
    for i, name in enumerate(("walk_a", "walk_b", "walk_c", "walk_d")):
        art = scene.shapes[name]
        item = renderer.characters.sprites[name, 1.0]
        x, y = i % 2 * 550, i // 2 * 255
        label(poses, f"{name} / {art.source['type']}", (x + 8, y + 4))
        poses.blit(
            pygame.transform.scale(item, (item.get_width() * 2, item.get_height() * 2)),
            (x + 10, y + 28),
        )
        counts = {str(c): sum(row.count(str(c)) for row in art.confidence) for c in (0, 1, 2)}
        cells[name] = {"confidence_cells": counts, "lit_dots": len(art.points)}
        if art.source["type"] == "photo_reviewed":
            x0, y0 = data["shapes"][name]["photo_origin"]
            mask = np.array([[v == "1" for v in row] for row in art.rows])
            known = np.array([[v == "2" for v in row] for row in art.confidence])
            yy, xx = np.indices(mask.shape)
            observed = map_coordinates(
                light, [y0 + yy * scene.pitch[1], x0 + xx * scene.pitch[0]], order=1
            )
            mismatches = np.count_nonzero(known & (mask != (observed > 180)))
            cells[name]["reviewed_cell_mismatches"] = int(mismatches)
    save(poses, "pose_sheet.png")
    for t in (0, 0.5, 1, 1.5, 2, 3, 6.93, 14, 21, 25, 26, 28):
        save(
            renderer.fitted(
                [0] * renderer.config.band_count, (1280, 640), character_state=scene.sample(t)
            ),
            f"scene_{t:05.2f}.png",
        )
    return cells


def video_checks(scene, renderer):
    cache = PROJECT_ROOT / "reports/reference_9000/character_study/registered_upper.npz"
    video = PROJECT_ROOT / "reports/reference_9000/video_study/source.mp4"
    if not cache.exists():
        from study_reference_character import video_study

        views, _ = video_study()
    else:
        views = np.load(cache)["frames"]
    times = [0, 1, 2, 3, 6, 7, 14, 21, 25, 26, 28]
    sheet = pygame.Surface((1536, len(times) * 80))
    sheet.fill((3, 6, 9))
    offset = 1.0  # One common offset from the measured body track; no per-frame warping.
    for row, t in enumerate(times):
        reference = views[round(t * 30)]
        state = scene.sample(t + offset)
        model = rgb(pygame.transform.smoothscale(renderer.characters.render(state), (1024, 96)))
        images = (surface(reference), surface(model), overlay(reference, model))
        for col, image in enumerate(images):
            label(
                sheet,
                f"{t}s / {('source', 'app (+1.0s photo phase)', 'overlay')[col]}",
                (col * 512 + 5, row * 80 + 2),
                14,
            )
            sheet.blit(pygame.transform.smoothscale(image, (512, 48)), (col * 512, row * 80 + 25))
    save(sheet, "video_comparison.png")
    reference_bg = np.percentile(np.minimum(views[::10, ..., 1], views[::10, ..., 2]), 15, axis=0)
    tracking = []
    for index in range(0, 208, 3):
        t = index / 30
        state = scene.sample(t + offset)
        model = rgb(pygame.transform.smoothscale(renderer.characters.render(state), (1024, 96)))
        bg = rgb(
            pygame.transform.smoothscale(
                renderer.characters.render(replace(state, actors=())), (1024, 96)
            )
        )
        expected = 695 - 61.2 * t
        x0, x1 = max(0, round(expected) - 65), min(1024, round(expected) + 65)
        xs = np.arange(x0, x1)

        def center(image, background, x0=x0, x1=x1, xs=xs):
            moving = np.maximum(
                0, np.minimum(image[..., 1], image[..., 2]).astype(float) - background
            )
            weights = moving[29:68, x0:x1].sum(axis=0)
            return float(np.sum(xs * weights) / weights.sum())

        a = center(views[index], reference_bg)
        b = center(model, np.minimum(bg[..., 1], bg[..., 2]))
        tracking.append({"t": t, "source_x": a, "model_x": b, "error_px": b - a})
    residual = np.array([p["error_px"] for p in tracking])
    return {
        "source_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
        "common_photo_time_offset_s": offset,
        "scope": "camera-registered body centroids, first 6.9s; photo dot art is not recoverable from the video bloom",
        "rmse_px_at_1024": float(np.sqrt(np.mean(residual**2))),
        "p95_abs_px_at_1024": float(np.percentile(np.abs(residual), 95)),
        "tracking": tracking,
    }


def animation(scene, renderer):
    destination = FOLDER / "character_preview.mp4"
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "1280x640",
            "-r",
            "30",
            "-i",
            "-",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            str(destination),
        ],
        stdin=subprocess.PIPE,
    )
    try:
        for n in range(240):
            t = n / 30
            heights = np.rint(
                (np.sin(np.arange(renderer.config.band_count) * 0.5 + t * 2.8) * 0.3 + 0.4) * 26
            ).astype(int)
            frame = renderer.fitted(
                heights,
                (1280, 640),
                frame_step=round((np.sin(t * 3) + 1) * 4),
                character_state=scene.sample(t),
            )
            process.stdin.write(pygame.image.tobytes(frame, "RGB"))
    finally:
        process.stdin.close()
    if process.wait(timeout=60):
        raise RuntimeError("Animation export failed")


def performance(scene, renderer, config):
    now = [0.0]
    c = ReferenceController(config, no_audio=True, clock=lambda: now[0], character_scene=scene)
    c.select("tone_1000")
    view = ReferenceView(renderer)
    destination = pygame.Surface((1280, 772))
    timings = []
    for n in range(600):
        now[0] = n / 60
        start = time.perf_counter()
        c.tick()
        view.draw(destination, c)
        if n >= 120:
            timings.append((time.perf_counter() - start) * 1000)
    c.close()
    save(destination, "integrated_ui.png")
    return {
        "scope": "FFT + central bars/red frame + upper animation + full scaling + controls; offscreen, excludes OS present",
        "frames": len(timings),
        "median_ms": float(np.median(timings)),
        "p95_ms": float(np.percentile(timings, 95)),
        "max_ms": max(timings),
    }


def main():
    FOLDER.mkdir(parents=True, exist_ok=True)
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    report = {
        "photo_cells": photo_checks(scene, renderer),
        "video": video_checks(scene, renderer),
        "performance": performance(scene, renderer, config),
    }
    animation(scene, renderer)
    (FOLDER / "verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {**report, "video": {k: v for k, v in report["video"].items() if k != "tracking"}},
            ensure_ascii=False,
            indent=2,
        )
    )
    assert all(v.get("reviewed_cell_mismatches", 0) == 0 for v in report["photo_cells"].values())
    assert report["performance"]["p95_ms"] < 16.67


if __name__ == "__main__":
    main()
