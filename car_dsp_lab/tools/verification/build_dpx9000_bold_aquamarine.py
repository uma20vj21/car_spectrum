"""Build the approved EQ repairs and wipe-free Aquamarine red timeline.

Three scoped runtime assets are installed with --apply. The original
photographic readings and all other glyph/scene masters stay intact.
"""

import argparse
import base64
import json
import zlib

import numpy as np

from car_dsp_lab.common.paths import PROJECT_ROOT

ASSETS = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000"
OUT = PROJECT_ROOT / "reports/reference_9000/bold_aquamarine_20261115"


def encode(mask):
    """Store one fixed optical mask; do not grow or blur whole letters."""
    return ["".join("1" if v else "0" for v in row) for row in mask]


def build():
    """Repair four confirmed losses and exclude the entire recorded selection."""
    revision = json.loads((ASSETS / "review_art.json").read_text(encoding="utf-8"))
    mask = np.array([[v == "1" for v in row] for row in revision["header"]["bold_eq"]["rows"]])
    repairs = ((0, 24), (1, 24), (3, 24), (30, 19))
    for x, y in repairs:
        mask[y, x] = True
    bold = {
        "version": 1,
        "grid": [41, 26],
        "rows": encode(mask),
        "repaired_xy": repairs,
        "source": "Original eq_logo.png optical reading; weak edge losses checked against YouTube 153.6..156s",
        "note": "E bottom 3 pixels and Q isolated pinhole only. Keep cap, widths, counters and tail.",
    }
    raw = revision["sequences"]["red_5"]
    frames = np.frombuffer(zlib.decompress(base64.b85decode(raw["packed"])), np.uint8).reshape(
        raw["shape"]
    )
    normal = frames[6:].copy()
    # The last recorded normal pose is not a cyclic neighbour of the first.
    # Reflect the observed normal trajectory to retain continuity at both ends;
    # reverse timing is a declared approximation, never a factory-ROM claim.
    indices = list(range(6, len(frames))) + list(range(len(frames) - 2, 6, -1))
    reflected = frames[indices].copy()
    red = {
        "version": 1,
        "red_normal": {
            "source": "youtube",
            "start_s": raw["start_s"] + 6 / raw["fps"],
            "end_s": raw["end_s"],
            "fps": raw["fps"],
            "quad_xy": raw["quad_xy"],
            "shape": list(reflected.shape),
            "packed": base64.b85encode(zlib.compress(reflected.tobytes(), 9)).decode("ascii"),
            "source_frame_indices": indices,
            "excluded_selection_indices": list(range(6)),
            "timeline": "Observed normal poses forward then reverse; no discontinuous first/last jump",
            "uncertainty": "The return trajectory is a continuity approximation. Factory audio/phase law is unknown.",
        },
        "white_motion": "Audio-driven independent bubbles, not the 1.7-second movie table",
        "observed_radii": [3.05, 7.25],
        "observed_speeds_dots_per_second": [12, 18],
        "normal_red_point_range": [
            int((normal & 1 > 0).sum((1, 2)).min()),
            int((normal & 1 > 0).sum((1, 2)).max()),
        ],
    }
    hall = json.loads((ASSETS / "hall_header.json").read_text(encoding="utf-8"))
    hall_mask = np.array([[v == "1" for v in row] for row in hall["hall_rows"]])
    # These two disconnected specks are near the reflected-glass level
    # (G~206), not a missing stroke. Keep a's actual counter and all dimensions.
    for x, y in ((86, 42), (121, 54)):
        hall_mask[y, x] = False
    hall["hall_rows"] = encode(hall_mask)
    hall["isolated_noise_removed_xy"] = [[86, 42], [121, 54]]
    return bold, red, hall


def main():
    """Export review copies and optionally install only the scoped assets."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in zip(("bold_eq.json", "aquamarine.json", "hall_header.json"), build()):
        encoded = json.dumps(data, indent=2) + "\n"
        (OUT / name).write_text(encoded, encoding="utf-8")
        if args.apply:
            (ASSETS / name).write_text(encoded, encoding="utf-8")
    print(json.dumps({"installed": args.apply, "EQ_repairs": 4, "excluded_red_frames": 6}))


if __name__ == "__main__":
    main()
