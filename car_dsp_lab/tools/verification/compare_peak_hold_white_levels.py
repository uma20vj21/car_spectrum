"""Measure the WHT-2 height change on causal PCM and the registered real display."""

import argparse
import hashlib
import importlib.util
import json

import numpy as np
from compare_circle_beams import start_worker
from compare_dpx9000_drumming import score
from compare_peak_hold import recorded_pcm, render_comparison, tick_recording
from review_peak_hold import (
    CLIPS,
    OUT,
    WHITE,
    WHITE_FIT_END,
    WHITE_REGION,
    white_evidence,
    white_profiles,
)

from car_dsp_lab.common.paths import PROJECT_ROOT

REPORT = OUT.with_name("peak_hold_white_levels")
BACKUP = PROJECT_ROOT / "backups/peak_hold_white_levels_before"


def load_backup(name):
    """Load the exact analyzer and height model used before this adjustment."""
    spec = importlib.util.spec_from_file_location(f"before_{name}", BACKUP / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def measure(session, pcm, count):
    """Collect renderer masks and physical heights on each camera timestamp."""
    engine, packet, clock, origin = session
    controller = engine.controller
    body, peaks, white = [], [], []
    unchanged = hashlib.sha256()
    for tick, heights in tick_recording(engine, packet, clock, origin, pcm, count):
        analyzer = controller.analyzer
        for values in (
            heights,
            controller.target,
            analyzer.surface,
            analyzer.atlas_motion_target,
            analyzer.dragon_target,
            controller.visual.red,
        ):
            unchanged.update(values.tobytes())
        if tick % 2 == 0:
            hold = controller.display.patterns.peak_hold
            body.append(np.floor(hold.body + 0.5))
            peaks.append(np.floor(hold.peaks + 0.5))
            white.append(controller.visual.white > 0)
    return (np.stack(body), np.stack(peaks), np.stack(white)), unchanged.hexdigest()


def compare(recorded, evidence, mask, frames):
    """Check height errors in two-dot steps and lit-dot agreement in the same area."""
    actual_body, actual_peak, actual_dots = recorded
    expected_body, expected_peak = evidence
    bands = slice(2, -2)
    height_error = np.abs(actual_body[frames, bands] - expected_body[frames, bands])
    return {
        "body_mean_absolute_steps": float(height_error.mean()),
        "body_within_one_step": float((height_error <= 1).mean()),
        "body_within_two_steps": float((height_error <= 2).mean()),
        "body_mean_absolute_steps_by_band": height_error.mean(axis=0).tolist(),
        "peak_mean_absolute_steps": float(
            np.abs(actual_peak[frames, bands] - expected_peak[frames, bands]).mean()
        ),
        "lit_dots": score(actual_dots[frames], mask[frames], WHITE_REGION),
    }


def main(metrics_only):
    """Compare both implementations with the same sensitivity, audio and video frames."""
    pcm = recorded_pcm(CLIPS["white"])
    with np.load(OUT / "white_cores.npz") as data:
        bounds = data["quad"]
        evidence = white_evidence(data["rgb"])
    profiles = white_profiles(evidence)
    mask = (evidence > 0) & WHITE
    before = start_worker(analyzer=1)
    after = start_worker(analyzer=1)
    try:
        prior = before[0].controller
        prior.analyzer = load_backup("reference_spectrum").ReferenceSpectrum(prior.config)
        prior.display.patterns.peak_hold = load_backup("dpx9000_peak_hold").PeakHoldWhite()
        old, old_others = measure(before, pcm, len(bounds))
        new, new_others = measure(after, pcm, len(bounds))
        assert old_others == new_others
        stages = {
            "all": slice(None),
            "early": slice(0, WHITE_FIT_END),
            "late": slice(WHITE_FIT_END, None),
        }
        metrics = {"native_frames": len(bounds), "unchanged_other_outputs": True}
        for stage, frames in stages.items():
            metrics[stage] = {
                "frames": len(mask[frames]),
                "before": compare(old, profiles, mask, frames),
                "after": compare(new, profiles, mask, frames),
            }
        report = json.dumps(metrics, indent=2) + "\n"
        print(report, flush=True)
        if not metrics_only:
            REPORT.mkdir(exist_ok=True)
            render_comparison("white", after[0], bounds, old[2], new[2], output=REPORT)
            (REPORT / "verification.json").write_text(report, encoding="utf-8")
    finally:
        before[0].controller.close()
        after[0].controller.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics-only", action="store_true")
    main(parser.parse_args().metrics_only)
