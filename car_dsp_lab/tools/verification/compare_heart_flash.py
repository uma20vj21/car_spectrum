"""Check Heart Flash's selection and held red/white artwork in the real renderer."""

import argparse
import importlib.util
import json
import subprocess
from pathlib import Path

import numpy as np
import pygame
from compare_circle_beams import panel, start_worker
from compare_dpx9000_drumming import score
from prepare_dragon_x_reference import corrected
from review_dpx9000_revision import rendered_sites
from review_peak_hold import frames
from verify_dragon_x import panels, to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.processing.dpx9000_modes import ASSETS

OUT = PROJECT_ROOT / "reports/reference_9000/heart_flash_motion"
BACKUP = PROJECT_ROOT / "backups/heart_flash_motion_before"
CLIPS = {
    "entry": {
        "file": Path.home() / "Videos/レコーディング 2026-11-23 222135.mp4",
        "crop": (0, 0, 556, 268),
    },
    "normal": {
        "file": Path.home() / "Videos/レコーディング 2026-11-23 222902.mp4",
        "crop": (0, 0, 646, 334),
    },
}
ENTRY_START, ENTRY_END = 10, 28
NORMAL_START, NORMAL_TEST, NORMAL_END = 19, 224, 276
PANEL = (400, 200)


def load_backup(name):
    """Load the comparison implementation captured before this revision."""
    spec = importlib.util.spec_from_file_location(f"before_{name}", BACKUP / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def controller(display):
    """Select Heart Flash from Peak Hold through the analyzer action."""
    display.state.source = "AUX"
    display.state.custom = False
    display.state.analyzer = 1
    display.action("mode_next")
    return display


def trace(display, clock, *, audible=True):
    """Query the normal display state at exact camera times."""
    heights = np.full(11, 12 if audible else 0)
    targets = np.full(11, 0.65 if audible else 0)
    return [display.tick(time, heights, 0, targets) for time in clock]


def masks(visuals):
    """Represent both colors on their native physical emitter sites."""
    return np.array([(frame.red > 0, frame.white > 0) for frame in visuals])


def closest_poses(options, expected, *, per_frame=False):
    """Match a complete render pose for shape comparison with known placement."""
    reference = expected.reshape(len(expected), -1).astype(np.float32)
    if per_frame:
        candidates = options.reshape(len(options), options.shape[1], -1)
        hits = np.einsum("fi,fki->fk", reference, candidates, optimize=False)
        totals = reference.sum(1)[:, None] + candidates.sum(2)
    else:
        candidates = np.asarray(options).reshape(len(options), -1).astype(np.float32)
        hits = reference @ candidates.T
        totals = reference.sum(1)[:, None] + candidates.sum(1)[None, :]
    best = (2 * hits / np.maximum(totals, 1)).argmax(1)
    return options[np.arange(len(best)), best] if per_frame else options[best]


def agreement(actual, expected):
    """Count lit-dot agreement overall and for both physical colors."""
    return {
        "all": score(actual, expected, True),
        "red": score(actual[:, 0], expected[:, 0], True),
        "white": score(actual[:, 1], expected[:, 1], True),
    }


def compare(data, old, current):
    """Score selection independently and check the later normal repeat."""
    intro = slice(ENTRY_START, ENTRY_END)
    entry = masks(current["entry"])[intro]
    normal = masks(current["normal"])
    late = slice(NORMAL_TEST - NORMAL_START, None)
    truth = data["normal"][NORMAL_TEST:NORMAL_END]
    check = np.arange(len(normal))[late]
    near = normal[np.clip(check[:, None] + np.arange(-1, 2), 0, len(normal) - 1)]
    paired = (data["rising"][:, None] | data["falling"][None, :]).reshape(-1, 2, 32, 64)
    return {
        "entry": {
            "native_frames": len(entry),
            "before": agreement(masks(old["entry"])[intro], data["entry"][intro]),
            "after": agreement(entry, data["entry"][intro]),
            "other_recording_same_time": agreement(entry, data["normal"][: len(entry)]),
            "other_recording_same_pose": agreement(
                closest_poses(entry, data["normal"][:NORMAL_START]), data["normal"][:NORMAL_START]
            ),
        },
        "normal": {
            "native_frames": len(normal),
            "later_repeat_frames": len(truth),
            "all_same_time": agreement(normal, data["normal"][NORMAL_START:NORMAL_END]),
            "before_later_repeat": agreement(masks(old["normal"])[late], truth),
            "after_later_repeat": agreement(normal[late], truth),
            "within_one_camera_frame": agreement(closest_poses(near, truth, per_frame=True), truth),
            "later_heart_shapes": agreement(closest_poses(paired, truth), truth),
        },
        "registration_median_px": {key: float(np.median(data[f"{key}_error"])) for key in CLIPS},
    }


def montage(key, old, current, quads, renderer, config):
    """Export side-by-side captures and verify the actual Pygame emitter pixels."""
    source_start = NORMAL_START if key == "normal" else 0
    image_size = (PANEL[0] * 3, PANEL[1] + 26)
    card = pygame.Surface(image_size)
    font = pygame.font.SysFont("meiryo", 16)
    read_clip = CLIPS[key]
    command = [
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
        f"{image_size[0]}x{image_size[1]}",
        "-framerate",
        "30",
        "-i",
        "-",
        "-ss",
        str(source_start / 30),
        "-i",
        str(read_clip["file"]),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-t",
        str(len(current) / 30),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(OUT / f"{key}_comparison.mp4"),
    ]
    stills = {12, 18, 25, 27} if key == "entry" else {43, 237, 246, 272}
    roi = config.center_roi
    source = frames(read_clip, first=source_start, count=len(current))
    with subprocess.Popen(command, stdin=subprocess.PIPE) as writer, writer.stdin as pipe:
        for index, photo in enumerate(source):
            moment = index + source_start
            canvas_before = renderer.canvas(np.full(11, 12), visual=old[index])
            canvas_after = renderer.canvas(np.full(11, 12), visual=current[index])
            np.testing.assert_array_equal(
                rendered_sites(canvas_after, roi), masks(current[index : index + 1])[0]
            )
            camera = corrected(photo, quads[moment], PANEL)
            before = panel(canvas_before, roi, PANEL)
            after = panel(canvas_after, roi, PANEL)
            labels = (f"実機 {moment / 30:.2f} 秒", "修正前", "修正後")
            card.fill((8, 9, 12))
            for column, (caption, image) in enumerate(zip(labels, (camera, before, after))):
                x = column * PANEL[0]
                card.blit(font.render(caption, True, "white"), (x + 3, 2))
                card.blit(pygame.surfarray.make_surface(image.transpose(1, 0, 2)), (x, 26))
            pipe.write(to_rgb(card).tobytes())
            if moment in stills:
                camera = corrected(photo, quads[moment])
                after = panel(canvas_after, roi, (1280, 640))
                overlay = ((camera.astype(np.uint16) + after) // 2).astype(np.uint8)
                panels(
                    OUT / f"{key}_{moment:03d}_overlay.png",
                    (camera, after, overlay),
                    ("実機・補正後", "修正後", "50% OverRay"),
                    width=PANEL[0],
                )
        pipe.close()
        if writer.wait():
            raise RuntimeError("Heart Flash comparison video encoding failed")


def main(metrics_only):
    """Compare a normal selection and the playback against both camera views."""
    engine, *_ = start_worker(analyzer=1)
    config = engine.controller.config
    before = load_backup("dpx9000_display")
    before_patterns = load_backup("dpx9000_modes")
    before_patterns.ASSETS = ASSETS
    before.Patterns9000 = before_patterns.Patterns9000
    old = controller(before.Display9000(config))
    new = controller(Display9000(config))
    wipe = new.patterns.sequences["colour_wipe"].duration
    start = wipe + new.patterns.heart_entry.duration
    clock_entry = wipe + (np.arange(ENTRY_END) - ENTRY_START) / 30
    clock_normal = start + np.arange(NORMAL_END - NORMAL_START) / 30

    def capture(display):
        """Collect both windows from one uninterrupted selection."""
        return {"entry": trace(display, clock_entry), "normal": trace(display, clock_normal)}

    try:
        previous, current = capture(old), capture(new)
        with np.load(OUT / "reference_dots.npz") as data:
            results = compare(data, previous, current)
            result = json.dumps(results, indent=2) + "\n"
            print(result, flush=True)
            if not metrics_only:
                pygame.font.init()
                for key in CLIPS:
                    montage(
                        key,
                        previous[key],
                        current[key],
                        data[f"{key}_quad"],
                        engine.renderer,
                        config,
                    )
                (OUT / "verification.json").write_text(result, encoding="utf-8")
    finally:
        engine.controller.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics-only", action="store_true")
    main(parser.parse_args().metrics_only)
