"""Verify the right Heart Flash path on the recorded white emitter lattice."""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
import pygame
from compare_circle_beams import panel, start_worker
from compare_dpx9000_drumming import score
from compare_heart_flash import trace
from prepare_dragon_x_reference import corrected
from review_dpx9000_revision import rendered_sites
from review_peak_hold import frames
from verify_dragon_x import panels, to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.processing.dpx9000_geometry import WHITE, XX, YY
from car_dsp_lab.processing.dpx9000_motion import HeartFlashMotion

OUT = PROJECT_ROOT / "reports/reference_9000/heart_flash_right"
CLIP = {
    "file": Path.home() / "Videos/レコーディング 2026-11-23 230525.mp4",
    "crop": (0, 0, 1252, 754),
}
APPEARANCE = (67, 120, 180, 243)
START_DELAY = 18
BURST_FRAMES = 19
STAGES = (
    (243, (42, 24, 64, 32), 0),
    (248, (42, 14, 64, 32), 5),
    (252, (40, 7, 59, 21), 9),
    (256, (39, 2, 51, 13), 13),
    (260, (35, 0, 44, 6), 17),
)
SCALE = (512, 256)
RIGHT = slice(38 * 8, None)


def metrics(recorded, motion):
    """Compare the emitted white poses and the timing of all four arrivals."""
    actual = (motion.right.frames[START_DELAY : START_DELAY + BURST_FRAMES] & 2) != 0
    support = actual.any(0)
    poses = []
    for index, (x0, y0, x1, y1), offset in STAGES:
        viewport = (XX >= x0) & (XX < x1) & (YY >= y0) & (YY < y1)
        poses.append(score(actual[offset], recorded[index] & viewport, True))
    matched = sum(p["tp"] for p in poses)
    compared = 2 * matched + sum(p["fp"] + p["fn"] for p in poses)
    white_steps = [np.argwhere(actual[offset]).mean(0).tolist() for _, _, offset in STAGES]
    red_steps = []
    for offset in (2, 7, 11, 15):
        row, col = np.nonzero(motion.right.frames[START_DELAY + offset] & 1)
        red_steps.append({"x": float(col.mean()), "y": float(row.mean()), "dots": len(row)})
    return {
        "native_appearance_frames": APPEARANCE,
        "runtime_period_s": motion.right.duration,
        "white_same_pose_f1": 2 * matched / compared,
        "white_shapes": poses,
        "white_centres_yx": white_steps,
        "white_contact_timing": [
            score(actual, recorded[first : first + BURST_FRAMES], support) for first in APPEARANCE
        ],
        "red_centres": red_steps,
    }


def previews(engine, display, evidence):
    """Show actual Pygame pixels before and after, plus the inferred red path."""
    motion = display.patterns.motion["white_3"]
    earlier = HeartFlashMotion(motion.sequence, motion.first)
    first, stop = 176, 262
    clock = (START_DELAY + np.arange(first, stop) - APPEARANCE[2]) / 30
    display.state.custom = True
    display.state.red, display.state.white = 11, 2
    display.patterns.motion["white_3"] = earlier
    before = trace(display, clock)
    display.patterns.motion["white_3"] = motion
    white = trace(display, clock)
    display.state.custom, display.state.analyzer = False, 2
    both = trace(display, clock)
    config = engine.controller.config
    roi = config.center_roi

    def draw(frame):
        """Verify the displayed physical sites before cropping the right side."""
        canvas = engine.renderer.canvas(np.full(11, 12), visual=frame)
        np.testing.assert_array_equal(rendered_sites(canvas, roi), (frame.red > 0, frame.white > 0))
        return panel(canvas, roi, SCALE)[:, RIGHT]

    font = pygame.font.SysFont("meiryo", 16)
    size = ((SCALE[0] - RIGHT.start) * 4, SCALE[1] + 22)
    card = pygame.Surface(size)
    cmd = [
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
        f"{size[0]}x{size[1]}",
        "-framerate",
        "30",
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(OUT / "right_comparison.mp4"),
    ]
    source = frames(CLIP, first=first, count=stop - first)
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as writer, writer.stdin as pipe:
        for i, photo in enumerate(source):
            index = first + i
            camera = corrected(photo, evidence["quad"][index], SCALE)[:, RIGHT]
            old, new, duo = draw(before[i]), draw(white[i]), draw(both[i])
            images = (camera, old, new, duo)
            captions = (f"実機 {index / 30:.2f} 秒", "修正前の白", "修正後の白", "赤白の新描画")
            card.fill((7, 8, 11))
            for j, (image, title) in enumerate(zip(images, captions)):
                x = j * image.shape[1]
                card.blit(font.render(title, True, "white"), (x + 4, 2))
                card.blit(pygame.surfarray.make_surface(image.transpose(1, 0, 2)), (x, 22))
            pipe.write(to_rgb(card).tobytes())
            if index in (248, 256):
                # Compare the same stage in the final burst after its observed start.
                display.state.custom = True
                shown = trace(display, [(START_DELAY + index - APPEARANCE[-1]) / 30])[0]
                update = draw(shown)
                blend = ((camera.astype(np.uint16) + update) // 2).astype(np.uint8)
                panels(
                    OUT / f"white_{index}_overlay.png",
                    (camera, update, blend),
                    ("実機の右側", "修正後の白", "50% OverRay"),
                    width=208,
                    height=SCALE[1],
                )
                display.state.custom = False
        pipe.close()
        if writer.wait():
            raise RuntimeError("Heart Flash comparison video encoding failed")


def main(metrics_only):
    """Validate the physical shapes and rendering of the independent colors."""
    engine, *_ = start_worker(analyzer=2)
    display = engine.controller.display
    try:
        motion = display.patterns.motion["white_3"]
        right = motion.right.frames
        assert not (right[:, WHITE] & 1).any()
        assert not (right[:, ~WHITE] & 2).any()
        assert not ((right & 1).any((1, 2)) & (right & 2).any((1, 2))).any()
        base = HeartFlashMotion(motion.sequence, motion.first)
        for index in range(409):
            now = index / 30
            for bit in (1, 2):
                expected = (base.at(now, bit) > 0) | ((motion.right.at(now) & bit) != 0)
                np.testing.assert_array_equal(motion.at(now, bit), expected)
        with np.load(OUT / "reference_dots.npz") as data:
            result = metrics(data["white"], motion)
            result["registration_median_px"] = float(np.median(data["registration_error"]))
            content = json.dumps(result, indent=2) + "\n"
            print(content, flush=True)
            if not metrics_only:
                pygame.font.init()
                previews(engine, display, data)
                (OUT / "verification.json").write_text(content, encoding="utf-8")
    finally:
        engine.controller.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics-only", action="store_true")
    main(parser.parse_args().metrics_only)
