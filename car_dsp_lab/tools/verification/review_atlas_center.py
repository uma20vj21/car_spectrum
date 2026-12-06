"""Register Atlas footage on the fixed red bands and measure white-map motion."""

import argparse
import base64
import importlib.util
import json
import os
import shutil
import subprocess
import time
import wave
from dataclasses import asdict
from itertools import product
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from review_dpx9000_effects import f1, rectify
from review_dpx9000_revision import rendered_sites
from scipy.ndimage import gaussian_filter, map_coordinates, maximum_filter
from scipy.optimize import least_squares
from scipy.spatial import cKDTree
from verify_dragon_x import panels, to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.embedded_engine import EmbeddedEngine
from car_dsp_lab.models.display_settings import DisplaySettings
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_atlas import AtlasMotion
from car_dsp_lab.processing.dpx9000_geometry import WHITE
from car_dsp_lab.views.reference_view import ReferenceRenderer

ROOT = PROJECT_ROOT / "reports/reference_9000"
OUT = ROOT / "atlas_center_20261122"
RECORDING = Path("C:/Users/34gtr/Videos/レコーディング 2026-11-20 232329.mp4")
YOUTUBE = ROOT / "resampled_20261117/source.mkv"
BACKUP = PROJECT_ROOT / "backups/atlas_center_before_20261122/dpx9000_atlas.py"
SAVED_LAYOUT = PROJECT_ROOT / "backups/atlas_coast_only_before_20261122/processing/dpx9000_atlas.py"
ATTACHMENTS = (
    ("426e9e92-5c99-42cb-8f1c-585a46c9eadb", [(122, 9), (603, 9), (603, 247), (122, 247)]),
    ("caf0b9be-b5b2-44eb-a7f8-3efe3d7f07e1", [(129, 8), (611, 8), (611, 246), (129, 246)]),
    ("f8b3e7d6-ffe7-4a77-bb8b-b4369a8349dd", [(130, 12), (613, 12), (613, 251), (130, 251)]),
    ("eafdd182-6636-4b5a-82f6-8c85b9c3063b", [(158, 115), (678, 131), (660, 375), (158, 369)]),
    ("94cfda1b-73b1-4283-80eb-37258a0c1b41", [(164, 129), (682, 146), (669, 390), (163, 381)]),
    ("39a8f3f3-8ff8-4198-9a04-e952ad239bc1", [(163, 114), (679, 131), (665, 377), (162, 368)]),
    ("107515ee-44ab-424d-97a8-5e31764ba549", [(180, 117), (700, 132), (681, 376), (179, 369)]),
)


def frames(path, start, count, crop):
    """Decode consecutive original 30 fps exposures in the display neighbourhood."""
    x, y, width, height = crop
    with subprocess.Popen([
        "ffmpeg", "-v", "error", "-nostdin", "-ss", str(start / 30), "-i", str(path),
        "-frames:v", str(count), "-vf", f"format=rgb24,crop={width}:{height}:{x}:{y}:exact=1",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], stdout=subprocess.PIPE) as process:
        for _ in range(count):
            rgb = process.stdout.read(width * height * 3)
            if len(rgb) != width * height * 3:
                raise RuntimeError(f"Incomplete frame from {path.name}")
            yield np.frombuffer(rgb, np.uint8).reshape(height, width, 3)
        if process.wait():
            raise RuntimeError(f"ffmpeg failed on {path.name}")


def register(rgb, seed, sites):
    """Fix perspective using maxima at unchanged red sites from all nine rows."""
    red, _, blue = np.moveaxis(gaussian_filter(rgb.astype(float), (.45, .45, 0)), -1, 0)
    warm = red - blue
    py, px = np.nonzero((warm == maximum_filter(warm, size=5)) & (warm > 46) & (red > 125))
    observations = np.column_stack([py, px])
    quad = np.asarray(seed, float)
    pitch = np.linalg.norm(quad[1] - quad[0]) / 64
    tree = cKDTree(observations)
    for _ in range(6):
        y, x = coordinates(quad, 64, 32)
        distance, index = tree.query(np.column_stack([y[sites], x[sites]]))
        good = distance < .88 * pitch
        if np.count_nonzero(good) < 50:
            raise ValueError("Too few fixed red emitters to register Atlas")
        target = observations[index[good]]

        def residual(corners, good=good, target=target):
            """Keep one transformation for the entire panel."""
            yy, xx = coordinates(corners.reshape(4, 2), 64, 32)
            return (np.column_stack([yy[sites][good], xx[sites][good]]) - target).ravel()

        quad = least_squares(residual, quad.ravel(), loss="soft_l1", f_scale=.8).x.reshape(4, 2)
    return quad, float(np.median(np.linalg.norm(residual(quad.ravel()).reshape(-1, 2), axis=1)))


