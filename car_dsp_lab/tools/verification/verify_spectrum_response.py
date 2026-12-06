"""Measure the eleven white bars against the audio in the December receiver recording."""

import argparse
import base64
import json
import subprocess
from pathlib import Path

import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from compare_circle_beams import panel, start_worker
from investigate_circle_beams_overlap import blit_image, decode
from prepare_dragon_x_reference import core_values, corrected, fit_grid
from review_dpx9000_revision import rendered_sites
from scipy.optimize import least_squares
from scipy.signal import correlate
from verify_dragon_x import to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx910 import Profile910
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_geometry import WHITE
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum

OUT = PROJECT_ROOT / "reports/reference_9000/spectrum_response_20261201"
VIDEO = Path.home() / "Videos" / "レコーディング 2026-12-01 190952.mp4"
FPS = 30


def camera_plane(frame):
    """Anchor the lattice to individual band and frequency-ruler dots in exposure 82."""
    landmarks = ((5, 27, 81, 233), (15, 27, 130, 240), (35, 27, 233, 254),
                 (55, 27, 341, 269), (57, 27, 352, 271), (6, 12, 95, 150),
                 (8, 12, 105, 151), (56, 24, 349, 252), (5, 31, 78, 255),
                 (41, 31, 263, 283), (61, 31, 372, 298))
    x, y, px, py = np.array(landmarks).T

    def residual(flat):
        gy, gx = coordinates(flat.reshape(4, 2), 64, 32)
        return np.r_[gx[y, x] - px, gy[y, x] - py]

    seed = (70, 82, 400, 125, 382, 298, 54, 248)
    initial = least_squares(residual, seed, loss="soft_l1").x.reshape(4, 2)
    return fit_grid(frame, initial, multistart=False)


def ruler_shift(green, reference, pos):
    """Track a printed frequency label; it shares the camera motion and stays lit."""
    y, x = pos
    height, width, radius = 18, 60, 34
    patch = reference[y:y + height, x:x + width]
    search = green[y-radius:y+height+radius, x-radius:x+width+radius]
    template = patch - patch.mean()
    ones = np.ones_like(template)
    power = correlate(search * search, ones, "valid") - correlate(search, ones, "valid") ** 2 / patch.size
    scores = correlate(search, template, "valid") / np.sqrt(np.maximum(1, power))
    dy, dx = np.unravel_index(scores.argmax(), scores.shape)
    return np.array([dx - radius, dy - radius])


def read_bars(frames, config):
    """Rectify camera movement and fit contiguous bars to their white optical cores."""
    quad, stats = camera_plane(frames[82])
    reference = frames[82, :, :, 1].astype(np.float32)
    basal = config.bar_grid_y1 - 1
    cols = np.array([config.band_column(i) + np.arange(4) for i in range(config.band_count)])
    shifts = []
    for frame in frames:
        green = frame[:, :, 1].astype(np.float32)
        a = ruler_shift(green, reference, (253, 70))
        b = ruler_shift(green, reference, (285, 305))
        shifts.append(a + (quad[:, :1] - 100) / 235 * (b - a))
    planes = np.repeat(quad[None], len(frames), axis=0)
    for sequence in (range(81, -1, -1), range(83, len(frames))):
        previous = 82
        for i in sequence:
            seed = planes[previous] + shifts[i] - shifts[previous]
            try:
                planes[i], _ = fit_grid(frames[i], seed, multistart=False)
            except ValueError:
                planes[i] = seed
            previous = i
    heights, positives, expected, true_pos = [], 0, 0, 0
    for frame, plane in zip(frames, planes, strict=True):
        _, _, values = core_values(frame, plane)
        r, g, blue = values.transpose(2, 0, 1)
        lit = WHITE & (g > 108) & (blue > 96) & (g > r * .73)
        counts = lit[basal - config.steps:basal, cols].sum(axis=2)[::-1]
        # Each row contains two white emitters. Fit every possible height including zero.
        gain = np.vstack((np.zeros(config.band_count), np.cumsum(counts - 1, axis=0)))
        height = gain.argmax(axis=0)
        predicted = np.arange(config.steps)[:, None] < height
        positives += counts.sum()
        expected += predicted.sum() * 2
        true_pos += (counts * predicted).sum()
        heights.append(height)
    stats["observed_bar_core_f1"] = float(2 * true_pos / (positives + expected))
    return np.array(heights), np.array(planes), stats


