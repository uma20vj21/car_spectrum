"""Play three quiet probes through the current default output and read loopback.

Requires --play-probes. Audio is held only in memory, never recorded to a file.
The app's real capture/analyser/display path verifies WHT-2 and WHT-10; this is
an input-route test, not a measurement of the factory DSP or response law.
"""

import argparse
import json
import os
import time
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np

from car_dsp_lab.audio.reference_audio import ReferenceOutput, tone
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.reference_config import load_reference


def follow(controller, seconds):
    """Let the actual loopback buffer and attack/release settle in real time."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        controller.tick()
        time.sleep(1 / 60)


def main():
    """Bound the audible run and always close playback and the capture thread."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--play-probes", action="store_true", required=True)
    parser.parse_args()
    config, _ = load_reference()
    controller = ReferenceController(config, no_audio=False, output=Mock(no_audio=True))
    output = ReferenceOutput(False, volume=0.08)
    report = {"probe_volume": 0.08, "pcm_saved": False, "cases": []}
    try:
        controller.display.action("skip")
        controller.select("system")
        for frequency in (100, 1000, 8000):
            output.play(tone(f"tone_{frequency}"))
            controller.display.state.custom = True
            controller.display.state.red = 11
            controller.display.state.white = 1
            follow(controller, 0.85)
            expected = int(np.searchsorted(controller.analyzer.edges, frequency, side="right") - 1)
            observed = int(np.argmax(controller.target))
            mountain = controller.visual.white.copy()
            surface = controller.analyzer.surface.copy()
            controller.display.state.white = 9
            follow(controller, 0.55)
            bars = controller.visual.white
            start = config.band_column(expected)
            width = int(np.count_nonzero(bars[:, start : start + 4].any(axis=0)))
            gaps = [config.band_column(i) + 4 for i in range(11)]
            row = {
                "frequency_hz": frequency,
                "expected_band": expected,
                "observed_band": observed,
                "strength": float(controller.target[expected]),
                "wht10_dominant_width": width,
                "gaps_unlit": not bars[:, gaps].any(),
                "wht2_lit_cells": int(mountain.sum()),
                "surface_columns": len(surface),
                "surface_finite": bool(np.isfinite(surface).all()),
            }
            row["passed"] = (
                expected == observed
                and row["strength"] > 0.01
                and width == 4
                and row["gaps_unlit"]
                and row["wht2_lit_cells"] > 0
                and row["surface_finite"]
            )
            report["cases"].append(row)
        report["endpoint_status"] = controller.live_input.status
        output.stop()
        follow(controller, 2.2)
        report["silent_white_cells"] = int(controller.visual.white.sum())
        report["passed"] = (
            all(row["passed"] for row in report["cases"]) and report["silent_white_cells"] == 0
        )
    finally:
        output.close()
        controller.close()
    target = PROJECT_ROOT / "reports/reference_9000/followup/native/three_tone_loopback.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
