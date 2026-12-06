"""Verify the approved batch through shared FFT, real loopback and Pygame view.

Default mode is inaudible software profiling. --play-probes additionally plays
four brief quiet tones through the existing Windows default output; no PCM is
saved. Neither path changes the main DSP, Windows settings or user preferences.
"""

import argparse
import json
import os
import time
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from verify_dpx9000_runtime import entrypoint

from car_dsp_lab.audio.reference_audio import RATE, ReferenceClip, ReferenceOutput
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import MODE_NAMES, SOUND_FIELDS
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer, ReferenceView

OUT = PROJECT_ROOT / "reports/reference_9000/final_batch"


def profile(config, photo, scene, size):
    """Measure actual controller, FFT and view at 60Hz without a native window."""
    c = ReferenceController(config, no_audio=True, character_scene=scene)
    c.display.action("skip")
    c.select("tone_1000")
    samples = sum(
        0.08 * np.sin(2 * np.pi * f * np.arange(RATE) / RATE) for f in (100, 330, 1000, 8000)
    )
    c.clip = ReferenceClip(samples.astype(np.float32)[:, None], "inaudible four-band PCM", True)
    view = ReferenceView(ReferenceRenderer(config, photo, character_scene=scene))
    view.panel = "eq"
    screen = pygame.Surface(size)
    work, intervals, by_mode = [], [], {}
    started = previous = deadline = time.perf_counter()
    last = None
    try:
        while time.perf_counter() - started < 24:
            began = time.perf_counter()
            age = began - started
            slot = max(0, min(23, int((age - 1) / 0.92)))
            label = MODE_NAMES[slot] if slot < 13 else tuple(SOUND_FIELDS.values())[slot - 13]
            if slot != last:
                c.display.cancel_club()
                if slot < 13:
                    c.display.state.custom = False
                    c.display.state.analyzer = slot
                else:
                    c.display.begin_scene(tuple(SOUND_FIELDS)[slot - 13], preview=True)
                last = slot
            c.tick()
            view.draw(screen, c)
            used = (time.perf_counter() - began) * 1000
            # Do not hide slow frames by rendering a catch-up burst afterwards.
            deadline = max(deadline + 1 / 60, time.perf_counter())
            time.sleep(max(0, deadline - time.perf_counter()))
            now = time.perf_counter()
            if age > 1:
                work.append(used)
                intervals.append((now - previous) * 1000)
                by_mode.setdefault(label, []).append(used)
            previous = now
        duration = sum(intervals) / 1000
        return {
            "kind": "inaudible software FFT/controller/Pygame view; not native presentation FPS",
            "viewport": size,
            "frames": len(work),
            "duration_s": duration,
            "fps": len(work) / duration,
            "work_mean_ms": float(np.mean(work)),
            "work_p95_ms": float(np.percentile(work, 95)),
            "interval_p95_ms": float(np.percentile(intervals, 95)),
            "by_mode_p95_ms": {
                name: float(np.percentile(values, 95)) for name, values in by_mode.items()
            },
            "passed": bool(len(work) / duration >= 58 and np.percentile(work, 95) < 1000 / 60),
        }
    finally:
        c.close()