def render_bars(pcm, frames, speed):
    """Run the embedded receiver at 60 Hz with its actual 20 or 30 Hz PCM cadence."""
    from car_dsp_lab.models.spectrum_response import packet_period

    engine, packet, now, origin = start_worker(
        9, custom_9000=True, red_9000=2, white_9000=9, spectrum_response=speed)
    controller = engine.controller
    config = controller.config
    pictures = []
    heights = []
    next_pcm = packet_period(speed)
    try:
        for tick in range(1, 2 * frames + 1):
            seconds = tick / 60
            now[0] = origin + seconds
            if seconds + 1e-9 >= next_pcm:
                end = tick * 800
                block = pcm[max(0, end - config.fft_size):end]
                packet["pcm"] = base64.b64encode(block.tobytes()).decode()
                engine.apply(packet)
                next_pcm += packet_period(speed)
            controller.tick()
            if tick % 2:
                continue
            visual = controller.visual
            canvas = engine.renderer.canvas(controller.analyzer.heights, visual=visual)
            _, white = rendered_sites(canvas, config.center_roi)
            np.testing.assert_array_equal(white, visual.white != 0)
            cols = [config.band_column(i) for i in range(config.band_count)]
            heights.append([int(white[:, x:x + 4].sum() // 2) for x in cols])
            pictures.append(panel(canvas, config.center_roi, (384, 192)))
    finally:
        controller.close()
    return np.array(heights), pictures


def movement(heights):
    """Count per-band changes at native exposure times, including holds."""
    delta = np.diff(heights, axis=0).ravel()
    bins = np.r_[-np.inf, -5, -3, -1, 0, 1, 2, 4, 6, np.inf]
    histogram = np.histogram(delta, bins=bins)[0] / delta.size
    return {
        "rise_p90_rows": float(np.percentile(delta[delta > 0], 90)),
        "fall_p90_rows": float(np.percentile(-delta[delta < 0], 90)),
        "mean_absolute_rows": float(np.abs(delta).mean()),
        "changing_fraction": float(np.mean(delta != 0)),
        "distribution": histogram.tolist(),
    }


def compare_motion(hardware, app):
    """Separate speed-distribution overlap from exact-time illuminated bar agreement."""
    reference, measured = movement(hardware), movement(app)
    agreement = np.minimum(reference["distribution"], measured["distribution"]).sum()
    dot_f1 = 2 * np.minimum(hardware, app).sum() / (hardware.sum() + app.sum())
    return {**measured, "distribution_overlap": float(agreement), "same_clock_white_f1": float(dot_f1)}


def cut_response(config):
    """Replay a one-second 1 kHz tone followed by zero PCM; read the bar every camera frame."""
    sample_rate = config.sample_rate
    tone = .5 * np.sin(2 * np.pi * 1000 * np.arange(sample_rate) / sample_rate)
    pcm = np.r_[tone, np.zeros(sample_rate)]
    traces = {}
    for speed in (1, 4, 5):
        analyzer = ReferenceSpectrum(config, response=speed)
        heights = []
        for tick in range(1, 121):
            end = tick * sample_rate // 60
            target = analyzer.targets(pcm[max(0, end - config.fft_size):end])
            analyzer.follow(target, 1 / 60)
            if tick >= 60 and tick % 2 == 0:
                heights.append(int(analyzer.heights.max()))
        traces[str(speed)] = heights
    return traces


def save_comparison(out, video, frames, planes, legacy, standard):
    """Keep pictures on the input audio clock with a registered 50 percent overlay."""
    pygame.font.init()
    font = pygame.font.SysFont("meiryo", 17)
    size = (384, 192)
    sheet = pygame.Surface((768, 448))
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", "768x448", "-r", str(FPS), "-i", "pipe:0", "-i", str(video), "-map", "0:v:0",
           "-map", "1:a:0", "-t", str(len(frames) / FPS), "-c:v", "libx264", "-crf", "19",
           "-c:a", "aac", "-b:a", "128k", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
           str(out / "comparison.mp4")]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        with encoder.stdin as pipe:
            for i, (frame, plane, before, after) in enumerate(zip(frames, planes, legacy, standard, strict=True)):
                real = corrected(frame, plane, size)
                blend = ((real.astype(np.uint16) + after) // 2).astype(np.uint8)
                sheet.fill((12, 16, 20))
                for pos, title, rgb in (
                    ((0, 0), f"実機　{i / FPS:.2f} 秒", real), ((384, 0), "従来相当　速度 1", before),
                    ((0, 224), "今回の標準　速度 4", after), ((384, 224), "実機と標準の50%重ね合わせ", blend),
                ):
                    x, y = pos
                    sheet.blit(font.render(title, True, "white"), (x + 8, y + 3))
                    blit_image(sheet, rgb, (x, y + 30), size)
                if i == 82:
                    pygame.image.save(sheet, out / "overlay.png")
                pipe.write(to_rgb(sheet).tobytes())
        if encoder.wait():
            raise RuntimeError("白バー比較動画の書き出しに失敗しました。")


def main():
    """Read both streams of one clip and retain calibrated movement measurements."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, default=VIDEO)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    frames, pcm = decode(args.video, (492, 356))
    config, _ = load_reference()
    hardware, planes, stats = read_bars(frames, config)
    print("registration", stats, "frame 82", hardware[82], flush=True)
    old, old_pictures = render_bars(pcm, len(frames), 1)
    new, new_pictures = render_bars(pcm, len(frames), 4)
    save_comparison(args.out, args.video, frames, planes, old_pictures, new_pictures)
    np.savez_compressed(args.out / "bar_samples.npz", heights=hardware, legacy=old, standard=new, planes=planes)
    results = {"frames": len(frames), "camera": stats,
               "tone_cut_30fps": {"9000": cut_response(config), "910": cut_response(Profile910())}}
    for label, span in (("full", slice(None)), ("first_half", slice(0, 220)), ("second_half", slice(220, None))):
        results[label] = {"hardware": movement(hardware[span]), "legacy": compare_motion(hardware[span], old[span]),
                          "standard": compare_motion(hardware[span], new[span])}
    (args.out / "measurements.json").write_text(json.dumps(results, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main()
