"""Install the approved optical Hall master independently of DSP scene tables.

The source candidate is a registered, denoised multi-exposure reading. Bitmap
pixels describe that optical silhouette, not a claim about factory font ROM.
"""

import argparse
import json

import numpy as np

from car_dsp_lab.common.paths import PROJECT_ROOT

SOURCE = PROJECT_ROOT / "reports/reference_9000/hall_header_20261113/candidate.json"
TARGET = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/hall_header.json"


def build(candidate):
    """Remove isolated optical noise and reuse one measured lowercase-l master."""
    raw = np.array([[v == "1" for v in row] for row in candidate["hall_rows"]])
    mask = np.zeros_like(raw)
    bounds = sorted(candidate["letter_component_bounds_xywh"])
    for x, y, width, height in bounds:
        mask[y : y + height, x : x + width] = raw[y : y + height, x : x + width]
    # Both l letters have the same cap and dimensions. Use the right-hand
    # exposure as the common shape instead of baking glass variations into l.
    x, y, width, height = bounds[-1]
    master = raw[y : y + height, x : x + width]
    first_x, first_y, first_w, first_h = bounds[-2]
    if (first_w, first_h) != (width, height):
        raise ValueError("The two l readings need equal optical bounds.")
    mask[first_y : first_y + height, first_x : first_x + width] = master
    return {
        "version": 1,
        "source": "Approved Hall header candidate; registered YouTube iz669ZA5A7g exposures",
        "source_times_s": candidate["source_times_s"],
        "symbol_quad_xy": candidate["symbol_quad_xy"],
        "symbol_grid": candidate["symbol_grid"],
        "symbol_rows": candidate["symbol_rows"],
        "hall_bitmap_grid": candidate["hall_bitmap_grid"],
        "hall_rows": ["".join("1" if v else "0" for v in row) for row in mask],
        "letter_bounds_xywh": dict(zip(("H", "a", "l_left", "l_right"), bounds)),
        "l_master": "l_right",
        "limitations": (
            "Optical master, not physical dot counts or manufacturer ROM. "
            "The two source l exposures differ; one common glyph is used. "
            "Factory 99% identity cannot be established from these images."
        ),
    }


def main():
    """Require --apply for the one runtime asset; never rewrite source evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    result = build(json.loads(SOURCE.read_text(encoding="utf-8")))
    if args.apply:
        TARGET.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"installed": args.apply, "grid": result["symbol_grid"]}))


if __name__ == "__main__":
    main()
