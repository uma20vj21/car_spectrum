"""Compare native Drumming exposures with the same poses and with live PCM."""

import argparse
import base64
import importlib.util
import json
import subprocess
import sys
from dataclasses import replace
from unittest.mock import patch

import numpy as np
import pygame
from compare_circle_beams import panel, start_worker
from compare_dpx9000_drumming import score
from prepare_dragon_x_reference import corrected
from review_dpx9000_revision import rendered_sites
from review_drumming_motion import SOURCE
from review_drumming_poses import ANCHORS, DRUM_END, FIT_END, OUT, measure, pose_consensus
from verify_dragon_x import panels, to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.processing.dpx9000_drum_motion import DrumPose
from car_dsp_lab.processing.dpx9000_geometry import XX, YY

POSES = tuple(DrumPose(name) for name in ANCHORS)
LEFT_NOTE = (XX <= 8) & ((YY <= 8) | ((YY <= 10) & (XX <= 6)))
RIGHT_NOTE = (XX >= 51) & (YY >= 10) & (YY <= 22)
PANEL = (480, 240)


def previous_music():
    """Use the saved renderer, detector and assets together as the baseline."""
    path = PROJECT_ROOT / "backups/drumming_cymbals_before_20261123/src/car_dsp_lab/processing"

    def load(name, file):
        """Import a backed-up module with its own asset path."""
        spec = importlib.util.spec_from_file_location(name, path / file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    motion = load("previous_drum_motion", "dpx9000_drum_motion.py")
    name = "car_dsp_lab.processing.dpx9000_drum_motion"
    with patch.dict(sys.modules, {name: motion}):
        music = load("previous_drum_music", "dpx9000_music.py")
    return music.MusicalArt9000()


def pcm_samples():
    """Decode the sound recorded along with the image, preserving its level."""
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(SOURCE),
            "-ac",
            "2",
            "-ar",
            "48000",
            "-f",
            "f32le",
            "-",
        ]
    )
    return np.frombuffer(data, "<f4").reshape(-1, 2)


def run(pcm):
    """Use the Windows display engine's usual PCM and spectrum paths at 60 Hz."""
    engine, packet, now, origin = start_worker(analyzer=10)
    controller = engine.controller
    controller.display.begin_eq(mode="analyzer")
    art = controller.display.patterns.music
    old = previous_music()
    silence = b""
    current, previous, detected, old_hits = [], [], [], []
    initial = art.drums()
    try:
        for tick in range(1, 2 * DRUM_END + 60):
            # Frame zero is the beginning of the first camera exposure.
            end = (tick - 2) * 800
            active = 0 < end < len(pcm) and tick <= 2 * DRUM_END
            chunk = pcm[max(0, end - 4096) : end].tobytes() if active else silence
            packet["pcm"] = base64.b64encode(chunk).decode("ascii")
            now[0] = origin + tick / 60
            engine.apply(packet)
            controller.tick()
            bands = controller.analyzer.atlas_motion_target
            old.advance(
                controller.analyzer.atlas_target, 1 / 60, drum_bands=(max(bands[:2]), *bands[2:])
            )
            if tick % 2 == 0 and tick <= 2 * DRUM_END:
                previous.append(np.stack(old.drums()) > 0)
                visual = controller.visual
                current.append(np.stack((visual.red, visual.white)) > 0)
                detected.append(POSES.index(art.drum_motion.pose()))
                old_hits.append(old.drum_motion.pose())
        np.testing.assert_array_equal(art.drums(), initial)
        states = np.stack([art.drum_poses[pose] for pose in POSES]) > 0
        return (
            engine,
            controller.visual,
            states,
            *(np.array(v) for v in (previous, current, detected, old_hits)),
        )
    except BaseException:
        controller.close()
        raise


def regional_metrics(actual, expected, regions):
    """Count exact lit-dot matches without awarding credit for dark background."""
    return {label: score(actual, expected, region) for label, region in regions.items()}


