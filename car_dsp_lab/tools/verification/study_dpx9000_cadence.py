"""Estimate adjacent-frame motion from the retained, camera-registered camel video.

This is an observation aid, not a recovered device refresh clock. Interpolated
video and camera jitter can blur plateaus; retain correlations with estimates.
"""

import argparse
import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT


def main():
    """Track stable torso pixels while excluding the most variable legs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true", help="Check a separate 7..10s window")
    args = parser.parse_args()
    root = PROJECT_ROOT / "reports/reference_9000"
    with np.load(root / "character_study/registered_upper.npz") as source:
        frames = source["frames"][: 300 if args.validation else 210]
    gray = np.minimum(frames[..., 1], frames[..., 2]).astype(float)
    backdrop = np.percentile(gray[::7], 15, axis=0)
    moving = gaussian_filter(np.maximum(0, gray - backdrop), (0, 0.6, 0.6))
    results = []
    for i in range(211 if args.validation else 1, len(moving)):
        cx = 695 - 61.2 * (i - 1) / 30
        yy, xx = np.meshgrid(
            np.arange(27, 57), np.arange(round(cx) - 62, round(cx) + 63), indexing="ij"
        )
        a = moving[i - 1, yy, xx]
        a = a - a.mean()
        best = (-1, None, None)
        # A held pose can jump several dots. A narrow one-dot search would
        # incorrectly register the old position when such a jump occurs.
        for dx in np.arange(-40, 10.01, 0.5):
            for dy in (-1, 0, 1):
                b = map_coordinates(moving[i], [yy + dy, xx + dx], order=1)
                b = b - b.mean()
                corr = float(np.sum(a * b) / max(1e-9, np.sqrt(np.sum(a * a) * np.sum(b * b))))
                if corr > best[0]:
                    best = (corr, float(dx), float(dy))
        results.append(
            {"frame": i, "time_s": i / 30, "dx": best[1], "dy": best[2], "correlation": best[0]}
        )
    good = [v for v in results if v["correlation"] >= 0.9]
    dx = np.array([v["dx"] for v in good])
    jumps = [v for v in results if v["dx"] < -12]
    intervals = np.diff([v["time_s"] for v in jumps])
    period = float(np.mean(intervals))
    pitch = 6.65 * 1024 / 1752
    output = {
        "source": "Retained CARTUNE 2X1z2GKzMm first video, 30 Hz registered analysis cache",
        "analysis": "Adjacent torso correlation; -40..10 pixel x search in 0.5 pixel steps and 1 pixel y search",
        "registered_dot_pitch_px": pitch,
        "samples": len(results),
        "high_correlation_samples": len(good),
        "dx_histogram": {str(v): int(np.sum(dx == v)) for v in sorted(set(dx))},
        "near_hold_fraction": float(np.mean(abs(dx) <= 0.5)) if len(dx) else None,
        "scope": "Video-domain estimates. Neither repeated source frames nor display multiplex flicker prove hardware timing.",
        "major_jumps": jumps,
        "major_jump_interval_mean_s": period,
        "major_jump_interval_std_s": float(np.std(intervals)),
        "major_jump_interval_range_s": [float(intervals.min()), float(intervals.max())],
        "median_major_jump_dots": float(np.median([-v["dx"] for v in jumps]) / pitch),
        "interpretation": "About one half-second pose/position hold. Eight-dot jumps are a calibration candidate, not a recovered hardware clock. Registration and changing silhouettes affect displacement.",
        "samples_detail": results,
    }
    output["window_s"] = [7, 10] if args.validation else [0, 7]
    output["held_step_s"] = 0.495
    output["maximum_period_difference_s"] = float(max(abs(intervals - 0.495)))
    path = root / (
        "expanded_study/camel_cadence_validation.json"
        if args.validation
        else "expanded_study/camel_cadence.json"
    )
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.validation:
        print(
            json.dumps(
                {k: v for k, v in output.items() if k != "samples_detail"}, ensure_ascii=False
            )
        )
        return
    pygame.font.init()
    font = pygame.font.SysFont("meiryo", 15)
    sheet = pygame.Surface((3 * 650, 4 * 300))
    sheet.fill((4, 6, 10))
    samples = [2, 7, 12, 13, 14, 15, 22, 27, 28, 29, 30, 35]
    for i, index in enumerate(samples):
        # A fixed registered viewport makes a held position and a jump visible.
        clip = frames[index, 10:94, 560:770]
        view = pygame.surfarray.make_surface(clip.transpose(1, 0, 2))
        left, top = i % 3 * 650, i // 3 * 300
        sheet.blit(
            font.render(f"{index / 30:.3f}s / CFR frame {index}", True, (215, 231, 239)),
            (left + 8, top + 5),
        )
        sheet.blit(pygame.transform.scale(view, (630, 252)), (left + 8, top + 34))
    pygame.image.save(sheet, str(root / "expanded_study/camel_steps.png"))
    pygame.quit()
    print(
        json.dumps({k: v for k, v in output.items() if k != "samples_detail"}, ensure_ascii=False)
    )


if __name__ == "__main__":
    main()
