"""Build Club Disco's fixed artwork and observed changing light layers.

The enhanced photo supplies a repaired integer master. Even video frames guide
motion; odd frames are reserved for the independent rendered-frame review.
No PCM or photographic movie is shipped with the runtime asset.
"""

import base64
import hashlib
import json
import os
import subprocess
import zlib

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
from build_dpx9000_effects import coordinates
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT

OUT = PROJECT_ROOT / "reports/reference_9000/mjh_headphones/build"
ASSET = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/club_disco.json"
MASTER = OUT.parent / "headphones_corrected.json"
QUAD = [(677.1, 375.5), (1225.25, 375.5), (1225.25, 654.35), (677.1, 654.35)]
START = 96.3
ENTRY_FRAMES = 14
YY, XX = np.indices((32, 64))
WHITE = (XX + YY) % 2 == 0


def trace():
    """Read warm white emitters on their known checker sites, not red glow."""
    y, x = coordinates(QUAD, 64, 32)
    y, x = y - 360, x - 660
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-ss",
        str(START),
        "-i",
        str(OUT.parents[1] / "expanded_study/youtube.mp4"),
        "-t",
        "3.4",
        "-vf",
        "format=rgb24,crop=590:320:660:360:exact=1",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    decoded = subprocess.run(command, capture_output=True, check=True)
    originals = np.frombuffer(decoded.stdout, np.uint8).reshape(-1, 320, 590, 3)
    cells = []
    for original in originals:
        smooth = gaussian_filter(original.astype(float), (0.35, 0.35, 0))
        samples = [
            np.stack(
                [map_coordinates(smooth[..., c], [y + dy, x + dx], order=1) for c in range(3)], -1
            )
            for dy, dx in ((0, 0), (-1.2, 0), (1.2, 0), (0, -1.2), (0, 1.2))
        ]
        r, g, b = np.moveaxis(np.max(samples, 0), -1, 0)
        white = WHITE & (g > 175) & (b > 150) & (g >= r * 0.8) & (b >= r * 0.75)
        red = ~WHITE & (r > 195) & (r - g > 20) & (r - b > 45)
        cells.append(red.astype(np.uint8) | (white.astype(np.uint8) << 1))
    return np.asarray(cells), {
        "source": "youtube",
        "start_s": START,
        "end_s": 99.7,
        "fps": 30,
        "source_uncertainty_s": 1 / 30,
        "quad_xy": QUAD,
        "white_core_threshold": "G>175,B>150,G>=0.8R,B>=0.75R; white sites only",
        "red_core_threshold": "R>195,R-G>20,R-B>45; red sites only",
    }


def packed(frames, fps):
    """Encode binary red/white cells using the existing bounded sequence codec."""
    frames = np.asarray(frames, np.uint8)
    return {
        "shape": list(frames.shape),
        "fps": fps,
        "packed": base64.b85encode(zlib.compress(frames.tobytes(), 9)).decode("ascii"),
    }


def main():
    """Reconstruct invariant silhouettes and export train/holdout provenance."""
    OUT.mkdir(parents=True, exist_ok=True)
    master_data = json.loads(MASTER.read_text(encoding="utf-8"))
    master = np.asarray([[int(v) for v in row] for row in master_data["rows"]], np.uint8)
    observed, source = trace()
    observed[:, WHITE] &= 2
    observed[:, ~WHITE] &= 1
    training = observed[::2]
    normal = training[ENTRY_FRAMES // 2 :]
    red, white = (normal & 1) > 0, (normal & 2) > 0
    # A diagonal white wash is a real transient, not a permanent contour.
    stable = white.sum((1, 2)) < 420
    white_frequency = white[stable].mean(0)
    red_frequency = red[stable].mean(0)
    # The photo is one pose. Mic highlights and cable lights also change;
    # forcing that entire pose into every frame creates spurious white dots.
    # Repair only invariant emitters, retaining every observed variant pose.
    fixed_white = (master == 2) & (white_frequency >= 0.95)
    fixed_red = (master == 1) & (red_frequency >= 0.8)
    repaired = training.copy()
    edges = []
    for index, cells in enumerate(repaired):
        if index < ENTRY_FRAMES // 2:
            # A curtain column contains all 16 white emitters. Fill its
            # understood plane, rather than copying exposure holes.
            support = ((cells & 2) > 0).sum(0) >= 7
            left, right = 0, 64
            while left < 32 and support[left]:
                left += 1
            while right > 32 and support[right - 1]:
                right -= 1
            closed = (XX[0] < left) | (XX[0] >= right)
            edges.append([left, right])
            cells[:, closed] = np.where(WHITE[:, closed], 2, 1)
            visible = ~closed[None, :]
        else:
            visible = np.ones((32, 64), bool)
        cells[fixed_white & visible] = 2
        cells[fixed_red & visible] = 1
    entry = repaired[: ENTRY_FRAMES // 2]
    motion = repaired[ENTRY_FRAMES // 2 :]
    # The full corrected user master remains a reviewable canonical input.
    # Rest uses one verified unflashed pose; silence cannot flicker.
    rest = motion[0].copy()
    asset = {
        "version": 1,
        "name": "Club Disco",
        "sound_field": "k_club",
        "scope": "Observed shape and order; audio response and 60Hz intermediate timing approximate",
        "master": packed(master[None], 1),
        "rest": packed(rest[None], 1),
        "entry": packed(entry, 15),
        "entry_edges": edges + [[0, 64]],
        "motion": packed(motion, 15),
        "source": {
            **{k: v for k, v in source.items() if k not in ("packed", "shape")},
            "video_id": "iz669ZA5A7g",
            "training_source_indices": list(range(0, len(observed), 2)),
            "holdout_source_indices": list(range(1, len(observed), 2)),
            "motion_start_s": START + ENTRY_FRAMES / 30,
            "master_sha256": hashlib.sha256(MASTER.read_bytes()).hexdigest(),
            "video_sha256": hashlib.sha256(
                (OUT.parents[1] / "expanded_study/youtube.mp4").read_bytes()
            ).hexdigest(),
        },
    }
    assert not (repaired[:, WHITE] & 1).any()
    assert not (repaired[:, ~WHITE] & 2).any()
    ASSET.write_text(json.dumps(asset, ensure_ascii=False, indent=2), encoding="utf-8")
    # Keep only the small raw point table for reproducible diagnostics.
    np.savez_compressed(OUT / "observed_cells.npz", cells=observed)
    (OUT / "build.json").write_text(
        json.dumps(
            {
                "source_frames": len(observed),
                "training_frames": len(training),
                "entry_frames": len(entry),
                "motion_frames": len(motion),
                "fixed_white_points": int(fixed_white.sum()),
                "fixed_red_points": int(fixed_red.sum()),
                "runtime_bytes": ASSET.stat().st_size,
                "source": asset["source"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Club Disco asset: {len(entry)} entry / {len(motion)} motion poses")


if __name__ == "__main__":
    main()