def attachment_rgb(index):
    """Keep the supplied file intact and return its original pixels."""
    folder = OUT / "attachments"
    folder.mkdir(exist_ok=True)
    path = folder / f"original_{index:02d}.png"
    if not path.exists():
        name, _ = ATTACHMENTS[index - 1]
        shutil.copy2(Path(os.environ["TEMP"]) / f"codex-clipboard-{name}.png", path)
    return to_rgb(pygame.image.load(path))


def masks(rgb, quad):
    """Read real emitters using fixed colour thresholds at their physical sites."""
    y, x = coordinates(quad, 64, 32)
    smooth = gaussian_filter(rgb.astype(float), (.4, .4, 0))
    values = np.stack([map_coordinates(smooth[..., c], [y, x], order=1) for c in range(3)], -1)
    r, g, b = np.moveaxis(values, -1, 0)
    return (r > 145) & (r - b > 52) & ~WHITE, (g > 127) & (b > 111) & WHITE & (g > r * .73)


def f1_rows(actual, expected):
    """Score lit sites, with false positives and misses in the denominator."""
    return 2 * np.count_nonzero(actual & expected, axis=-1) / np.maximum(
        1, np.count_nonzero(actual, axis=-1) + np.count_nonzero(expected, axis=-1)
    )


def measure(white, atlas):
    """Distinguish a map-wide scroll from changes to individual coastlines."""
    expected = white.reshape(-1, 32 * 64)
    rolls = np.stack([np.roll(atlas.base > 0, shift, axis=1).ravel() for shift in range(0, 64, 2)])
    scores = f1_rows(rolls[None, :, :], expected[:, None, :])
    best = np.argmax(scores, axis=1)
    return 2 * best, scores[:, 0], scores[np.arange(len(scores)), best]


def inspect():
    """Retain corrected stills and native-frame position evidence for the report."""
    OUT.mkdir(exist_ok=True)
    pygame.font.init()
    atlas = AtlasMotion()
    samples = []
    for index, (_, seed) in enumerate(ATTACHMENTS, 1):
        rgb = attachment_rgb(index)
        quad, error = register(rgb, seed, atlas.red > 0)
        red, white = masks(rgb, quad)
        samples.append((red, white, quad))
        print("attachment", index, "red", int(red.sum()), "white", int(white.sum()),
              "red_error_px", round(error, 2), "roll, base and roll F1", [a.tolist() for a in measure(white, atlas)])
    panels(OUT / "attachments_comparison.png", [
        rectify(attachment_rgb(index), samples[index - 1][2], (960, 480)) for index in range(4, 8)
    ], [f"添付 {i}　固定の赤い点に位置合わせ" for i in range(4, 8)], width=480)
    np.savez_compressed(OUT / "attachment_masks.npz", red=[s[0] for s in samples], white=[s[1] for s in samples],
                        quad=[s[2] for s in samples])
    for name, path, start, count, crop, seed in (
        ("recording", RECORDING, 60, 102, (240, 90, 625, 330),
         [(278, 113), (795, 129), (778, 378), (278, 365)]),
        ("youtube", YOUTUBE, 4480, 34, (654, 357, 594, 313),
         [(676, 374), (1231, 373), (1230, 656), (676, 659)]),
    ):
        red_masks, white_masks, quads, errors, missing = [], [], [], [], []
        quad = np.asarray(seed, float) - crop[:2]
        for index, rgb in enumerate(frames(path, start, count, crop), start):
            try:
                quad, error = register(rgb, quad, atlas.red > 0)
            except ValueError:
                missing.append(index)
                error = np.nan
            red, white = masks(rgb, quad)
            red_masks.append(red)
            white_masks.append(white)
            quads.append(quad + crop[:2])
            errors.append(error)
        shift, base, scores = measure(np.asarray(white_masks), atlas)
        print(name, "F1 base/rolled quantiles", np.percentile(np.stack([base, scores]), [0, 10, 50, 90, 100], axis=1).round(3).tolist())
        unusual = np.flatnonzero((shift > 4) & (shift < 60) & (scores > .6)) + start
        print(name, "large roll intervals", (unusual / 30).round(3).tolist())
        print(name, "red average", float(np.mean(red_masks, axis=0)[atlas.red > 0].mean()),
              "error median", float(np.nanmedian(errors)), "unregistered frames", missing)
        np.savez_compressed(OUT / f"{name}_masks.npz", red=red_masks, white=white_masks, quad=quads,
                            errors=errors, start=start, best_roll=shift, base_f1=base, rolled_f1=scores, crop=crop)


