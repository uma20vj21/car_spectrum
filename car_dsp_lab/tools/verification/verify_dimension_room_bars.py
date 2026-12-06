"""Compare Dimension Room lamp heights and Peak Hold through the real 9000MJ render path."""

import argparse
import base64
import json
import subprocess
from pathlib import Path

import numpy as np
import pygame
from compare_circle_beams import panel, start_worker
from investigate_circle_beams_overlap import blit_image, decode, draw_panel
from prepare_dragon_x_reference import core_values, corrected
from review_dpx9000_revision import rendered_sites
from verify_dragon_x import to_rgb
from verify_spectrum_response import compare_motion, render_bars

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.models.spectrum_response import packet_period
from car_dsp_lab.views.reference_view import ReferenceRenderer

VIDEO = Path.home() / "Videos" / "レコーディング 2026-12-02 190623.mp4"
OUT = PROJECT_ROOT / "reports/reference_9000/dimension_room_bars_20261202"
# Native screen capture. Row 27, column 5 is centred on (70, 218.5).
QUAD = ((28.94, 14.14), (510.86, 14.14), (510.86, 251.90), (28.94, 251.90))
ROOM = slice(0, 102)
PEAK = slice(642, 775)
SIZE = (384, 192)


def bar_heights(masks):
    """Each of the eleven bars has two white sites per row on its four-column strip."""
    return np.stack([masks[:, 2:28, x:x + 4].sum((1, 2)) // 2 for x in range(5, 56, 5)], axis=1)


def capture(pcm, *, speed=4, gain=8, frames=PEAK.stop, pictures_needed=True):
    """Replay the stereo samples on a 60 Hz display and the selected PCM publication clock."""
    engine, packet, clock, origin = start_worker(9, spectrum_gain_db=gain, spectrum_response=speed)
    ctrl = engine.controller
    white, red, pictures = [], [], []
    next_packet = packet_period(speed)
    try:
        for tick in range(1, 2 * frames + 1):
            clock[0] = origin + tick / 60
            if tick / 60 + 1e-9 >= next_packet:
                end = tick * 800
                block = pcm[max(0, end - 4096):end]
                packet["pcm"] = base64.b64encode(block.tobytes()).decode()
                if tick > 2 * ROOM.stop:
                    packet["display"]["analyzer_9000"] = 1  # Select Peak Hold while the menu is open.
                engine.apply(packet)
                next_packet += packet_period(speed)
            ctrl.tick()
            if tick % 2:
                continue
            visual = ctrl.visual
            if tick <= 2 * ROOM.stop or tick > 2 * PEAK.start:
                canvas = engine.renderer.canvas(ctrl.analyzer.heights, visual=visual)
                r, w = rendered_sites(canvas, ctrl.config.center_roi)
                np.testing.assert_array_equal(w, visual.white != 0)
                if pictures_needed and tick <= 2 * ROOM.stop:
                    pictures.append(panel(canvas, ctrl.config.center_roi, SIZE))
            else:
                r, w = visual.red != 0, visual.white != 0
            white.append(w)
            red.append(r)
    finally:
        ctrl.close()
    return np.array(white), np.array(red), np.array(pictures)


def transitions(heights):
    """Count a lit band collapsing to at most two rows and relighting within 100 ms."""
    dips = 0
    for band in heights.T:
        for i in range(1, len(band) - 3):
            if band[i-1] >= 6 and band[i] <= 2 and band[i+1:i+4].max() >= 6:
                dips += 1
    return {"near_black_and_back": dips, "largest_one_frame_drop": int((-np.diff(heights, axis=0)).max())}


def cut_and_resume(speed):
    """Read rendered white rows after a complete cutoff, and after an interrupted descent."""
    sample = np.arange(2 * 48000)
    tone = .5 * np.sin(2 * np.pi * 1000 * sample / 48000)
    tone[48000:64800] = 0
    tone[76800:81600] = 0
    pcm = np.repeat(tone.astype("<f4")[:, None], 2, axis=1)
    white, _, _ = capture(pcm, gain=0, speed=speed, frames=60, pictures_needed=False)
    heights = bar_heights(white).max(axis=1)
    decay = heights[29:40]
    return {"heights_from_cut": decay.tolist(), "ms_to_unlit": round(int(np.where(decay == 0)[0][0]) * 1000 / 30),
            "brief_gap_and_restart": heights[47:56].tolist()}


def comparison(out, frames, before, after):
    """Compare the captured app, identical audio replays, and a registered 50 percent overlay."""
    pygame.font.init()
    font = pygame.font.SysFont("meiryo", 16)
    sheet = pygame.Surface((768, 448))
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", "768x448", "-r", "30", "-i", "pipe:0", "-i", str(VIDEO), "-map", "0:v:0",
           "-map", "1:a:0", "-t", str(len(frames) / 30), "-c:v", "libx264", "-crf", "18",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(out / "comparison.mp4")]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as ff:
        with ff.stdin as pipe:
            for i, (source, old, new) in enumerate(zip(frames, before, after, strict=True)):
                optical = corrected(source, QUAD, (768, 384))
                ref = pygame.surfarray.make_surface(optical.transpose(1, 0, 2))
                opt = to_rgb(pygame.transform.smoothscale(ref, SIZE))
                blend = ((opt.astype(np.uint16) + new) // 2).astype("u1")
                sheet.fill((12, 16, 20))
                for pos, title, img in (((0, 0), f"提供されたアプリ録画　{i / 30:.2f}秒", opt),
                                       ((384, 0), "修正前　録画音声を入力", old),
                                       ((0, 224), "修正後　同じ音声・ゲイン・速度", new),
                                       ((384, 224), "提供された録画と修正後の50%重ね合わせ", blend)):
                    x, y = pos
                    sheet.blit(font.render(title, True, "white"), (x + 8, y + 3))
                    blit_image(sheet, img, (x, y + 30), SIZE)
                if i == 17:
                    pygame.image.save(sheet, out / "overlay.png")
                pipe.write(to_rgb(sheet).tobytes())
        if ff.wait():
            raise RuntimeError("比較動画の書き出しに失敗しました。")


def main():
    """Retain an immutable pre-change sample first, and compare after the application change."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    baseline_path = OUT / "before.npz"
    frames, pcm = decode(VIDEO, (526, 282))
    white, red, bars = capture(pcm, pictures_needed=not args.before)
    device_video = VIDEO.with_name("レコーディング 2026-12-01 190952.mp4")
    audio = subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-i", str(device_video),
                                     "-vn", "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1"])
    device_pcm = np.frombuffer(audio, "<f4").reshape(-1, 2)
    projection = PROJECT_ROOT / "reports/reference_9000/spectrum_response_20261201/bar_samples.npz"
    with np.load(projection) as physical:
        device_heights = physical["heights"]
    reference, _ = render_bars(device_pcm, len(device_heights), 4)
    if args.before:
        with baseline_path.open("xb") as baseline:
            np.savez_compressed(baseline, white=white, red=red, device_heights=reference)
        return
    with np.load(baseline_path) as base:
        old_white, old_red, device_before = base["white"], base["red"], base["device_heights"]
    observed = bar_heights(np.array([core_values(frame, QUAD)[1] for frame in frames[ROOM]]))
    old, new = bar_heights(old_white[ROOM]), bar_heights(white[ROOM])
    summary = {"captured_app": transitions(observed), "before": transitions(old), "after": transitions(new),
               "peak_frames": PEAK.stop - PEAK.start,
               "peak_changed_pixels": int((white[PEAK] != old_white[PEAK]).sum()
                                          + (red[PEAK] != old_red[PEAK]).sum()),
               "room_red_changed_pixels": int((red[ROOM] != old_red[ROOM]).sum()),
               "app_recording_white_f1": {label: float(2 * np.minimum(h, observed).sum() / (h + observed).sum())
                                          for label, h in (("before", old), ("after", new))},
               "cut_and_resume": {str(speed): cut_and_resume(speed) for speed in (4, 5)},
               "device_before": compare_motion(device_heights, device_before),
               "device_after": compare_motion(device_heights, reference)}
    np.savez_compressed(OUT / "heights.npz", observed=observed, before=old, after=new)
    (OUT / "measurements.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
    config, photo = load_reference()
    renderer = ReferenceRenderer(config, photo)
    before = [draw_panel(renderer, config.center_roi, r, w, SIZE) for r, w in
              zip(old_red[ROOM], old_white[ROOM], strict=True)]
    comparison(OUT, frames[ROOM], before, bars)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
