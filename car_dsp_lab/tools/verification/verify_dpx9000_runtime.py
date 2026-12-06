"""Exercise the real entry point without windows; optionally read PC loopback.

This tool never plays a test signal and never stores PCM. SDL dummy is confined
to these verification processes; it does not change the user's display settings.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
import pygame

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import MODE_NAMES
from car_dsp_lab.models.reference_config import load_reference

OUT = PROJECT_ROOT / "reports/reference_9000/effects_review"


def entrypoint():
    """Run the actual application, send real pipe packets, then request normal EOF."""
    path = PROJECT_ROOT / "logs/reference_9000.log"
    before = path.stat().st_size if path.exists() else 0
    environment = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    with open(PROJECT_ROOT / "logs/verify_dpx9000_child.log", "wb") as log:
        child = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "car_dsp_lab",
                "--reference-9000",
                "--no-audio",
                "--parent-pipe",
            ],
            cwd=PROJECT_ROOT,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        packet = {
            "event": "display_9000",
            "version": 1,
            "dsp_enabled": False,
            "eq": {"enabled": False, "name": "Flat", "gains": [0.0] * 9},
            "playback": {"known": False, "playing": False, "position_s": 0},
        }
        try:

            def wait_log(token, timeout=10):
                """Synchronise the test with readiness; the product stays one-way."""
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    if child.poll() is not None:
                        raise RuntimeError("Headless child exited before readiness")
                    if path.exists() and token in path.read_bytes()[before:].decode(
                        "utf-8", errors="replace"
                    ):
                        return
                    time.sleep(0.1)
                raise TimeoutError(f"No headless log event: {token}")

            wait_log("Reference ready")
            child.stdin.write((json.dumps(packet) + "\n").encode())
            child.stdin.flush()
            wait_log("EQ=Flat")
            packet["eq"] = {"enabled": True, "name": "User", "gains": [0, 0, 0, 4.5, 0, 0, 0, 0, 0]}
            child.stdin.write((json.dumps(packet) + "\n").encode())
            child.stdin.flush()
            time.sleep(1.3)
            child.stdin.close()
            code = child.wait(timeout=15)
        except BaseException:
            child.terminate()
            child.wait(timeout=5)
            raise
    with path.open("rb") as stream:
        stream.seek(before)
        text = stream.read().decode("utf-8", errors="replace")
    result = {
        "exit_code": code,
        "dummy_video": "driver=dummy" in text,
        "initial_state_received": "EQ=Flat" in text,
        "changed_state_received": "EQ=User" in text,
        "traceback": "Traceback" in text,
        "native_window_shown": False,
    }
    result["passed"] = (
        code == 0
        and result["dummy_video"]
        and result["initial_state_received"]
        and result["changed_state_received"]
        and not result["traceback"]
    )
    return result


def live_input():
    """Read shared-mode loopback into memory; retain only diagnostic numbers."""
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    c = ReferenceController(
        config, no_audio=False, character_scene=scene, output=Mock(no_audio=True)
    )
    report = {"pcm_saved": False, "audio_output_opened": False, "modes": []}
    try:
        c.display.action("skip")
        c.select("system")
        start = time.monotonic()
        while time.monotonic() - start < 1.5:
            c.tick()
            time.sleep(0.025)
        for index, name in enumerate(MODE_NAMES):
            c.display.state.analyzer = index
            c.display.state.custom = False
            maximum = 0.0
            lit = 0
            changed = set()
            t = time.monotonic()
            while time.monotonic() - t < 0.4:
                c.tick()
                maximum = max(maximum, float(c.target.max()))
                lit = max(lit, int((c.visual.red > 0).sum() + (c.visual.white > 0).sum()))
                changed.add((c.visual.red.tobytes(), c.visual.white.tobytes()))
                time.sleep(0.025)
            report["modes"].append(
                {
                    "name": name,
                    "maximum_band_strength": maximum,
                    "maximum_lit_cells": lit,
                    "distinct_states": len(changed),
                }
            )
        report["status"] = c.live_input.status
        report["captured_samples"] = c.live_input.history.written
        report["monitor_error"] = c.live_input.monitor.monitor_error
        report["signal_present"] = any(x["maximum_band_strength"] > 0.01 for x in report["modes"])
        report["all_modes_responded"] = all(x["maximum_lit_cells"] > 0 for x in report["modes"])
    finally:
        c.close()
    return report


def main():
    """Save integration results separately from deferred native-window review."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    result = {
        "entrypoint": entrypoint(),
        "native_window_review": "Separate review; see reports/reference_9000/review_revision/native/",
    }
    if args.live:
        result["live_input"] = live_input()
        (OUT / "live_input.json").write_text(
            json.dumps(result["live_input"], ensure_ascii=False, indent=2), encoding="utf-8"
        )
    elif (OUT / "live_input.json").exists():
        result["live_input"] = json.loads((OUT / "live_input.json").read_text(encoding="utf-8"))
        result["live_input_reused_from_previous_run"] = True
    (OUT / "runtime.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # Native PowerShell redirection can use cp932. Keep diagnostic stdout
    # ASCII-safe; the authoritative JSON file remains UTF-8.
    print(json.dumps(result, ensure_ascii=True))
    pygame.quit()
    return 0 if result["entrypoint"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