def geometry():
    """Compare the available output poses with hardware, independently of PCM timing."""
    atlas = AtlasMotion()
    config, photo = load_reference()
    renderer = ReferenceRenderer(config, photo)
    steps = list(product(range(3), repeat=len(atlas.regions)))
    white_masks = []
    for pose in steps:
        atlas.steps_now = pose
        white_masks.append(atlas.render().astype(bool))
    candidates = np.asarray(white_masks)
    attachment = np.load(OUT / "attachment_masks.npz")
    recording = np.load(OUT / "recording_masks.npz")
    source_quad = recording["quad"][135 - int(recording["start"])]
    use_clip = tuple(recording["crop"].tolist())
    clip_image, = frames(RECORDING, 135, 1, use_clip)
    cases = [(f"添付{i}", attachment_rgb(i), attachment["quad"][i - 1], attachment["white"][i - 1])
             for i in range(4, 8)]
    cases.append(("実機録画 4.50秒", clip_image, source_quad - use_clip[:2],
                  recording["white"][135 - int(recording["start"])]))
    records = []
    for index, (label, rgb, quad, observed) in enumerate(cases, 4):
        # Resolve position with the source white coordinates. The scores here
        # measure reachable geometry, separate from the unknown input audio.
        scores = f1_rows(candidates.reshape(-1, 2048), observed.ravel())
        best = int(scores.argmax())
        surface = renderer.canvas(np.zeros(11), visual=Visual9000(Info9000("text", "Atlas"),
                                                                  atlas.red, candidates[best]))
        seen = rendered_sites(surface, config.center_roi)[1]
        before = f1(atlas.base.astype(bool), observed)
        after = f1(seen, observed)
        camera = rectify(rgb, quad, (1280, 640))
        drawn = to_rgb(pygame.transform.smoothscale(surface.subsurface(config.center_roi), (1280, 640)))
        overlay = ((camera.astype(float) + drawn) / 2).astype(np.uint8)
        panels(OUT / f"overlay_{index:02d}.png", [camera, drawn, overlay],
               [f"{label}・補正後", "同じ位置の描画", "50% Overlay"], width=480)
        records.append({"source": label, "before": before, "after": after,
                        "steps": {r["name"]: s for r, s in zip(atlas.regions, steps[best])}})
    return records


def rhythm_pcm():
    """Build a short rhythm that exercises five regions and full-map accents."""
    rate = 48000
    frequencies = (70, 141, 328, 1102, 8004)
    n = 8 * rate
    pcm = np.zeros(n, np.float32)
    beat_length = round(.4 * rate)
    t = np.arange(beat_length) / rate
    env = np.minimum(t / .035, 1) * np.minimum((.4 - t) / .08, 1)
    # Isolate the bands on the first five beats, then play them together.
    for i, group in enumerate(((0,), (1,), (2,), (3,), (4,), (0, 2, 3), (1, 4), (0, 1, 2, 3, 4))):
        begin = round((.5 + i * .85) * rate)
        for band in group:
            # The higher notes in the playback file stay quiet and brief.
            amplitude = (.017, .014, .010, .007, .005)[band]
            pcm[begin:begin + beat_length] += amplitude * np.sin(2 * np.pi * frequencies[band] * t) * env
    return np.column_stack((pcm, pcm))


def write_probe(pcm, output=OUT):
    """Write the local comparison audio as a disposable WAV."""
    path = output / "test_rhythm.wav"
    with wave.open(str(path), "wb") as handle:
        handle.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        handle.writeframes(np.rint(pcm * 32767).astype("<i2").tobytes())
    return path


