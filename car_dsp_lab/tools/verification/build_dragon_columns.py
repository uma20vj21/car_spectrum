"""Infer a sparse 23-stroke layout from the supplied recording, without filling it."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
from prepare_dragon_x_reference import core_values, fit_grid

from car_dsp_lab.common.paths import PROJECT_ROOT

OUT = PROJECT_ROOT / "reports/reference_9000/dragon_realtime_20261117"
SOURCE = Path("C:/Users/34gtr/Videos/レコーディング 2026-11-17 211016.mp4")
ASSET = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/dragon_columns.json"


def observations():
    """Measure real cores in cropped native frames; never repair dark columns."""
    destination = OUT / "observed.npz"
    if destination.exists():
        with np.load(destination) as cached:
            if "extraction_version" in cached and int(cached["extraction_version"]) == 2:
                return {key: cached[key] for key in cached.files}
            retained = {key: cached[key] for key in cached.files}
        retained["red_previous_rule"] = retained["red"].copy()
        retained["red"] = red_cores(retained["rgb"])
        retained["extraction_version"] = 2
        np.savez_compressed(destination, **retained)
        return retained
    x0, y0, width, height = 470, 280, 620, 330
    quad = np.array([(489, 328), (993, 313), (1000, 569), (497, 582)], float) - [x0, y0]
    process = subprocess.Popen([
        "ffmpeg", "-v", "error", "-i", str(SOURCE), "-vf",
        f"format=rgb24,crop={width}:{height}:{x0}:{y0}:exact=1",
        "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ], stdout=subprocess.PIPE)
    red, white, colours, quads, records = [], [], [], [], []
    index = 0
    while raw := process.stdout.read(width * height * 3):
        if len(raw) != width * height * 3:
            raise RuntimeError("Incomplete native frame")
        rgb = np.frombuffer(raw, np.uint8).reshape(height, width, 3)
        try:
            quad, stats = fit_grid(rgb, quad, multistart=index == 0)
        except ValueError:
            stats = {"core_count": 0, "median_error_px": None}
        _, w, values = core_values(rgb, quad)
        r = red_cores(values)
        red.append(r)
        white.append(w)
        colours.append(values)
        quads.append(quad + [x0, y0])
        records.append({"index": index, "time_s": index / 30, **stats})
        index += 1
    if process.wait() or index != 285:
        raise RuntimeError("The supplied recording did not decode into 285 frames")
    np.savez_compressed(destination, red=red, white=white, rgb=colours, quad=quads,
                        extraction_version=2)
    (OUT / "camera_registration.json").write_text(json.dumps(records, indent=2) + "\n",
                                                   encoding="utf-8")
    return np.load(destination)


def red_cores(values):
    """Recognise measured red emitters whose bright centre clips to yellow.

    The supplied recording often saturates both R and G. Requiring R > G
    discards the actual bright core while retaining its dim red fringe.
    Blue separation and the physical red sites distinguish it from white.
    No neighbour is lit or copied into a dark site.
    """
    r, _, b = np.moveaxis(values, -1, 0)
    rows, cols = np.indices((32, 64))
    return (r > 145) & (r - b > 45) & ((rows + cols) % 2 == 1)


def constrained_layout(probability, totals):
    """Fit 23 centres while allowing a recording to expose adjacent positions.

    A video exposure can contain two consecutive transport positions. This
    two-cell observation footprint is not the width of an emitted stroke.
    The installed B bitmap still lights exactly one column per stroke.
    """
    period = len(probability)
    log_odds = np.log(np.clip(probability, .03, .97) /
                      np.clip(1 - probability, .03, .97)) * totals
    order = (np.arange(period)[:, None] + np.arange(89)[None, :]) % period
    rotated = log_odds[order]
    reward = rotated[:, :85] + rotated[:, 1:86]
    states = np.full((period, 85), -1e9)
    states[:, 0] = reward[:, 0]
    history = []
    for _ in range(22):
        previous = np.stack([
            np.pad(states[:, :-step], ((0, 0), (step, 0)), constant_values=-1e9)
            for step in (2, 3, 4)
        ])
        history.append(np.argmax(previous, axis=0))
        states = np.max(previous, axis=0) + reward
    # Bound the envelope near the observed panel width, but do not force a
    # 64-column span merely because the display itself has 64 columns.
    states[:, :59] = states[:, 73:] = -1e9
    origin, end = np.unravel_index(np.argmax(states), states.shape)
    starts = [int(end)]
    for step in reversed(history):
        end -= int(step[origin, end]) + 2
        starts.append(int(end))
    starts.reverse()
    footprint = np.zeros(period, bool)
    footprint[(origin + np.asarray(starts)) % period] = True
    footprint |= np.roll(footprint, 1)
    votes = probability * totals
    on = votes[footprint].sum() / totals[footprint].sum()
    off = votes[~footprint].sum() / totals[~footprint].sum()
    expected = np.where(footprint, on, off)
    likelihood = float((votes * np.log(expected) +
                        (totals - votes) * np.log(1 - expected)).sum())
    return likelihood, int(origin), starts


def fit_transport(observed):
    """Fit speed, repeat distance and layout using only even native frames."""
    indices = np.arange(6, 256, 2)
    presence = observed["red"][indices, :31].sum(axis=1) >= 3
    columns = np.arange(64)[None, :]
    best = None
    for speed in np.arange(28, 32.01, .25):
        for period in range(108, 125):
            positions = (columns - np.floor(indices[:, None] * speed / 30 + 1e-8).astype(int)) % period
            totals = np.bincount(positions.ravel(), minlength=period)
            votes = np.bincount(positions.ravel(), weights=presence.ravel(), minlength=period)
            probability = votes / np.maximum(totals, 1)
            score, origin, starts = constrained_layout(probability, totals)
            if best is None or score > best[0]:
                best = (score, float(speed), period, origin, starts, probability, votes, totals)
    return best


def main():
    """Write a traceable candidate; install only when the caller requests it."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    observed = observations()
    score, speed, period, origin, starts, probability, votes, totals = fit_transport(observed)
    span = starts[-1] + 1
    asset = {"version": 2, "native_shape": [32, 64], "count": 23,
             "height": 18, "width": 1, "pitch_reference": 2, "span": span, "starts": starts,
             "speed_columns_s": speed, "period_columns": period,
             "source": {"file": str(SOURCE), "sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                        "fps": 30, "fit_range_s": [.2, 8.5], "template_origin": origin,
                        "construction_frames": "Even native frames; odd frames reserved for comparison",
                        "width_decision": "User approved B: one vertical emitter column",
                        "method": "Joint transport/layout fit; two-position camera footprint; B emits one column",
                        "camera_footprint_columns": 2,
                        "red_core_rule": "R > 145, R-B > 45 on red sites; allow yellow clipped centres",
                        "search": {"speed_columns_s": [28, 32, .25], "period_columns": [108, 124],
                                   "last_start": [59, 72]},
                        "limits": "Layout and repeat phase inferred from footage; not a factory ROM bitmap"}}
    (OUT / "column_probability.json").write_text(
        json.dumps({"probability": probability.tolist(), "votes": votes.tolist(),
                    "totals": totals.tolist(), "score": score}, indent=2) + "\n", encoding="utf-8")
    (OUT / "dragon_columns_candidate.json").write_text(json.dumps(asset, indent=2) + "\n",
                                                       encoding="utf-8")
    if args.apply:
        ASSET.write_text(json.dumps(asset, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"starts": starts, "span": span, "speed_columns_s": speed,
                      "period_columns": period,
                      "pitch_gaps": (np.diff(starts) - 2).tolist(), "applied": args.apply}))


if __name__ == "__main__":
    main()
