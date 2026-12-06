"""Reproduce narrow Dragon dips from real PCM without repairing source images."""

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from prepare_dragon_x_reference import corrected
from verify_dragon_realtime import aggregate_scores, compare, embedded_check
from verify_dragon_x import ReferenceRenderer, panels, to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_dragon import DragonFlow
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum

OUT = PROJECT_ROOT / "reports/reference_9000/dragon_white_dots_20261117"
SOURCE = Path("C:/Users/34gtr/Videos/レコーディング 2026-11-17 211016.mp4")
PREVIOUS = PROJECT_ROOT / "reports/reference_9000/dragon_realtime_20261117"


def decode_audio():
    """Read the provided recording in memory; do not play or store its audio."""
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(SOURCE), "-vn", "-ar", "48000",
        "-ac", "2", "-f", "f32le", "-",
    ])
    return np.frombuffer(raw, "<f4").reshape(-1, 2)


def band_weights(config, width):
    """Prototype overlapping frequency responses; width is amplitude FWHM/octave."""
    frequencies = np.fft.rfftfreq(config.fft_size, 1 / config.sample_rate)[1:]
    centres = np.geomspace(config.freq_min, config.freq_max, 64)
    distance = np.log2(frequencies[None, :] / centres[:, None])
    sigma = width / (2 * np.sqrt(2 * np.log(2)))
    return np.exp(-.5 * (distance / sigma) ** 2)


def current_amplitudes(pcm, config):
    """Compute the existing stereo-power Hann spectrum for the prototype only."""
    frame = np.zeros((config.fft_size, 2))
    count = min(len(pcm), config.fft_size)
    if count:
        frame[-count:] = pcm[-count:]
    window = np.hanning(config.fft_size)
    channels = np.abs(np.fft.rfft(frame * window[:, None], axis=0)) * 2 / window.sum()
    return np.sqrt(np.mean(channels ** 2, axis=1))


def heights(values):
    """Use the real renderer's height quantisation for an analysis comparison."""
    return np.rint(33 - 28 * np.clip(values, 0, 1) ** .85).astype(int)


def metrics(edge):
    """Count one-column downward excursions, including ones below the glass."""
    jumps = np.abs(np.diff(edge, axis=-1))
    dips = edge[..., 1:-1] - np.maximum(edge[..., :-2], edge[..., 2:]) >= 5
    return {"frames": len(edge), "deep_single_column_dips": int(dips.sum()),
            "adjacent_jump_mean_rows": float(jumps.mean()),
            "adjacent_jump_p95_rows": float(np.percentile(jumps, 95)),
            "adjacent_jumps_over_6_rows": int((jumps > 6).sum())}