def previous_atlas(path=BACKUP):
    """Run the saved implementation with the archived version-one artwork."""
    spec = importlib.util.spec_from_file_location("previous_atlas", path)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(SAVED_LAYOUT)
    spec.loader.exec_module(module)
    return module.AtlasMotion()


def preview(pcm, probe, *, output=OUT, prior_motion=None):
    """Send each original PCM window through the app's embedded display engine."""
    settings = asdict(DisplaySettings(model="dpx9000", analyzer_9000=0, red_9000=0,
                                      white_9000=0, custom_9000=False, spectrum_gain_db=12))
    packet = {"model": "dpx9000", "epoch": 1, "play_opening": False, "source": "AUX",
              "display": settings, "pcm": "", "pcm_rate": 48000,
              "parent": {"dsp_enabled": False, "sound_field": "k_bypass",
                         "eq": {"name": "Flat", "gains": [0.] * 9, "enabled": False}}}
    engine = EmbeddedEngine(packet)
    controller = engine.controller
    start = time.monotonic()
    now = [start]
    controller.clock = controller.character_clock.clock = lambda: now[0]
    controller.last_time = controller.character_clock.origin = start
    config = controller.config
    atlas = controller.display.patterns.atlas
    previous = previous_atlas() if prior_motion is None else prior_motion
    poses, white_counts, before_counts, overlay_counts = [], [], [], []
    panel_width, panel_height = 640, 320
    sheet = pygame.Surface((2 * panel_width, panel_height + 32))
    font = pygame.font.SysFont("meiryo", 20)
    with subprocess.Popen([
        "ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{sheet.get_width()}x{sheet.get_height()}", "-r", "30", "-i", "-", "-i", str(probe),
        "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart",
        str(output / "atlas_before_after.mp4"),
    ], stdin=subprocess.PIPE) as process:
        try:
            for index, end in enumerate(range(1600, len(pcm) + 1, 1600), 1):
                now[0] = start + index / 30
                window = pcm[max(0, end - config.fft_size):end]
                packet["pcm"] = base64.b64encode(window.astype("<f4").tobytes()).decode()
                engine.apply(packet)
                controller.tick()
                current = controller.visual
                analyzer = controller.analyzer
                previous.advance(analyzer.atlas_target if prior_motion is None else analyzer.atlas_motion_target, 1 / 30)
                before = Visual9000(current.info, previous.red, previous.render())
                sheet.fill("black")
                for i, (title, visual) in enumerate((("修正前", before), ("修正後", current))):
                    canvas = engine.renderer.canvas(controller.analyzer.heights, visual=visual)
                    centre = canvas.subsurface(config.center_roi)
                    sheet.blit(pygame.transform.smoothscale(centre, (panel_width, panel_height)), (i * panel_width, 32))
                    sheet.blit(font.render(title, True, "white"), (i * panel_width + 12, 2))
                process.stdin.write(to_rgb(sheet).tobytes())
                poses.append(atlas.steps_now)
                white_counts.append(int(current.white.sum()))
                before_counts.append(int(before.white.sum()))
                expected_count = int(atlas.fixed.sum()) + sum(len(coast) for coast in atlas.points)
                overlay_counts.append(expected_count - white_counts[-1])
                if not np.array_equal(current.red, previous.red) or current.effect:
                    raise AssertionError("Normal Atlas red bands or transition state changed")
            process.stdin.close()
            if process.wait():
                raise RuntimeError("Failed to encode the Atlas preview")
            if not np.array_equal(controller.visual.white, atlas.base):
                raise AssertionError("The Atlas coastline failed to settle")
        finally:
            controller.close()
    values = np.asarray(poses)
    if not (values.max(0) == 2).all():
        raise AssertionError("The embedded audio path did not approach in every region")
    return {"fps": 30, "frames": len(poses), "restored_silence": True,
            "white_dots_before": before_counts, "white_dots_after": white_counts,
            "shared_white_sites_after": overlay_counts,
            "steps": {region["name"]: list(map(int, values[:, i])) for i, region in enumerate(atlas.regions)}}


def verify():
    """Save the pose overlay and the same-audio before/after demonstration."""
    pygame.font.init()
    pcm = rhythm_pcm()
    probe = write_probe(pcm)
    report = {"geometry": geometry(), "embedded_pcm": preview(pcm, probe)}
    (OUT / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["geometry"], ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="render both implementations and save overlays")
    if parser.parse_args().verify:
        verify()
    else:
        inspect()
