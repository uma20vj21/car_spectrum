"""Read the supplied app recording and compare both runtimes with its original audio."""

import argparse
import base64
import json
import subprocess
from pathlib import Path

import numpy as np
import pygame
from investigate_circle_beams_overlap import blit_image, decode, draw_panel
from prepare_dragon_x_reference import core_values, corrected
from review_dpx9000_revision import rendered_sites
from verify_dragon_x import to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.models.spectrum_response import packet_period
from car_dsp_lab.processing.dpx9000_geometry import room_surfaces
from car_dsp_lab.processing.dpx9000_music import _SPEAKER_DISCS, _speaker_art
from car_dsp_lab.processing.dpx9000_spiders_net import SpidersNet
from car_dsp_lab.views.reference_view import ReferenceRenderer

VIDEO = Path.home() / "Videos" / "レコーディング 2026-12-05 093248.mp4"
OUT = PROJECT_ROOT / "reports/reference_9000/mode_sensitivity_20261205"
# First and last columns of dot cores are centred at x=145.1 and x=617.6.
PLANE = ((141.35, 7.65), (621.40, 7.65), (621.40, 245.30), (141.35, 245.30))
MODES = (
    ("Spider’s Net", 6, 0, slice(0, 179)),
    ("Dimension Room", 9, 284, slice(303, 501)),
    ("Dynamics", 11, 523, slice(545, 749)),
)
CASES = ((12, 4), (18, 5), (30, 5))
SIZE = (384, 192)


def replay(pcm, gain, speed):
    """Take Pygame pixels at 30 Hz from the regular embedded Windows display path."""
    from compare_circle_beams import start_worker

    engine, packet, clock, origin = start_worker(
        6, spectrum_gain_db=gain, spectrum_response=speed, beat_sync_9000=True
    )
    controller = engine.controller
    output = []
    next_packet = packet_period(speed)
    final_frame = MODES[-1][-1].stop
    try:
        for tick in range(1, final_frame * 2 + 1):
            now = tick / 60
            clock[0] = origin + now
            if now + 1e-9 >= next_packet:
                end = tick * 800
                packet["pcm"] = base64.b64encode(pcm[max(0, end - 4096):end].tobytes()).decode()
                choices = [mode for _, mode, start, _ in MODES if tick > start * 2]
                packet["display"]["analyzer_9000"] = choices[-1]
                engine.apply(packet)
                next_packet += packet_period(speed)
            controller.tick()
            if tick % 2:
                continue
            visual = controller.visual
            image = engine.renderer.canvas(controller.analyzer.heights, visual=visual)
            red, white = rendered_sites(image, controller.config.center_roi)
            np.testing.assert_array_equal(red, visual.red != 0)
            np.testing.assert_array_equal(white, visual.white != 0)
            output.append((red, white))
    finally:
        controller.close()
    return np.array(output)


def closest_poses(masks, templates):
    """Find the nearest lamp pattern, and measure its agreement with the sampled red or white."""
    lamps = masks.reshape(len(masks), -1).astype(np.float32)
    patterns = np.asarray(templates, dtype=np.float32).reshape(len(templates), -1)
    common = lamps @ patterns.T
    total = lamps.sum(axis=1, keepdims=True) + patterns.sum(axis=1)
    indices = (total - 2 * common).argmin(axis=1)
    points = np.arange(len(indices)), indices
    f1 = np.divide(2 * common[points], total[points], out=np.ones(len(indices)), where=total[points] > 0)
    return indices, float(f1.min())