def render_evidence(engine, visual, source, quads, previous, current, aligned, labels):
    """Save the corrected hardware, live app and OverRay through the actual compositor."""
    controller, renderer = engine.controller, engine.renderer
    roi = controller.config.center_roi
    pygame.font.init()
    font = pygame.font.SysFont("meiryo", 17)
    sheet = pygame.Surface((PANEL[0] * 4, PANEL[1] + 26))
    pictures = set(ANCHORS.values()) | {
        FIT_END + int(np.flatnonzero(labels[FIT_END:] == i)[0]) for i in set(labels[FIT_END:])
    }

    def draw(bits, size):
        """Verify that Pygame preserves red and white pixels at the panel centres."""
        frame = replace(visual, red=bits[0], white=bits[1])
        canvas = renderer.canvas(controller.analyzer.heights, visual=frame)
        np.testing.assert_array_equal(np.stack(rendered_sites(canvas, roi)), bits)
        return panel(canvas, roi, size)

    idle = renderer.canvas(controller.analyzer.heights, visual=visual)
    pygame.image.save(idle, OUT / "idle_after.png")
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
        f"{sheet.get_width()}x{sheet.get_height()}",
        "-framerate",
        "30",
        "-i",
        "-",
        "-i",
        str(SOURCE),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-t",
        str(DRUM_END / 30),
        "-c:v",
        "libx264",
        "-crf",
        "19",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(OUT / "drumming_comparison.mp4"),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder, encoder.stdin as pipe:
        for i, frame in enumerate(source[:DRUM_END]):
            photo = corrected(frame, quads[i], PANEL)
            before = draw(previous[i], PANEL)
            live = draw(current[i], PANEL)
            pose = draw(aligned[i], PANEL)
            sheet.fill((6, 8, 12))
            for j, (image, title) in enumerate(
                (
                    (photo, f"実機 {i / 30:.2f} 秒"),
                    (before, "修正前・録画の音で動作"),
                    (live, "修正後・録画の音で動作"),
                    (pose, "実機と同じ姿勢を指定"),
                )
            ):
                x = j * PANEL[0]
                sheet.blit(font.render(title, True, "white"), (x + 5, 2))
                sheet.blit(pygame.surfarray.make_surface(image.transpose(1, 0, 2)), (x, 26))
            pipe.write(to_rgb(sheet).tobytes())
            if i in pictures:
                hi = (1280, 640)
                clean = corrected(frame, quads[i], hi)
                painted = draw(aligned[i], hi)
                overlay = ((clean.astype(np.uint16) + painted) // 2).astype(np.uint8)
                panels(
                    OUT / f"overlay_{i:03d}.png",
                    [clean, painted, overlay],
                    ["実機・補正後", "実機と同じ姿勢を指定", "50% OverRay"],
                    width=PANEL[0],
                )
        pipe.close()
        if encoder.wait():
            raise RuntimeError("Drumming preview encoding failed")


def compare(*, metrics_only=False):
    """Use only the early frames for extracting the artwork, then test later frames."""
    source, quads, rgb, parity = measure()
    expected, consensus, labels, samples = pose_consensus(rgb)
    engine, visual, states, previous, current, detected, old_hits = run(pcm_samples())
    aligned = states[labels]
    rest = consensus[0, 1]
    left_change = (consensus[3] != consensus[5]) & ((XX < 21) & (YY >= 9) & (YY <= 26))
    right_change = (consensus[0] != consensus[5]) & ((XX >= 48) & (YY >= 4) & (YY <= 8))
    regions = {
        "all": True,
        "kit": ~(LEFT_NOTE | RIGHT_NOTE),
        "left_note": np.stack((np.zeros_like(rest), LEFT_NOTE & ~rest)),
        "right_note": np.stack((np.zeros_like(rest), RIGHT_NOTE & ~rest)),
        "left_cymbal_changed_dots": left_change,
        "right_cymbal_changed_dots": right_change,
    }

    def events(index):
        """Describe each measured pose with its visibly changed parts."""
        return {
            "kick": index == 1,
            "left_note": np.isin(index, (1, 2)),
            "right_note": np.isin(index, (1, 2, 4)),
            "left_cymbal": index == 3,
            "right_cymbal": np.isin(index, (3, 5)),
        }

    observed = events(labels)
    earlier = {
        "kick": old_hits[:, 0] == 2,
        "left_note": old_hits[:, 1] > 0,
        "right_note": old_hits[:, 2] > 0,
        "left_cymbal": np.zeros(DRUM_END, bool),
        "right_cymbal": np.zeros(DRUM_END, bool),
    }
    held_out = slice(FIT_END, DRUM_END)
    # Align the preceding art over its actual 3 head x 3 left x 4 right poses.
    old = previous_music()
    old_shapes = np.array(
        [
            (red > 0, white | left | right)
            for red, white in old.drum_poses
            for left in old.drum_notes[0]
            for right in old.drum_notes[1]
        ]
    )
    overlap = np.count_nonzero(old_shapes[:, None] & consensus, axis=(2, 3, 4))
    counts = old_shapes.sum((1, 2, 3))[:, None] + consensus.sum((1, 2, 3))
    before_fit = old_shapes[(2 * overlap / counts).argmax(axis=0)]
    results = {
        "native_frames": DRUM_END,
        "holdout_frames": DRUM_END - FIT_END,
        "wipe_parity": parity,
        "pose_example_counts": dict(zip(ANCHORS, np.bincount(labels).tolist())),
        "pose_training_frames": {k: v.tolist() for k, v in zip(ANCHORS, samples)},
        "held_out_shape_before": regional_metrics(
            before_fit[labels][held_out], expected[held_out], regions
        ),
        "held_out_shape_after": regional_metrics(aligned[held_out], expected[held_out], regions),
        "same_time_before": regional_metrics(previous, expected, regions),
        "same_time_after": regional_metrics(current, expected, regions),
        "same_time_events_before": {
            key: score(earlier[key], value, True) for key, value in observed.items()
        },
        "same_time_events_after": {
            key: score(events(detected)[key], value, True) for key, value in observed.items()
        },
        "pose_agreement": float(np.mean(detected == labels)),
        "observed_pose_counts": np.bincount(labels, minlength=len(POSES)).tolist(),
        "live_pose_counts": np.bincount(detected, minlength=len(POSES)).tolist(),
    }
    try:
        if not metrics_only:
            OUT.mkdir(exist_ok=True)
            render_evidence(engine, visual, source, quads, previous, current, aligned, labels)
            (OUT / "verification.json").write_text(
                json.dumps(results, indent=2) + "\n", encoding="utf-8"
            )
    finally:
        engine.controller.close()
    for key, values in results.items():
        if key == "pose_training_frames":
            continue
        if isinstance(values, dict) and all(isinstance(v, dict) for v in values.values()):
            values = {name: round(parts["f1"] * 100, 2) for name, parts in values.items()}
        print(key, values)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics-only", action="store_true", help="Skip video and OverRay output")
    compare(metrics_only=parser.parse_args().metrics_only)
