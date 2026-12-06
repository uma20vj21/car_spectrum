"""Read the six visible Drumming poses from the registered 30 fps recording."""

import argparse
import json

import numpy as np
from build_dpx9000_effects import coordinates
from review_drumming_motion import OUT as ORIGINAL
from review_drumming_motion import decode, read_cores

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.processing.dpx9000_geometry import WHITE, XX, YY

OUT = PROJECT_ROOT / "reports/reference_9000/drumming_cymbals_20261123"
ASSET = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/drumming_poses.json"
FIT_END = 192
DRUM_END = 264
# Clear exposures of the six shapes, all before the separate verification section.
ANCHORS = {
    "rest": 173,
    "kick": 4,
    "toms": 121,
    "left_cymbal": 180,
    "right_strike": 59,
    "right_cymbal": 156,
}


def panel_bounds(quad):
    """Include the first physical row confirmed by the wipe and the unlit grid."""
    corners = []
    for x, y in ((0, -1 / 32), (1, -1 / 32), (1, 31 / 32), (0, 31 / 32)):
        py, px = coordinates(quad, 1, 1, (x, x, y, y))
        corners.append((px.item(), py.item()))
    return np.array(corners)


def lamp_masks(rgb):
    """Read the bright cores on each colour's lattice before enlarging the image."""
    return np.stack(((rgb[..., 0] >= 232) & ~WHITE, (rgb[..., 1] >= 215) & WHITE), axis=-3)


def measure():
    """Calibrate the panel separately from the art and read the native exposures."""
    source = decode()
    with np.load(ORIGINAL / "observed.npz") as original:
        bounds = np.stack([panel_bounds(quad) for quad in original["quad"]])
    rgb = np.stack([read_cores(frame, bound)[0] for frame, bound in zip(source, bounds)])
    r, g, b = np.moveaxis(rgb[DRUM_END:], -1, 0)
    bright_white = (g >= 225) & (g >= 0.9 * r) & (g >= 0.9 * b)
    parity_rate = np.count_nonzero(bright_white & WHITE) / np.count_nonzero(bright_white)
    if parity_rate < 0.94:
        raise ValueError("The photographed wipe no longer agrees with the white grid.")
    return source, bounds, rgb[:DRUM_END], float(parity_rate)


def pose_consensus(rgb):
    """Group by optical shape and use repeated exposures to reject codec noise."""
    brightness = np.where(WHITE, rgb[..., 1], rgb[..., 0])
    # Reject the brighter halos by checking where a core crosses the on/off gap.
    bits = lamp_masks(rgb)
    varied = (
        np.percentile(brightness[:FIT_END], 95, axis=0)
        - np.percentile(brightness[:FIT_END], 5, axis=0)
    ) > 36
    features = brightness[:, varied]
    anchors = features[list(ANCHORS.values())]
    for _ in range(2):
        distance = np.linalg.norm(features[:, None] - anchors, axis=-1)
        labels = distance.argmin(axis=1)
        members = [np.flatnonzero(labels[:FIT_END] == i) for i in range(len(anchors))]
        selected = [group[np.argsort(distance[group, i])][:16] for i, group in enumerate(members)]
        anchors = np.stack([np.median(features[group], axis=0) for group in selected])
    distance = np.linalg.norm(features[:, None] - anchors, axis=-1)
    labels = distance.argmin(axis=1)
    masks = lamp_masks(np.stack([np.median(rgb[group], axis=0) for group in selected]))
    return bits, masks, labels, selected


def tables(masks):
    """Round the white rim while preserving the measured red note inside it."""
    body = masks.copy()
    squared_distance = (XX - 33) ** 2 + (YY - 23) ** 2
    for label, (_, white) in zip(ANCHORS, body):
        hole = squared_distance <= (4.6 if label == "kick" else 3.5) ** 2
        white[squared_distance <= 36] = (WHITE & ~hole)[squared_distance <= 36]
    return body


def write_asset(body):
    """Write still dot tables indexed by pose, with no recording timeline."""
    poses = {
        label: ["".join(map(str, row)) for row in (red + 2 * white).astype(int)]
        for label, (red, white) in zip(ANCHORS, body)
    }
    data = {"version": 1, "poses": poses}
    ASSET.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-asset", action="store_true", help="Update the runtime pose tables")
    args = parser.parse_args()
    _, _, rgb, parity = measure()
    _, masks, labels, _ = pose_consensus(rgb)
    print(f"Wipe white parity {parity:.1%}, pose counts {np.bincount(labels).tolist()}")
    if args.write_asset:
        write_asset(tables(masks))
