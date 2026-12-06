"""Verify default-output loopback, quiet hold and paced real Pygame rendering.

--play-probes plays three short quiet tones. PCM stays only in memory. The
20-second software-render test uses inaudible internal PCM and is identified
separately from Windows native-window presentation in the result.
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

from car_dsp_lab.audio.reference_audio import ReferenceOutput, tone
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer, ReferenceView

OUT = PROJECT_ROOT / "reports/reference_9000/mjh_headphones/native"


def follow(controller, seconds):
    """Read actual loopback while counting distinct binary light patterns."""
    stop = time.monotonic() + seconds
    poses = set()
    while time.monotonic() < stop:
        controller.tick()
        if controller.visual.effect == "club_disco":
            poses.add(controller.visual.red.tobytes() + controller.visual.white.tobytes())
        time.sleep(1 / 60)
    return len(poses)


def loopback(config):
    """Use current Windows default output without changing endpoint or volume."""
    controller = ReferenceController(config, no_audio=False, output=Mock(no_audio=True))
    output = ReferenceOutput(False, volume=0.08)
    result = {"probe_volume": 0.08, "pcm_saved": False, "cases": []}
    try:
        controller.display.action("skip")
        controller.select("system")
        controller.display.action("club")
        for frequency in (100, 1000, 8000):
            output.play(tone(f"tone_{frequency}"))
            poses = follow(controller, 1.3)
            expected = int(np.searchsorted(controller.analyzer.edges, frequency, side="right") - 1)
            observed = int(np.argmax(controller.target))
            result["cases"].append(
                {
                    "frequency_hz": frequency,
                    "expected_band": expected,
                    "observed_band": observed,
                    "strength": float(controller.target[expected]),
                    "distinct_club_poses": poses,
                    "finite": bool(np.isfinite(controller.target).all()),
                    "passed": bool(
                        expected == observed and controller.target[expected] > 0.01 and poses > 2
                    ),
                }
            )
        result["endpoint_status"] = controller.live_input.status
        output.stop()
        follow(controller, 1.8)
        a = controller.visual
        follow(controller, 0.4)
        b = controller.visual
        result["quiet_stable"] = bool(
            np.array_equal(a.red, b.red) and np.array_equal(a.white, b.white)
        )
        result["quiet_active_gate"] = controller.display.club.active
        result["passed"] = all(row["passed"] for row in result["cases"]) and result["quiet_stable"]
    finally:
        output.close()
        controller.close()
    return result


def render_performance(config, photo, scene):
    """Measure real controller/FFT/view work at 60Hz; no native-window FPS claim."""
    controller = ReferenceController(config, no_audio=True, character_scene=scene)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    view = ReferenceView(renderer)
    view.panel = "eq"
    surface = pygame.Surface((1280, 872))
    work, intervals, effects = [], [], {}
    started = previous = deadline = time.perf_counter()
    next_visit = 0
    try:
        controller.display.action("skip")
        controller.select("tone_1000")
        while time.perf_counter() - started < 22:
            tick_started = time.perf_counter()
            age = tick_started - started
            if age >= next_visit:
                controller.display.action("club")
                next_visit += 8
            controller.tick()
            view.draw(surface, controller)
            used = time.perf_counter() - tick_started
            deadline += 1 / 60
            time.sleep(max(0, deadline - time.perf_counter()))
            now = time.perf_counter()
            if age >= 2:
                work.append(used * 1000)
                intervals.append((now - previous) * 1000)
                name = controller.visual.effect
                effects[name] = effects.get(name, 0) + 1
            previous = now
        duration = sum(intervals) / 1000
        return {
            "kind": "Software Pygame controller/FFT/view; dummy video driver, inaudible test PCM",
            "duration_s": duration,
            "frames": len(work),
            "fps": len(work) / duration,
            "work_p95_ms": float(np.percentile(work, 95)),
            "work_mean_ms": float(np.mean(work)),
            "viewports": [1280, 872],
            "effects": effects,
            "pcm_saved": False,
            "passed": bool(len(work) / duration >= 55 and np.percentile(work, 95) <= 16.67),
        }
    finally:
        controller.close()


def main():
    """Always release audio/capture and persist only diagnostic scalar values."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--play-probes", action="store_true", required=True)
    parser.parse_args()
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    OUT.mkdir(parents=True, exist_ok=True)
    report = {"loopback": loopback(config)}
    (OUT / "loopback.json").write_text(
        json.dumps(report["loopback"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    report["software_render"] = render_performance(config, photo, scene)
    OUT.mkdir(parents=True, exist_ok=True)
    report["passed"] = all(result["passed"] for result in report.values())
    (OUT / "audio_render.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=True))
    pygame.quit()
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
