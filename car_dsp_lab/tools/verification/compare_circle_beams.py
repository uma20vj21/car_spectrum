"""Compare both Circle Beams clips with the Windows display worker offscreen."""

import base64
import importlib.util
import json
import os
import subprocess
import time
from dataclasses import asdict, replace
from functools import cache
from zipimport import zipimporter

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from prepare_dragon_x_reference import corrected, fit_grid
from review_circle_beams import CLIPS, OUT, decode, emitter_values, video_path
from review_dpx9000_revision import rendered_sites
from verify_dragon_x import panels, to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.embedded_engine import EmbeddedEngine
from car_dsp_lab.models.display_settings import DisplaySettings
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing import dpx9000_music
from car_dsp_lab.views.reference_view import ReferenceRenderer

WINDOWS = {"210341": (32, 135), "210439": (0, 138)}
POSES = {"210341": (48, 72, 84, 124), "210439": (84, 104, 112, 124)}
PREROLL_PHASE = {"210341": None, "210439": 1.30}
PANEL = (400, 200)
UPSCALED_PANEL = (1280, 640)
LEFT_LOWER = np.s_[16:, :32]


@cache
def historical_beams():
    """Load the November 22 ring model from the snapshot for that comparison."""
    path = PROJECT_ROOT / "backups/circle_beams_before_20261129.zip"
    loader = zipimporter(str(path / "src/car_dsp_lab/processing"))
    spec = loader.find_spec("dpx9000_beams")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def historical_player():
    """Feed the old scalar playback model from the current four-band input."""
    class RecordedCircleBeams(historical_beams().CircleBeams):
        """Keep the archived white motion compatible with the current updater."""

        def advance(self, bands, dt):
            """Apply the same clipped strength used by the archived model."""
            super().advance(float(np.clip(np.max(bands), 0.0, 1.0)), dt)

    return RecordedCircleBeams()


def f1(actual, expected, axis=None):
    """Score exact lit sites with both missed and additional dots counted."""
    actual, expected = np.broadcast_arrays(actual, expected)
    related = np.count_nonzero(actual & expected, axis=axis)
    size = np.count_nonzero(actual, axis=axis) + np.count_nonzero(expected, axis=axis)
    return 2 * related / np.maximum(1, size)


