"""Update the fixed drum kit and strike outlines from stable optical cores."""

import json

import numpy as np
from review_drumming_motion import OUT
from scipy.ndimage import binary_dilation

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.processing.dpx9000_geometry import WHITE, XX, YY

ASSETS = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000"
FIT_END = 192
DRUM_END = 264
STRIKE_ZONES = (
    (XX >= 2) & (XX <= 11) & (YY <= 9),
    (XX >= 49) & (XX <= 63) & (YY >= 10) & (YY <= 23),
)


def drum_face(radius):
    """Draw the analytic head used in the earlier Drumming comparison."""
    return ((XX - 31.5) / (0.94 * radius)) ** 2 + ((YY - (30.5 - radius)) / radius) ** 2 <= 1


def observed_motion(rgb, baseline, zones=STRIKE_ZONES):
    """Measure the head crown and two brief white accents on the recorded grid."""
    r, g, b = np.moveaxis(rgb, -1, 0)
    crown = (g > 154) & (g > r) & (g >= 0.92 * b) & WHITE
    height = crown[:, 5:12, 25:41].sum((1, 2))
    size = (height >= 24).astype(int) + (height >= 35)
    signal = g - 0.4 * r - 0.35 * b
    hits = (signal - baseline > 18) & (g > 157) & WHITE
    return size, [hits & zone for zone in zones]


def strike_baseline(rgb):
    """Estimate the fixed reflected colour at each site from low exposures."""
    r, g, b = np.moveaxis(rgb, -1, 0)
    return np.percentile(g - 0.4 * r - 0.35 * b, 30, axis=0)


def build():
    """Derive a common kit from quiet poses and correct only supported emitters."""
    measured = np.load(OUT / "observed.npz")
    rgb = measured["rgb"][:FIT_END]
    previous = json.loads((ASSETS / "musical_art.json").read_text(encoding="utf-8"))
    original = np.array([[int(c) for c in row] for row in previous["drumming"]])
    sizes, hits = observed_motion(rgb, strike_baseline(rgb))
    left, right = [mask.sum((1, 2)) for mask in hits]
    calm = (sizes == 0) & (left <= 3) & (right <= 8)
    votes = [measured[key][:FIT_END][calm].mean(0) for key in ("red", "white")]
    kit = np.zeros_like(original)
    for bit, support, keep in ((1, votes[0], 0.38), (2, votes[1], 0.24)):
        prior = original == bit
        nearby = binary_dilation(prior, iterations=2)
        stable = (prior & (support >= keep)) | (nearby & (support >= 0.86))
        # The bright reflection above the right plate is outside the kit.
        plate = (XX >= 46) & (YY >= 5) & (YY <= 8)
        if bit == 2:
            stable |= plate & (prior | (support >= 0.76))
            # The film clearly shows both stands. Their single-dot lines can
            # fall between camera samples; retain the continuous stencil.
            stands = ((XX <= 18) & (YY >= 16)) | ((XX >= 46) & (YY >= 9))
            stable |= prior & stands
        valid = WHITE if bit == 2 else ~WHITE
        kit[stable & valid & (YY < 31)] = bit

    # The face itself is rendered from its contour, including the moving hole.
    kit[drum_face(10.8)] = 0
    face_sweep = drum_face(13.0)
    # White spill around the shrinking face is plausible only when it repeats
    # at the same site in the calm frames.
    kit[(kit == 2) & face_sweep & (votes[1] < 0.82)] = 0
    strikes = []
    for changes, count in zip(hits, (left, right)):
        active = count >= np.percentile(count, 90)
        outline = (changes[active].mean(0) >= 0.52) & (kit != 2)
        strikes.append(np.argwhere(outline).tolist())
    data = {
        "version": 1,
        "source": {
            "recording": "2026-11-22 215810",
            "fps": 30,
            "fit_frames": [0, FIT_END - 1],
            "calm_exposures": int(calm.sum()),
        },
        "kit": ["".join(map(str, row)) for row in kit],
        "strikes_yx": strikes,
    }
    (ASSETS / "drumming.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(
        "calm",
        int(calm.sum()),
        "kit",
        [(kit == bit).sum() for bit in (1, 2)],
        "strikes",
        [len(points) for points in strikes],
    )


if __name__ == "__main__":
    build()
