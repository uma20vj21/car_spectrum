"""Replay the recorded sound in the Windows renderer and compare the red bands at 30 Hz."""

import argparse
import base64
import json
import subprocess
from pathlib import Path

import numpy as np
import pygame
from compare_circle_beams import panel, start_worker
from investigate_circle_beams_overlap import blit_image, draw_panel
from prepare_dragon_x_reference import corrected
from review_dpx9000_revision import rendered_sites
from verify_dragon_x import to_rgb
from verify_spiders_net_bands import fixed_width_spider, measure, widths

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.spectrum_response import packet_period
from car_dsp_lab.processing.dpx9000_geometry import WHITE

ROOT = PROJECT_ROOT / "reports/reference_9000"
CAMERA = ROOT / "ripple_spiders_audio_20261125/spiders_audio_comparison.mp4"
PREROLL = ROOT / "spiders_net_20261124/comparison.mp4"
SCREENSHOT_SHEET = ROOT / "spiders_net_fixed_bands_20261205/overlay.png"
COUNT = 236
ENTRY_FRAMES = 38  # The audio archive begins at the end of the common wipe.
FIRST_FRAME = 146  # First regular frame in the original 30 Hz recording.
SIZE = (448, 224)


def recording():
    """Read the corrected camera panel and the same audio with its entrance pre-roll."""
    video = subprocess.check_output([
        "ffmpeg", "-v", "error", "-nostdin", "-i", str(CAMERA), "-map", "0:v:0",
        "-vf", "crop=448:224:0:30", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ])
    camera = np.frombuffer(video, np.uint8).reshape(COUNT, SIZE[1], SIZE[0], 3)
    audio = subprocess.check_output([
        "ffmpeg", "-v", "error", "-nostdin", "-i", str(PREROLL), "-map", "0:a:0",
        "-ar", "48000", "-ac", "2", "-f", "f32le", "pipe:1",
    ])
    pcm = np.frombuffer(audio, "<f4").reshape(-1, 2)
    if len(pcm) < (ENTRY_FRAMES + COUNT - 1) * 1600:
        raise ValueError("比較区間の末尾までの録画音声がありません。")
    return camera, pcm


def cores(rgb):
    """Read the central three pixels of each registered dot, excluding broad glow."""
    height, width = rgb.shape[:2]
    pitch = width // 64
    if (height, width) != (32 * pitch, 64 * pitch):
        raise ValueError("64列・32行に正面補正した比較画像が必要です。")
    start = (pitch - 2) // 2
    center = slice(start, start + 3)
    cells = rgb.reshape(32, pitch, 64, pitch, 3)[:, center, :, center]
    r, g, b = cells.mean(axis=(1, 3)).transpose(2, 0, 1)
    return (r > 150) & (r - g > 27) & (r - b > 45) & ~WHITE, (g > 110) & (b > 105) & (g > .8 * r) & WHITE


def replay(pcm, gain, speed, *, previous):
    """Select the named analyzer normally and capture the real Pygame pixels on the source clock."""
    engine, packet, clock, origin = start_worker(5, spectrum_gain_db=gain, spectrum_response=speed,
                                                 beat_sync_9000=True)
    controller = engine.controller
    reds, images = [], []
    try:
        if previous:
            controller.display.patterns.spiders = fixed_width_spider()
        packet["display"]["analyzer_9000"] = 6
        engine.apply(packet)
        wipe = round(controller.display.patterns.sequences["colour_wipe"].duration * 60)
        first = wipe + 2 * ENTRY_FRAMES
        next_packet = 0.0
        for tick in range(first + 2 * (COUNT - 1) + 1):
            elapsed = tick / 60
            clock[0] = origin + elapsed
            if elapsed + 1e-9 >= next_packet:
                end = max(0, tick - wipe) * 800
                packet["pcm"] = base64.b64encode(pcm[max(0, end - 4096):end].tobytes()).decode()
                engine.apply(packet)
                next_packet += packet_period(speed)
            controller.tick()
            if tick < first or (tick - first) % 2:
                continue
            if controller.visual.effect:
                raise ValueError(f"通常表示の比較中に切替演出を検出しました。 {controller.visual.effect}")
            canvas = engine.renderer.canvas(controller.analyzer.heights, visual=controller.visual)
            roi = controller.config.center_roi
            red, _ = rendered_sites(canvas, roi)
            np.testing.assert_array_equal(red, controller.visual.red != 0)
            reds.append(red)
            images.append(panel(canvas, roi, SIZE))
        poses = np.asarray(controller.display.patterns.spiders.red_frames, dtype=bool)
        return np.asarray(reds), images, poses
    finally:
        controller.close()