def assess(frames):
    """Read the red sizes and white cone positions in the three settled mode intervals."""
    spider, room, dynamics = (frames[span] for _, _, _, span in MODES)
    fits = [
        closest_poses(spider[:, 0], SpidersNet().red_frames),
        closest_poses(room[:, 0], room_surfaces()),
        closest_poses(dynamics[:, 1], _speaker_art()),
        closest_poses(dynamics[:, 0], _SPEAKER_DISCS),
    ]
    thick, wall, white, circle = (fit[0] for fit in fits)
    return {
        "spider_red": {
            "frames": len(thick),
            "upper_three": int(np.count_nonzero(thick >= 5)),
            "thickest": int(np.count_nonzero(thick == 7)),
            "range": np.percentile(thick, [5, 50, 95]).tolist(),
            "transitions": int(np.count_nonzero(np.diff(thick))),
        },
        "room_red": {
            "frames": len(wall),
            "range": np.percentile(wall, [5, 50, 95]).tolist(),
            "transitions": int(np.count_nonzero(np.diff(wall))),
        },
        "dynamics_white": {
            "frames": len(white),
            "poses": np.bincount(white, minlength=3).tolist(),
            "transitions": int(np.count_nonzero(np.diff(white))),
        },
        "dynamics_red": {
            "frames": len(circle),
            "over_22": int(np.count_nonzero(circle >= 44)),
            "radius": np.percentile(circle * 0.5, [5, 50, 95, 100]).tolist(),
            "steps_over_one_dot": int(np.count_nonzero(abs(np.diff(circle)) >= 2)),
        },
        "minimum_pose_fit": [fit[1] for fit in fits],
    }


def write_comparison(video, out, frames, old, new):
    """Show the registered capture, both replays and a 50% overlay, using each section's audio."""
    pygame.font.init()
    font = pygame.font.SysFont("meiryo", 16)
    sheet = pygame.Surface((768, 448))
    config, photo = load_reference()
    renderer = ReferenceRenderer(config, photo)
    audio = ";".join(
        f"[1:a]atrim=start={span.start / 30:.9f}:end={span.stop / 30:.9f},"
        f"asetpts=PTS-STARTPTS[a{i}]"
        for i, (_, _, _, span) in enumerate(MODES)
    )
    audio += ";" + "".join(f"[a{i}]" for i in range(len(MODES))) + f"concat=n={len(MODES)}:v=0:a=1[a]"
    command = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "768x448", "-r", "30", "-i", "pipe:0", "-i", str(video), "-filter_complex", audio,
               "-map", "0:v:0", "-map", "[a]", "-c:v", "libx264", "-crf", "18",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(out / "comparison.mp4")]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        with encoder.stdin as pipe:
            for mode_index, (name, _, _, span) in enumerate(MODES):
                for i in range(span.start, span.stop):
                    source = corrected(frames[i], PLANE, (768, 384))
                    opt = pygame.surfarray.make_surface(source.transpose(1, 0, 2))
                    registered = to_rgb(pygame.transform.smoothscale(opt, SIZE))
                    before = draw_panel(renderer, config.center_roi, *old[i], SIZE)
                    after = draw_panel(renderer, config.center_roi, *new[i], SIZE)
                    overlay = ((registered.astype(np.uint16) + after) // 2).astype("u1")
                    sheet.fill((12, 16, 20))
                    for (x, y), title, rgb in (
                        ((0, 0), f"{name}　提供された録画 {i / 30:.2f} 秒", registered),
                        ((384, 0), "修正前　録画音声を入力", before),
                        ((0, 224), "修正後　同じ音声・感度＋18 dB・速度5", after),
                        ((384, 224), "提供された録画と修正後の50%重ね合わせ", overlay),
                    ):
                        sheet.blit(font.render(title, True, "white"), (x + 8, y + 3))
                        blit_image(sheet, rgb, (x, y + 29), SIZE)
                    if i == (76, 372, 639)[mode_index]:
                        pygame.image.save(sheet, out / f"overlay_{mode_index + 1}.png")
                    pipe.write(to_rgb(sheet).tobytes())
        if encoder.wait():
            raise RuntimeError("スペアナ比較動画の書き出しに失敗しました。")


def main():
    """Freeze the pre-change output once, then compare the corrected build."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, default=VIDEO)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--before", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    baseline = args.out / "before.npz"
    frames, pcm = decode(args.video, (752, 286))
    replays = {str(gain): replay(pcm, gain, speed) for gain, speed in CASES}
    if args.before:
        with baseline.open("xb") as previous:
            np.savez_compressed(previous, **replays)
        return
    observed = np.array([core_values(frame, PLANE)[:2] for frame in frames])
    summary = {"recording": assess(observed), "replay": {}}
    with np.load(baseline) as previous:
        for gain, speed in CASES:
            old, new = previous[str(gain)], replays[str(gain)]
            summary["replay"][gain] = {"response": speed, "before": assess(old), "after": assess(new)}
        write_comparison(args.video, args.out, frames, previous["18"], replays["18"])
    (args.out / "measurements.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main()
