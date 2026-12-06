"""Compare both Peak Hold clips with current Pygame output on the physical grid."""

import argparse
import base64
import importlib.util
import json
import subprocess

import numpy as np
import pygame
from compare_circle_beams import panel, start_worker
from compare_dpx9000_drumming import score
from prepare_dragon_x_reference import corrected
from review_dpx9000_revision import rendered_sites
from review_peak_hold import (
    CLIPS,
    OUT,
    RED_CYCLE_LENGTH,
    RED_CYCLE_START,
    WHITE_FIT_END,
    WHITE_REGION,
    frames,
    observed_red,
    white_evidence,
    white_profiles,
)
from verify_dragon_x import panels, to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx9000 import Info9000, State9000, Visual9000
from car_dsp_lab.processing import dpx9000_modes
from car_dsp_lab.processing.dpx9000_geometry import WHITE, XX, YY
from car_dsp_lab.processing.dpx9000_peak_hold import PeakHoldWhite, white_dots

PANEL_SIZE = (400, 200)


def old_patterns(config):
    """Load the saved runtime with its original RED-2 from the shared assets."""
    path = PROJECT_ROOT / "backups/peak_hold_motion_before/dpx9000_modes.py"
    spec = importlib.util.spec_from_file_location("old_peak_hold", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ASSETS = dpx9000_modes.ASSETS
    return module.Patterns9000(config)


def align_red(motion, reference):
    """Set one phase using the early section only, then run the same clock."""
    count = round(motion.sequence.duration * 30)
    cycle = np.stack([motion.at(t / 30, 1) > 0 for t in range(count)])
    at = np.arange(len(reference))
    end = RED_CYCLE_START + RED_CYCLE_LENGTH
    start = max(
        range(count),
        key=lambda k: score(cycle[(at[:end] + k) % count], reference[:end], True)["f1"],
    )
    return cycle[(at + start) % count], start


def compare_red(old, new, data):
    """Exclude the diagonal switch and count the travelling dots separately."""
    reference = observed_red(data["rgb"])
    previous, previous_phase = align_red(old.motion["red_2"], reference)
    # Both calibrated periods start at their measured exposure phase.
    current = np.stack([new.motion["red_2"].at(i / 30, 1) > 0 for i in range(len(reference))])
    test = slice(RED_CYCLE_START + RED_CYCLE_LENGTH, len(reference))
    interior = (XX >= 8) & (XX < 56)
    result = {"native_frames": len(reference), "test_frames": len(reference[test])}
    for name, predicted, phase in (
        ("before", previous, previous_phase),
        ("after", current, 0),
    ):
        result[name] = {
            "phase_offset_frames": phase,
            "all": score(predicted[test], reference[test], True),
            "sides": score(predicted[test], reference[test], ~interior),
            "travelling": score(predicted[test], reference[test], interior),
            "upper_crossings": score(predicted[test], reference[test], interior & (YY < 9)),
        }
    tested = np.arange(len(reference))[test]
    candidates = current[np.clip(tested[:, None] + (-1, 0, 1), 0, len(current) - 1)]
    expected = reference[test]
    matches = np.count_nonzero(candidates & expected[:, None] & interior, axis=(2, 3))
    sizes = np.count_nonzero(candidates & interior, axis=(2, 3))
    sizes += np.count_nonzero(expected & interior, axis=(1, 2))[:, None]
    nearby = (2 * matches / np.maximum(1, sizes)).argmax(axis=1)
    result["travelling_within_one_camera_frame"] = score(
        candidates[np.arange(len(tested)), nearby], expected, interior
    )
    return result, previous, current


def recorded_pcm(clip):
    """Decode the soundtrack at its recorded level for the live analyzer."""
    samples = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(clip["file"]),
            "-ar",
            "48000",
            "-ac",
            "2",
            "-f",
            "f32le",
            "-",
        ]
    )
    return np.frombuffer(samples, "<f4").reshape(-1, 2)


def tick_recording(engine, packet, clock, origin, pcm, count):
    """Advance the normal AUX controller on causal 48 kHz windows at 60 Hz."""
    controller = engine.controller
    for tick in range(2 * count - 1):
        end = min(tick * 800, len(pcm))
        window = pcm[max(0, end - 4096) : end]
        packet["pcm"] = base64.b64encode(window.tobytes()).decode("ascii")
        clock[0] = origin + tick / 60
        engine.apply(packet)
        yield tick, controller.tick()


def live_white(engine, packet, clock, origin, old, count):
    """Feed both versions the same timestamped 48 kHz PCM and gain."""
    pcm = recorded_pcm(CLIPS["white"])
    old_state = State9000(analyzer=1, custom=False)
    controller = engine.controller
    previous, current = [], []
    for tick, heights in tick_recording(engine, packet, clock, origin, pcm, count):
        old.advance(heights, controller.target, 1 / 60, surface=controller.analyzer.surface)
        if tick % 2 == 0:
            previous.append(old.render(old_state, tick / 60, heights, 0, controller.target)[1] > 0)
            current.append(controller.visual.white > 0)
    return np.stack(previous), np.stack(current)