def loopback(config):
    """Use the user's default endpoint; retain diagnostic numbers only."""
    c = ReferenceController(config, no_audio=False, output=Mock(no_audio=True))
    output = ReferenceOutput(False, volume=0.08)
    result = {"probe_volume": 0.08, "pcm_saved": False, "cases": []}
    try:
        c.display.action("skip")
        c.select("system")
        for band, frequency in enumerate((100, 330, 1000, 8000)):
            samples = 0.5 * np.sin(2 * np.pi * frequency * np.arange(RATE) / RATE)
            output.play(ReferenceClip(samples.astype(np.float32)[:, None], f"{frequency} Hz", True))
            c.display.state.custom = False
            c.display.state.analyzer = 0
            poses = set()
            peak = 0
            until = time.monotonic() + 1.0
            while time.monotonic() < until:
                c.tick()
                peak = max(peak, float(c.analyzer.atlas_target[band]))
                poses.add(c.visual.white.tobytes())
                time.sleep(1 / 60)
            case = {
                "frequency_hz": frequency,
                "atlas_expected_band": band,
                "atlas_observed_band": int(c.analyzer.atlas_target.argmax()),
                "atlas_peak_strength": peak,
                "distinct_atlas_states": len(poses),
                "dot_count": int(c.visual.white.sum()),
                "base_dot_count": int(c.display.patterns.atlas.base.sum()),
            }
            c.display.state.custom = True
            c.display.state.red = 11
            c.display.state.white = 9
            for _ in range(12):
                c.tick()
                time.sleep(1 / 60)
            expected = int(np.searchsorted(c.analyzer.edges, frequency, side="right") - 1)
            left = config.band_column(expected)
            case["wht10_width"] = int(c.visual.white[:, left : left + 4].any(0).sum())
            case["gaps_unlit"] = not bool(
                c.visual.white[:, [config.band_column(i) + 4 for i in range(11)]].any()
            )
            case["passed"] = (
                case["atlas_observed_band"] == band
                and peak > 0.2
                and len(poses) > 1
                and case["dot_count"] == case["base_dot_count"]
                and case["wht10_width"] == 4
                and case["gaps_unlit"]
            )
            result["cases"].append(case)
        result["endpoint_status"] = c.live_input.status
        output.stop()
        c.display.state.custom = False
        c.display.state.analyzer = 0
        until = time.monotonic() + 2.5
        while time.monotonic() < until:
            c.tick()
            time.sleep(1 / 60)
        result["quiet_fft_strength"] = float(c.analyzer.atlas_target.max())
        result["quiet_atlas_is_base"] = bool(
            np.array_equal(c.visual.white, c.display.patterns.atlas.base)
        )
        result["passed"] = (
            all(row["passed"] for row in result["cases"]) and result["quiet_atlas_is_base"]
        )
    finally:
        output.close()
        c.close()
    return result


def live_only(config):
    """Observe current PC audio without playing probes or storing any PCM."""
    c = ReferenceController(config, no_audio=False, output=Mock(no_audio=True))
    result = {"audio_output_opened": False, "pcm_saved": False}
    poses = set()
    maxima = np.zeros(4)
    counts = []
    try:
        c.display.action("skip")
        c.display.state.analyzer = 0
        c.display.state.custom = False
        c.select("system")
        until = time.monotonic() + 8
        while time.monotonic() < until:
            c.tick()
            maxima = np.maximum(maxima, c.analyzer.atlas_target)
            poses.add(c.visual.white.tobytes())
            counts.append(int(c.visual.white.sum()))
            time.sleep(1 / 60)
        result.update(
            endpoint_status=c.live_input.status,
            captured_samples=c.live_input.history.written,
            monitor_error=c.live_input.monitor.monitor_error,
            maximum_band_levels=maxima.tolist(),
            distinct_atlas_states=len(poses),
            minimum_dot_count=min(counts),
            maximum_dot_count=max(counts),
            base_dot_count=int(c.display.patterns.atlas.base.sum()),
        )
        result["signal_present"] = bool(maxima.max() > 0.01)
        result["passed"] = (
            result["captured_samples"] > 0
            and not result["monitor_error"]
            and len(set(counts)) == 1
            and (not result["signal_present"] or len(poses) > 1)
        )
    finally:
        c.close()
    return result


def main():
    """Keep native-window QA, software timing and loopback evidence distinct."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--play-probes", action="store_true")
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--entrypoint", action="store_true")
    parser.add_argument("--live-only", action="store_true")
    args = parser.parse_args()
    pygame.display.init()
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    OUT.mkdir(parents=True, exist_ok=True)
    results = {}
    if args.profile:
        results["software_profile"] = [
            profile(config, photo, scene, size) for size in ((1280, 872), (1920, 1080))
        ]
    if args.play_probes:
        results["windows_loopback"] = loopback(config)
    if args.entrypoint:
        results["headless_entrypoint"] = entrypoint()
    if args.live_only:
        results["read_only_pc_audio"] = live_only(config)
    if not results:
        parser.error("Choose --profile, --play-probes or --entrypoint")
    filename = "runtime_" + "_".join(results) + ".json"
    (OUT / filename).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=True), flush=True)
    return (
        0
        if all(
            all(x["passed"] for x in v) if isinstance(v, list) else v["passed"]
            for v in results.values()
        )
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