def align_depths(white):
    """Fit up to four ring depths per half, independently of their timing."""
    result = np.zeros_like(white)
    rings = historical_beams().RING_MASKS
    candidates = rings.reshape(-1, *white.shape)
    depth_count = rings.shape[1]
    used = np.zeros(2, dtype=int)
    for _ in range(8):
        poses = candidates | result
        scores = f1(poses, white, axis=(1, 2))
        scores[np.repeat(used == 4, depth_count)] = 0
        best = int(scores.argmax())
        if scores[best] <= f1(result, white):
            break
        result = poses[best]
        used[best // depth_count] += 1
    return result


def mixed_exposures(sequence):
    """Flag a brighter exposure that is nearly the union of two nearby poses."""
    mixed = np.zeros(len(sequence), dtype=bool)
    counts = sequence.sum((1, 2))
    for index, frame in enumerate(sequence):
        before = range(max(0, index - 3), index)
        after = range(index + 1, min(index + 4, len(sequence)))
        mixed[index] = any(
            counts[index] >= max(counts[a], counts[b]) + 12
            and f1(frame, sequence[a] | sequence[b]) >= 0.98
            for a in before
            for b in after
        )
    return mixed


def panel(surface, roi, size=PANEL):
    """Return the Pygame renderer's visible panel pixels at comparison scale."""
    return to_rgb(pygame.transform.smoothscale(surface.subsurface(roi), size))


def pose_comparison(label, source, quad, observed, renderer, roi, legacy):
    """Save the corrected camera still, current rendering and a 50% OverRay."""
    fitted = align_depths(observed)
    red = np.zeros_like(fitted)
    visual = Visual9000(Info9000("text", "Circle Beams"), red, fitted)
    canvas = renderer.canvas(np.zeros(11), visual=visual)
    white = rendered_sites(canvas, roi)[1]
    if not np.array_equal(white, fitted):
        raise AssertionError("White ring sites changed on the way to Pygame")
    draw = panel(canvas, roi, UPSCALED_PANEL)
    camera = corrected(source, quad, UPSCALED_PANEL)
    if label in {"210341_072", "210439_104", "device_attached"}:
        pygame.image.save(
            pygame.surfarray.make_surface(camera.transpose(1, 0, 2)), OUT / f"corrected_{label}.png"
        )
    path = OUT / f"overlay_{label}.png"
    panels(
        path,
        [camera, draw, ((camera.astype(np.uint16) + draw) // 2).astype(np.uint8)],
        ["実機・補正後", "修正後・円ごとの位置を照合", "50% OverRay"],
        width=PANEL[0],
    )
    old_index = int(f1(legacy, observed, axis=(1, 2)).argmax())
    return {
        "source": label,
        "before_f1": float(f1(legacy[old_index], observed)),
        "after_f1": float(f1(white, observed)),
        "left_lower_observed": int(observed[LEFT_LOWER].sum()),
        "left_lower_before": int(legacy[old_index][LEFT_LOWER].sum()),
        "left_lower_after": int(white[LEFT_LOWER].sum()),
    }


def start_worker(analyzer=8, **display_options):
    """Use the normal inline AUX worker with a test clock and memory PCM."""
    settings = asdict(
        DisplaySettings(
            model="dpx9000",
            analyzer_9000=analyzer,
            red_9000=8,
            white_9000=8,
            custom_9000=False,
            spectrum_gain_db=12,
        ).update(display_options)
    )
    packet = {
        "model": "dpx9000",
        "epoch": 1,
        "play_opening": False,
        "source": "AUX",
        "display": settings,
        "pcm": "",
        "pcm_rate": 48000,
        "parent": {
            "dsp_enabled": False,
            "sound_field": "k_bypass",
            "eq": {"name": "Flat", "gains": [0.0] * 9, "enabled": False},
        },
    }
    engine = EmbeddedEngine(packet)
    controller = engine.controller
    origin = time.monotonic()
    now = [origin]
    controller.clock = controller.character_clock.clock = lambda: now[0]
    controller.last_time = controller.character_clock.origin = origin
    return engine, packet, now, origin


def previous_music(sequences):
    """Load the unmodified backup with its original runtime asset path."""
    path = (
        PROJECT_ROOT / "backups/circle_beams_before_20261122/src/car_dsp_lab/"
        "processing/dpx9000_music.py"
    )
    spec = importlib.util.spec_from_file_location("circle_beams_before", path)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = dpx9000_music.__file__
    spec.loader.exec_module(module)
    return module.MusicalArt9000(sequences)


def run_recording(name, frames, quad, expected):
    """Drive both versions with the same recorded PCM in timestamp order."""
    first, end = WINDOWS[name]
    pcm = np.frombuffer(
        subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-i",
                str(video_path(name)),
                "-ac",
                "2",
                "-ar",
                "48000",
                "-f",
                "f32le",
                "-",
            ]
        ),
        "<f4",
    ).reshape(-1, 2)
    engine, packet, now, origin = start_worker()
    controller = engine.controller
    patterns = controller.display.patterns
    patterns.beams = historical_player()
    previous = previous_music(patterns.sequences)
    roi = controller.config.center_roi
    sheet = pygame.Surface((3 * PANEL[0], PANEL[1] + 28))
    font = pygame.font.SysFont("meiryo", 16)
    brightness, old, new = [], [], []
    labels = ("実機・正面補正", "修正前・録画の音声を入力", "修正後・録画の音声を入力")
    tick = 0

    def feed(window):
        """Pass an audio window through the real analysis path and prior white code."""
        nonlocal tick
        tick += 1
        now[0] = origin + tick / 30
        packet["pcm"] = base64.b64encode(window.tobytes()).decode("ascii")
        engine.apply(packet)
        controller.tick()
        previous.advance(controller.analyzer.atlas_target, 1 / 30)

    try:
        preroll = PREROLL_PHASE[name]
        if preroll is not None:
            # The second recording starts mid-motion. Feed its first audio
            # window before the comparison to align one opening phase.
            for _ in range(240):
                feed(pcm[:1600])
                beams = patterns.beams
                if not beams.first_pass and beams.time - beams.cycle_start >= preroll:
                    break
            else:
                raise AssertionError("Unable to align the start of the second recording")
        alignment_frames = tick
        with subprocess.Popen(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-y",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                f"{sheet.get_width()}x{sheet.get_height()}",
                "-framerate",
                "30",
                "-i",
                "-",
                "-c:v",
                "libx264",
                "-crf",
                "19",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(OUT / f"{name}_comparison.mp4"),
            ],
            stdin=subprocess.PIPE,
        ) as process:
            with process.stdin as pipe:
                # An extra silent tail validates that the white layer finishes on its own.
                for index in range(first, end + 90):
                    sample = (index + 1) * 1600
                    window = (
                        pcm[max(0, sample - 4096) : sample]
                        if index < end
                        else np.empty((0, 2), "<f4")
                    )
                    feed(window)
                    visible = controller.visual
                    bands = controller.analyzer.atlas_target
                    before = replace(visible, white=previous.beams())
                    if visible.effect:
                        raise AssertionError("The normal Circle Beams path entered another effect")
                    red = (
                        patterns.motion["red_9"].at(patterns.red_phase, 1)
                        if patterns.active
                        else patterns.empty
                    )
                    if not np.array_equal(visible.red, red):
                        raise AssertionError("The independent red layer changed")
                    if index >= end:
                        continue
                    values = [corrected(frames[index], quad[index], PANEL)]
                    for visual in (before, visible):
                        draw = engine.renderer.canvas(controller.analyzer.heights, visual=visual)
                        white = rendered_sites(draw, roi)[1]
                        if not np.array_equal(white, visual.white > 0):
                            raise AssertionError("The worker did not draw the white mask")
                        values.append(panel(draw, roi))
                    old.append(before.white > 0)
                    new.append(visible.white > 0)
                    brightness.append(float(bands.max()))
                    sheet.fill((4, 4, 6))
                    for col, (rgb, title) in enumerate(zip(values, labels)):
                        x = col * PANEL[0]
                        label = f"{title} {index / 30:.2f}s" if col == 0 else title
                        sheet.blit(font.render(label, True, "white"), (x + 6, 2))
                        sheet.blit(pygame.surfarray.make_surface(rgb.transpose(1, 0, 2)), (x, 28))
                    pipe.write(to_rgb(sheet).tobytes())
            if process.wait():
                raise RuntimeError(f"Preview encode failed: {name}")
        if controller.visual.white.any() or patterns.beams.pairs:
            raise AssertionError("White circles survived three seconds of silence")
    finally:
        controller.close()
    truth = expected[first:end]
    return {
        "start": first,
        "end_exclusive": end,
        "alignment_preroll_frames": alignment_frames,
        "old_f1": float(f1(old, truth)),
        "new_f1": float(f1(new, truth)),
        "audio_energy_range": [min(brightness), max(brightness)],
        "maximum_left_lower_before": int(np.asarray(old)[:, 16:, :32].sum((1, 2)).max()),
        "maximum_left_lower_after": int(np.asarray(new)[:, 16:, :32].sum((1, 2)).max()),
    }


