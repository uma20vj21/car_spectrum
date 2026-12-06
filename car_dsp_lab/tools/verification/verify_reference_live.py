"""Exercise the real PC-output path. Captured music/PCM is never written to disk."""

import argparse
import json
import os
import time
from datetime import datetime

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame

from car_dsp_lab.audio.reference_audio import ReferenceOutput, read_wav, tone
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.common.runtime_logging import configure_logging
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer, ReferenceView


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=str, default="reports/reference_9000/live_revision")
    parser.add_argument("--window", action="store_true")
    args = parser.parse_args()
    logging = configure_logging(filename="reference_live_probe.log")
    folder = PROJECT_ROOT / args.output
    folder.mkdir(parents=True, exist_ok=True)
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    controller = ReferenceController(config, character_scene=scene)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    view = None
    if args.window:
        pygame.display.init()
        pygame.font.init()
        screen = pygame.display.set_mode((1280, 772))
        pygame.display.set_caption("DPX-9000MJ | 音声・描画検証")
        view = ReferenceView(renderer)
    frame_clock = pygame.time.Clock()
    timings, intervals, states = [], [], set()
    # Independent sound source: the controller receives only the Windows loopback.
    player = ReferenceOutput(volume=0.1)
    report = {"date": datetime.now().astimezone().isoformat(), "audio_saved": False, "cases": []}

    def advance(seconds):
        end = time.monotonic() + seconds
        previous = time.perf_counter()
        while time.monotonic() < end:
            started = time.perf_counter()
            controller.tick()
            states.add(controller.character_state)
            if view:
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        raise RuntimeError("Verification window closed before completion")
                view.draw(screen, controller)
                pygame.display.flip()
            else:
                renderer.fitted(
                    controller.analyzer.heights,
                    (1280, 640),
                    frame_step=controller.frame_step,
                    character_state=controller.character_state,
                )
            timings.append((time.perf_counter() - started) * 1000)
            frame_clock.tick(60)
            current = time.perf_counter()
            intervals.append((current - previous) * 1000)
            previous = current

    try:
        controller.select("system")
        advance(0.6)
        for mode, frequency in (
            ("tone_100", 100),
            ("tone_1000", 1000),
            ("tone_8000", 8000),
            ("wav", 1000),
        ):
            clip = (
                read_wav(PROJECT_ROOT / "reports/reference_9000/live_revision/test_1khz.wav")
                if mode == "wav"
                else tone(mode)
            )
            player.play(clip)
            advance(1.3)
            pcm = controller.live_input.window(config.fft_size)
            spectrum = np.abs(np.fft.rfft(pcm * np.hanning(len(pcm))[:, None], axis=0))
            observed = np.fft.rfftfreq(len(pcm), 1 / 48000)[np.mean(spectrum**2, axis=1).argmax()]
            expected_band = int(np.searchsorted(controller.analyzer.edges, frequency) - 1)
            actual_band = int(controller.analyzer.heights.argmax())
            report["cases"].append(
                {
                    "source": mode,
                    "tone_hz": frequency,
                    "observed_hz": float(observed),
                    "rms": float(np.sqrt(np.mean(pcm**2))),
                    "expected_band": expected_band,
                    "actual_band": actual_band,
                    "heights": controller.analyzer.heights.tolist(),
                    "frame_step": controller.frame_step,
                    "passed": abs(observed - frequency) < 20
                    and actual_band == expected_band
                    and controller.analyzer.heights.max() > 3,
                }
            )
            pygame.image.save(
                renderer.fitted(
                    controller.analyzer.heights,
                    (1280, 640),
                    frame_step=controller.frame_step,
                    character_state=controller.character_state,
                ),
                str(folder / f"pc_{mode}.png"),
            )
            player.stop()
            advance(0.5)
        advance(2.0)
        report["silence_heights"] = controller.analyzer.heights.tolist()
        report["silence_frame_step"] = controller.frame_step
        report["silence_passed"] = (
            not controller.analyzer.heights.any() and controller.frame_step == 0
        )
        source = controller.live_input
        report["endpoint"] = source.monitor.endpoint.name if source.monitor.endpoint else None
        report["capture_rate"] = source.monitor.capture_rate
        report["error"] = source.monitor.monitor_error
    finally:
        player.close()
        controller.close()
        report["worker_stopped"] = (
            controller.live_input is not None
            and not controller.live_input.monitor.thread.is_alive()
        )
        logging.close()
        if view:
            pygame.quit()
    report["upper_states_observed"] = len(states)
    report["render"] = {
        "real_window": bool(view),
        "includes_os_present": bool(view),
        "frames": len(timings),
        "median_ms": float(np.median(timings)),
        "p95_ms": float(np.percentile(timings, 95)),
        "max_ms": max(timings),
        "mean_fps": 1000 / float(np.mean(intervals)),
    }
    report["passed"] = bool(
        all(c["passed"] for c in report["cases"])
        and len(report["cases"]) == 4
        and report["silence_passed"]
        and report["worker_stopped"]
        and report["error"] is None
        and len(states) > 50
    )
    (folder / "windows_loopback.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=lambda b: bool(b)),
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=True, indent=2, default=lambda b: bool(b)))
    if not report["passed"]:
        raise SystemExit("Windows loopback verification failed; see windows_loopback.json")


if __name__ == "__main__":
    main()