def previous_analyzer(config):
    """Load the frozen pre-change analysis to check other modes independently."""
    path = PROJECT_ROOT / "backups/dragon_white_dots_before_20261117/reference_spectrum.py"
    spec = importlib.util.spec_from_file_location("dragon_previous_spectrum", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ReferenceSpectrum(config)


def preview(surfaces, frames, source, renderer, config):
    """Show the real source and both app renderings using the same recorded PCM."""
    asset = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/dragon_columns.json"
    layout = json.loads(asset.read_text(encoding="utf-8"))
    width, height = 1440, 270
    decoder = subprocess.Popen([
        "ffmpeg", "-v", "error", "-i", str(SOURCE), "-frames:v", "263", "-vf",
        "format=rgb24,crop=620:330:470:280:exact=1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], stdout=subprocess.PIPE)
    encoder = subprocess.Popen([
        "ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{width}x{height}", "-r", "30", "-i", "-", "-ss", str(frames[0] / 30),
        "-i", str(SOURCE), "-map", "0:v:0", "-map", "1:a:0", "-t", str(len(frames) / 30),
        "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "128k", "-movflags", "+faststart", str(OUT / "reference_and_test_input.mp4"),
    ], stdin=subprocess.PIPE)
    font = pygame.font.SysFont("meiryo", 16)
    timeline = pygame.Surface((1440, 4 * height))
    card = 0
    try:
        for index in range(263):
            raw = decoder.stdout.read(620 * 330 * 3)
            if len(raw) != 620 * 330 * 3:
                raise RuntimeError("Incomplete original video frame")
            if index < frames[0]:
                continue
            position = index - frames[0]
            rgb = np.frombuffer(raw, np.uint8).reshape(330, 620, 3)
            image = corrected(rgb, source["quad"][index] - [470, 280], (480, 240))
            images = [pygame.surfarray.make_surface(image.transpose(1, 0, 2))]
            span, period = layout["span"], layout["period_columns"]
            phase = (layout["source"]["template_origin"] + span - 1 +
                     np.floor(index / 30 * layout["speed_columns_s"] + 1e-8)) % period
            for key in ("before", "after"):
                flow = DragonFlow()
                flow.level = surfaces[key][position]
                flow.white_visible = bool(flow.level.max() > .01)
                flow.heads = [phase] + ([phase + period] if phase + period < 64 + span - 1 else [])
                visual = Visual9000(Info9000("text", "Dragon"), flow.render(1), flow.render(2))
                canvas = renderer.canvas([0] * 11, visual=visual)
                images.append(pygame.transform.smoothscale(canvas.subsurface(config.center_roi), (480, 240)))
            panel = pygame.Surface((width, height))
            panel.fill("black")
            labels = [f"実機・形状資料 {index / 30:.3f}s", "修正前・共通の試験音声", "修正後・共通の試験音声"]
            for column, (image, label_) in enumerate(zip(images, labels)):
                panel.blit(font.render(label_, True, "white"), (column * 480 + 4, 2))
                panel.blit(image, (column * 480, 30))
            encoder.stdin.write(to_rgb(panel).tobytes())
            if index in (36, 58, 121, 217):
                timeline.blit(panel, (0, card * height))
                card += 1
        encoder.stdin.close()
        if decoder.wait() or encoder.wait():
            raise RuntimeError("Comparison video encoding failed")
    finally:
        if decoder.poll() is None:
            decoder.terminate()
            decoder.wait()
        if encoder.poll() is None:
            encoder.terminate()
            encoder.wait()
    pygame.image.save(timeline, OUT / "reference_and_test_input.png")
    pygame.image.save(timeline.subsurface((480, 0, 960, 4 * height)), OUT / "before_after_timeline.png")
    subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(OUT / "reference_and_test_input.mp4"),
        "-vf", "crop=960:270:480:0", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart", str(OUT / "before_after_preview.mp4"),
    ], check=True)


def main():
    """Keep real-source measurements separate from prototype app drawings."""
    OUT.mkdir(parents=True, exist_ok=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", action="store_true")
    parser.add_argument("--geometry", action="store_true")
    args = parser.parse_args()
    pygame.font.init()
    config, photo = load_reference()
    renderer = ReferenceRenderer(config, photo)
    analysis = ReferenceSpectrum(config)
    previous = previous_analyzer(config)
    audio = decode_audio() * 10 ** (12 / 20)
    widths = (1 / 6, 1 / 3, 1 / 2)
    weights = {str(width): band_weights(config, width) for width in widths}
    surfaces = {"before": [], "after": []} | {key: [] for key in weights}
    other_modes_identical = True
    frames = list(range(3, 263))
    for index in frames:
        end = round(index / 30 * 48000)
        pcm = audio[max(0, end - config.fft_size):end]
        target = analysis.targets(pcm)
        old_target = previous.targets(pcm)
        analysis.follow(target, 1 / 30)
        previous.follow(old_target, 1 / 30)
        other_modes_identical &= all(np.array_equal(a, b) for a, b in (
            (target, old_target), (analysis.surface_target, previous.surface_target),
            (analysis.atlas_target, previous.atlas_target), (analysis.heights, previous.heights),
            (analysis.surface, previous.surface)))
        surfaces["before"].append(analysis.surface_target.copy())
        surfaces["after"].append(analysis.dragon_target.copy())
        amplitude = current_amplitudes(pcm, config)[1:]
        for key, response in weights.items():
            level = (response * amplitude).max(axis=1)
            surfaces[key].append(np.clip((20 * np.log10(np.maximum(level, 1e-12)) + 60) / 60, 0, 1))
    surfaces = {key: np.asarray(value) for key, value in surfaces.items()}
    results = {key: metrics(heights(value)) for key, value in surfaces.items()}
    source = np.load(PREVIOUS / "observed.npz")
    measured = np.full((len(frames), 64), np.nan)
    for row, index in enumerate(frames):
        for col in range(64):
            seen = np.flatnonzero(source["white"][index, :31, col])
            if len(seen):
                measured[row, col] = seen.min() - (len(seen) == 1)
    triples = np.isfinite(measured[:, :-2]) & np.isfinite(measured[:, 1:-1]) & np.isfinite(measured[:, 2:])
    measured_dips = measured[:, 1:-1] - np.maximum(measured[:, :-2], measured[:, 2:]) >= 5
    results["source_measured_triplets"] = {"valid_triplets": int(triples.sum()),
                                            "deep_dips": int((measured_dips & triples).sum()),
                                            "unknown_columns": "Not filled or treated as a low band"}
    worst = np.argsort((heights(surfaces["before"])[..., 1:-1] - np.maximum(
        heights(surfaces["before"])[..., :-2], heights(surfaces["before"])[..., 2:])).max(axis=1))[-4:]
    for position in worst:
        index = frames[position]
        images = []
        for key in ("before", str(1 / 6), str(1 / 3), str(1 / 2)):
            flow = DragonFlow()
            flow.level = surfaces[key][position]
            flow.white_visible = True
            flow.heads = [60.]
            visual = Visual9000(Info9000("text", "Dragon"), flow.render(1), flow.render(2))
            canvas = renderer.canvas([0] * 11, visual=visual)
            images.append(to_rgb(pygame.transform.smoothscale(canvas.subsurface(config.center_roi), (1280, 640))))
        panels(OUT / f"bandwidth_{index:03d}.png", images,
               [f"現行 {index / 30:.3f}s", "帯域幅 1/6oct候補", "帯域幅 1/3oct候補", "帯域幅 1/2oct候補"], width=480)
    np.savez_compressed(OUT / "pcm_frequency_candidates.npz", frames=frames, **surfaces)
    if args.video:
        preview(surfaces, frames, source, renderer, config)
    results["integration"] = {"other_modes_bit_identical": bool(other_modes_identical),
                               "production_matches_prototype": bool(np.allclose(
                                   surfaces["after"], surfaces[str(1 / 3)], atol=1e-14, rtol=0))}
    if not all(results["integration"].values()):
        raise AssertionError("The app differs from the tested candidate or changes another mode")
    results["embedded_pcm_path"] = embedded_check(OUT)
    if args.geometry:
        geometry_out = OUT / "geometry_overlays"
        geometry_out.mkdir(exist_ok=True)
        geometry = compare(renderer, config, output=geometry_out)
        normal = [item for item in geometry if item["source_state"] == "dragon"]
        results["geometry_only"] = {"scores": aggregate_scores(normal),
                                     "scope": "Camera-annotated heights; render geometry only, not frequency response"}
    results["scope"] = {"source": str(SOURCE), "range_s": [.1, 8.7666667],
                         "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                         "gain_db": 12, "audio_output": False, "source_images_completed": False,
                         "audio_identity": "Recorded AAC used as common test input; equality to head-unit input unverified",
                         "limits": "Shape statistics only; not identification of the factory filter bank"}
    (OUT / "bandwidth_review.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results))


if __name__ == "__main__":
    main()
