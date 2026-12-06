"""Reproduce the historical fixed-width comparison with its archived player."""

import argparse
import base64
import json
import subprocess
from importlib.util import module_from_spec
from pathlib import Path
from zipimport import zipimporter

import numpy as np
import pygame
from compare_circle_beams import panel, start_worker
from investigate_circle_beams_overlap import blit_image, draw_panel
from prepare_dragon_x_reference import core_values, corrected, fit_grid
from review_dpx9000_revision import rendered_sites
from verify_dragon_x import to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT

OUT = PROJECT_ROOT / "reports/reference_9000/spiders_net_fixed_bands_20261205"
SIZE = (384, 192)


def fixed_width_spider():
    """Load the pre-correction player for before/after runs on identical PCM."""
    archive = PROJECT_ROOT / "backups/spiders_net_hardware_motion_before_20261205.zip"
    loader = zipimporter(str(archive / "src/car_dsp_lab/processing"))
    spec = loader.find_spec("dpx9000_spiders_net")
    module = module_from_spec(spec)
    loader.exec_module(module)

    class PreviousSpidersNet(module.SpidersNet):
        """Pass the original five bands to the archived player."""

        def advance(self, levels, dt, *, bass_detail=None):
            """Accept the additional bass measurement used by the current caller."""
            super().advance(levels, dt)

    return PreviousSpidersNet()


def measure(path, x, y):
    """Find the centres of the two interleaved dot lattices and read the lit cores."""
    rgb = to_rgb(pygame.image.load(path))
    seed = ((x, y), (x + 480, y), (x + 480, y + 237.5), (x, y + 237.5))
    quad, info = fit_grid(rgb, seed)
    red, white, _ = core_values(rgb, quad)
    return rgb, quad, red, white, info


def widths(mask):
    """Read the four band cross sections away from the diagonal corner cuts."""
    vertical = mask[:, 28:36].any(axis=1)
    horizontal = mask[12:20, :].any(axis=0)
    return [int(part.sum()) for part in (*np.split(vertical, 2), *np.split(horizontal, 2))]


def replay():
    """Draw both short bass hits followed by silence with the embedded Windows engine."""
    sample = np.arange(4 * 48000) / 48000
    gain = np.interp(sample, [0, .55, .58, .72, .80, 1.55, 1.57, 1.72, 1.84, 4],
                     [0, 0, .010, .010, 0, 0, .23, .23, 0, 0])
    mono = gain * np.sin(2 * np.pi * 100 * sample)
    pcm = np.repeat(mono.astype("<f4")[:, None], 2, axis=1)
    engine, packet, now, origin = start_worker(6, spectrum_gain_db=12, spectrum_response=5)
    controller = engine.controller
    controller.display.patterns.spiders = fixed_width_spider()
    positions, images = [], []
    try:
        for tick in range(1, 241):
            end = tick * 800
            now[0] = origin + tick / 60
            packet["pcm"] = base64.b64encode(pcm[max(0, end - 4096):end].tobytes()).decode()
            engine.apply(packet)
            controller.tick()
            if tick % 2:
                continue
            roi = controller.config.center_roi
            surface = engine.renderer.canvas(controller.analyzer.heights, visual=controller.visual)
            red, _ = rendered_sites(surface, roi)
            position = None
            if red.any():
                assert widths(red) == [5, 5, 8, 8]
                position = int(np.flatnonzero(red[12:20, :32].any(axis=0))[0]) - 1
            positions.append(position)
            images.append(panel(surface, roi, SIZE))
        return positions, images, pcm
    finally:
        controller.close()


def compare(out, first, second):
    """Overlay the second image and the actual resting red band draw at the same dot positions."""
    rgb, quad, red, white, info = second
    engine, _, _, _ = start_worker(6)
    try:
        spider = fixed_width_spider()
        fixed = spider.red_at(0).astype(bool)
        np.testing.assert_array_equal(fixed, red)
        rendered = draw_panel(engine.renderer, engine.controller.config.center_roi, fixed, white, SIZE)
        assert all(widths(mask) == [5, 5, 8, 8] for mask in spider.red_frames)
    finally:
        engine.controller.close()
    first_rgb, first_quad, first_red, *_ = first
    second_view = corrected(rgb, quad, SIZE)
    overlay = ((second_view.astype(np.uint16) + rendered) // 2).astype("u1")
    sheet = pygame.Surface((768, 446))
    sheet.fill((12, 16, 20))
    font = pygame.font.SysFont("meiryo", 16)
    for (x, y), label, img in (
        ((0, 0), "画像1　上下6行・左右9列", corrected(first_rgb, first_quad, SIZE)),
        ((384, 0), "画像2　上下5行・左右8列", second_view),
        ((0, 224), "修正後の赤帯　音が収まった位置", rendered),
        ((384, 224), "画像2と修正後を50％で重ね合わせ", overlay),
    ):
        sheet.blit(font.render(label, True, "white"), (x + 9, y + 2))
        blit_image(sheet, img, (x, y + 28), SIZE)
    pygame.image.save(sheet, out / "overlay.png")
    return {"screenshot_one_widths": widths(first_red), "screenshot_two_widths": widths(red),
            "matched_red_dots": int(red.sum()), "screenshot_two_registration": info}


def save_video(out, pictures, pcm):
    """Show the band movement at 30 fps while playing the exact test signal."""
    audio = out / "test_signal.f32le"
    with audio.open("xb") as raw:
        raw.write(pcm.tobytes())
    try:
        subprocess.run([
            "ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", "384x192", "-r", "30", "-i", "pipe:0", "-f", "f32le", "-ar", "48000", "-ac", "2",
            "-i", str(audio), "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-movflags", "+faststart", str(out / "motion.mp4"),
        ], input=np.asarray(pictures).tobytes(), check=True)
    finally:
        audio.unlink()


def main():
    """Write one comparison still, a four-second audio response, and the measurements."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    pygame.font.init()
    result = compare(args.out, measure(args.first, 4.0, 5.6), measure(args.second, 10.0, 8.6))
    positions, pictures, pcm = replay()
    weak = max(p for p in positions[18:35] if p is not None)
    strong = max(p for p in positions[48:70] if p is not None)
    assert strong > weak > 0
    visible = [p for p in positions if p is not None]
    assert visible[-1] == 0 and positions[-1] is None
    result["left_band_move_columns"] = positions
    save_video(args.out, pictures, pcm)
    (args.out / "measurements.json").write_text(json.dumps(result, indent=2) + "\n", "utf-8")
    print(result["matched_red_dots"], len(visible), sorted(set(visible)), weak, strong)


if __name__ == "__main__":
    main()