def f1(actual, expected):
    """Score both missed and extra red emitters across a complete interval."""
    return float(2 * np.count_nonzero(actual & expected) / max(1, actual.sum() + expected.sum()))


def top_depth(mask):
    """Count lit rows in the middle of the upper bar, away from its bevels."""
    return int(np.count_nonzero(mask[:16, 24:40].sum(axis=1) >= 4))


def touches_edges(mask):
    """Check the known outer rays on all four sides independently."""
    return all((mask[0, 24:40].any(), mask[30, 24:40].any(), mask[11:21, 1].any(), mask[11:21, 63].any()))


def motion_metrics(red, observed, reference_depths):
    """Keep same-time red agreement separate from the depth and travel measurements."""
    depths = np.array([top_depth(frame) for frame in red])
    varying = depths.std() > 0 and reference_depths.std() > 0
    visible = red.any(axis=(1, 2))
    steps = np.abs(np.diff(depths))[visible[1:] & visible[:-1]]
    return {
        "same_time_red_f1": f1(red, observed),
        "last_118_red_f1": f1(red[118:], observed[118:]),
        "width_correlation": float(np.corrcoef(depths, reference_depths)[0, 1]) if varying else None,
        "within_one_row_frames": int(np.count_nonzero(abs(depths - reference_depths) <= 1)),
        "visible_frames": int(visible.sum()),
        "four_edges_attached_frames": sum(touches_edges(frame) for frame in red),
        "largest_step_rows": int(steps.max(initial=0)),
        "maximum_width_frames": int(np.count_nonzero(depths == 9)),
        "top_depth_by_frame": depths.tolist(),
    }