def main():
    """Compare every eligible exposure and save selected full-resolution OverRays."""
    pygame.font.init()
    config, photo = load_reference()
    renderer = ReferenceRenderer(config, photo)
    engine, *_ = start_worker()
    legacy = (engine.controller.display.patterns.sequences["white_9"].frames[20:] & 2) > 0
    engine.controller.close()
    metrics = {}
    for name, clip in CLIPS.items():
        frames = decode(name, clip)
        measured = np.load(OUT / f"{name}_observed.npz")
        quads, observed = measured["quad"], measured["white"]
        first, end = WINDOWS[name]
        window = observed[first:end]
        fitted = np.array([align_depths(frame) for frame in window])
        mixed = mixed_exposures(window)
        metrics[name] = {
            "all_poses_f1": float(f1(fitted, window)),
            "stable_poses_f1": float(f1(fitted[~mixed], window[~mixed])),
            "mixed_exposures": (np.flatnonzero(mixed) + first).tolist(),
            "pcm": run_recording(name, frames, quads, observed),
            "poses": [
                pose_comparison(
                    f"{name}_{index:03d}",
                    frames[index],
                    quads[index],
                    observed[index],
                    renderer,
                    config.center_roi,
                    legacy,
                )
                for index in POSES[name]
            ],
        }
        print(name, metrics[name], flush=True)
    attachment = to_rgb(pygame.image.load(OUT / "device_attached.png"))
    quad, _ = fit_grid(attachment, ((170, 132), (741, 150), (728, 419), (173, 417)))
    observed, _ = emitter_values(attachment, quad)
    metrics["attachment"] = pose_comparison(
        "device_attached", attachment, quad, observed, renderer, config.center_roi, legacy
    )
    app = to_rgb(pygame.image.load(OUT / "app_reported.png"))
    quad, _ = fit_grid(app, ((10, 11), (492, 11), (492, 252), (10, 252)))
    reported, _ = emitter_values(app, quad)
    metrics["app_attachment"] = {
        "left_lower": int(reported[LEFT_LOWER].sum()),
        "right_lower": int(reported[16:, 32:].sum()),
    }
    (OUT / "verification.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