def compare_white(data, previous, current):
    """Check exact spatial shape and retention using the held-out exposures."""
    evidence = white_evidence(data["rgb"])
    truth = (evidence > 0) & WHITE
    body, peaks = white_profiles(evidence)
    fitted = np.stack([white_dots(h, p) > 0 for h, p in zip(body, peaks)])
    test = slice(WHITE_FIT_END, len(truth))
    hold = PeakHoldWhite()
    followed_peaks = []
    for heights in body:
        hold.body[:] = heights
        hold.advance_peaks(1 / 30)
        followed_peaks.append(np.floor(hold.peaks + 0.5))
    reference_peaks = peaks[test, 2:-2]
    error = np.abs(np.array(followed_peaks)[test, 2:-2] - reference_peaks)
    return {
        "native_frames": len(truth),
        "test_frames": len(truth[test]),
        "white_shape_at_photo_heights": score(fitted[test], truth[test], WHITE_REGION),
        "peak_motion_from_photo_body": {
            "exact_step": float(np.mean(error == 0)),
            "within_one_step": float(np.mean(error <= 1)),
            "mean_step_error": float(error.mean()),
        },
        "same_time_pcm_before": score(previous[test], truth[test], WHITE_REGION),
        "same_time_pcm_after": score(current[test], truth[test], WHITE_REGION),
        "same_time_pcm_all_before": score(previous, truth, WHITE_REGION),
        "same_time_pcm_all_after": score(current, truth, WHITE_REGION),
    }, fitted


def render_comparison(name, engine, bounds, previous, current, aligned=None, *, output=OUT):
    """Save the real compositor's panel and an OverRay from a held-out frame."""
    clip = CLIPS[name]
    renderer, controller = engine.renderer, engine.controller
    roi = controller.config.center_roi
    pygame.font.init()
    font = pygame.font.SysFont("meiryo", 17)
    sheet = pygame.Surface((PANEL_SIZE[0] * (3 if aligned is None else 4), PANEL_SIZE[1] + 26))
    empty = np.zeros((32, 64), np.float32)
    bit = 0 if name == "red" else 1

    def draw(mask, size):
        """Verify the lit centres in the actual Pygame frame."""
        red, white = (mask, empty) if bit == 0 else (empty, mask)
        canvas = renderer.canvas(np.zeros(11), visual=Visual9000(Info9000("empty"), red, white))
        np.testing.assert_array_equal(rendered_sites(canvas, roi)[bit], mask)
        return panel(canvas, roi, size)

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
        str(clip["file"]),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-t",
        str(len(previous) / 30),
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
        str(output / f"{name}_comparison.mp4"),
    ]
    overlay_frames = (110, 122) if name == "red" else (217, 240)
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder, encoder.stdin as pipe:
        for i, frame in enumerate(frames(clip, count=len(previous))):
            photo = corrected(frame, bounds[i], PANEL_SIZE)
            items = [
                (photo, f"実機 {i / 30:.2f} 秒"),
                (draw(previous[i], PANEL_SIZE), "修正前"),
                (draw(current[i], PANEL_SIZE), "修正後"),
            ]
            if aligned is not None:
                items.append((draw(aligned[i], PANEL_SIZE), "実機と同じ高さを指定"))
            sheet.fill((7, 8, 11))
            for col, (image, label) in enumerate(items):
                x = col * PANEL_SIZE[0]
                sheet.blit(font.render(label, True, "white"), (x + 4, 2))
                sheet.blit(pygame.surfarray.make_surface(image.transpose(1, 0, 2)), (x, 26))
            pipe.write(to_rgb(sheet).tobytes())
            if i in overlay_frames:
                camera = corrected(frame, bounds[i])
                mask = current[i] if aligned is None else aligned[i]
                rendered = draw(mask, (1280, 640))
                overlay = ((camera.astype(np.uint16) + rendered) // 2).astype(np.uint8)
                panels(
                    output / f"{name}_overlay_{i:03d}.png",
                    [camera, rendered, overlay],
                    ["実機・補正後", items[-1][1], "50% OverRay"],
                    width=PANEL_SIZE[0],
                )
        pipe.close()
        if encoder.wait():
            raise RuntimeError("Peak Hold comparison video encoding failed")


def main(metrics_only):
    """Check the two components against their designated recordings."""
    engine, packet, clock, origin = start_worker(analyzer=1)
    controller = engine.controller
    try:
        old = old_patterns(controller.config)
        with np.load(OUT / "red_cores.npz") as data:
            red, red_before, red_after = compare_red(old, controller.display.patterns, data)
            if not metrics_only:
                render_comparison("red", engine, data["quad"], red_before, red_after)
        old = old_patterns(controller.config)
        with np.load(OUT / "white_cores.npz") as data:
            before, after = live_white(engine, packet, clock, origin, old, len(data["quad"]))
            white, aligned = compare_white(data, before, after)
            if not metrics_only:
                render_comparison("white", engine, data["quad"], before, after, aligned)
        results = {"red": red, "white": white}
        if not metrics_only:
            (OUT / "verification.json").write_text(
                json.dumps(results, indent=2) + "\n", encoding="utf-8"
            )
        print(json.dumps(results, indent=2), flush=True)
    finally:
        controller.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics-only", action="store_true")
    main(parser.parse_args().metrics_only)