def screenshot_check(out, screenshot, mask):
    """Compare the five-row pose to screenshot 2, even after the clipboard file expires."""
    from car_dsp_lab.models.reference_config import load_reference
    from car_dsp_lab.views.reference_view import ReferenceRenderer

    if screenshot:
        rgb, quad, red, white, _ = measure(screenshot, 10.0, 8.6)
        reference = corrected(rgb, quad, (384, 192))
    else:
        source = pygame.image.load(SCREENSHOT_SHEET).subsurface((384, 28, 384, 192))
        reference = to_rgb(source)
        red, white = cores(reference)
    cfg, photo = load_reference()
    app = draw_panel(ReferenceRenderer(cfg, photo), cfg.center_roi, mask, white, (384, 192))
    blend = ((reference.astype(np.uint16) + app) // 2).astype(np.uint8)
    sheet = pygame.Surface((1152, 222))
    font = pygame.font.SysFont("meiryo", 16)
    for i, (label, picture) in enumerate(zip(
            ("画像2", "修正後　上下5行・左右8列の段", "赤帯の50%重ね合わせ"), (reference, app, blend), strict=True)):
        sheet.blit(font.render(label, True, "white"), (i * 384 + 6, 3))
        blit_image(sheet, picture, (i * 384, 30), (384, 192))
    pygame.image.save(sheet, out / "width_reference.png")
    return {"reference_widths": widths(red), "rendered_widths": widths(mask),
            "reference_red_dots": int(red.sum()), "rendered_red_dots": int(mask.sum()), "red_f1": f1(mask, red)}


def save_video(out, camera, old, new, gain, speed):
    """Keep optical footage, both replays, and their overlay synchronized to recorded sound."""
    sheet = pygame.Surface((896, 508))
    font = pygame.font.SysFont("meiryo", 17)
    command = [
        "ffmpeg", "-v", "error", "-nostdin", "-n", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", "896x508", "-r", "30", "-i", "pipe:0", "-i", str(CAMERA),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-crf", "18",
        "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(out / "comparison.mp4"),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        with encoder.stdin as pipe:
            for i, (photo, before, after) in enumerate(zip(camera, old, new, strict=True)):
                blend = ((photo.astype(np.uint16) + after) // 2).astype(np.uint8)
                sheet.fill((11, 16, 20))
                for (x, y), label, img in (
                    ((0, 0), f"実機　{(FIRST_FRAME + i) / 30:.2f} 秒", photo),
                    ((448, 0), "修正前　同じ録画音声", before),
                    ((0, 254), f"修正後　感度 {gain:+d} dB・追従速度 {speed}", after),
                    ((448, 254), "実機と修正後　50%重ね合わせ", blend),
                ):
                    sheet.blit(font.render(label, True, "white"), (x + 8, y + 3))
                    blit_image(sheet, img, (x, y + 30), SIZE)
                pipe.write(to_rgb(sheet).tobytes())
        if encoder.wait():
            raise RuntimeError("比較動画を書き出せませんでした。")


def main():
    """Write the evidence before returning the outcome of the requested checks."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--gain", type=int, default=14, choices=range(-12, 31))
    parser.add_argument("--speed", type=int, default=4, choices=range(1, 6))
    parser.add_argument("--screenshot", type=Path, help="original second screenshot, if available")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    pygame.font.init()
    camera, pcm = recording()
    observed = np.array([cores(image)[0] for image in camera])
    depths = np.array([top_depth(mask) for mask in observed])
    old, before_images, _ = replay(pcm, args.gain, args.speed, previous=True)
    new, after_images, poses = replay(pcm, args.gain, args.speed, previous=False)
    before = motion_metrics(old, observed, depths)
    after = motion_metrics(new, observed, depths)
    screenshot = screenshot_check(args.out, args.screenshot, poses[3])
    dimensions = [widths(mask) for mask in poses]
    expected = [[h, h, h + 3, h + 3] for h in range(2, 10)]
    # Choose the ideal pose by the *camera* cross-section for the shape-only score.
    # The audio score above always uses the live pose at the original timestamp.
    ideal = poses[np.clip(depths - 2, 0, 7)]
    checks = {
        "eight_anchored_sizes": dimensions == expected and all(touches_edges(mask) for mask in poses),
        "reference_has_all_eight_sizes": np.unique(depths).tolist() == list(range(2, 10)),
        "screenshot_two": screenshot["reference_widths"] == screenshot["rendered_widths"] == expected[3]
                          and screenshot["red_f1"] >= .90,
        "camera_pose_shapes": f1(ideal, observed) >= .90,
        "lit_bands_touch_all_edges": after["four_edges_attached_frames"] == after["visible_frames"],
        "continuous_travel": after["largest_step_rows"] <= 2,
    }
    if (args.gain, args.speed) == (14, 4):
        checks["recorded_sound_red_f1_at_least_90_percent"] = after["same_time_red_f1"] >= .90
        checks["recorded_passage_visible"] = after["visible_frames"] == COUNT
        checks["recorded_width_changes"] = len(set(after["top_depth_by_frame"])) >= 4
    result = {"gain_db": args.gain, "response": args.speed, "frames": COUNT,
              "first_camera_frame": FIRST_FRAME, "frames_per_second": 30, "checks": checks,
              "hardware_top_depth_by_frame": depths.tolist(), "before": before, "after": after,
              "same_width_geometry_f1": f1(ideal, observed), "eight_widths": dimensions,
              "screenshot_two": screenshot}
    (args.out / "measurements.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    save_video(args.out, camera, before_images, after_images, args.gain, args.speed)
    print(f"同時刻の赤ドット一致度　修正前 {before['same_time_red_f1']:.1%}　修正後 {after['same_time_red_f1']:.1%}")
    for name, passed in checks.items():
        print("PASS" if passed else "FAIL", name)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
