"""Rebuild the four white contours from the optical cores of the Circle Beams recording."""

import argparse
import base64
import json
import zlib
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from investigate_circle_beams_overlap import (
    ASSET,
    BEFORE,
    CENTRE,
    decode,
    exterior_phases,
    first_pass,
    measure_camera,
)

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.processing.dpx9000_geometry import WHITE, XX, YY
from car_dsp_lab.processing.dpx9000_modes import DotSequence

BASELINE = PROJECT_ROOT / 'backups/circle_beams_contact_before_20261130.zip'
UNSPLIT = PROJECT_ROOT / 'backups/circle_beams_audio_before_20261129.zip'
START = (0, 3, 3, 3)
MEASURED = (53, 63, 50, 50)  # The remaining frames close an already tiny central ring.


def archived_asset(path):
    """Read the unchanged reference table from its backup."""
    with ZipFile(path) as archive:
        return json.loads(archive.read(ASSET))


def curvature(corner, poses, native):
    """Fit up to four curved outlines to the visible portion on this side of the panel."""
    centres = np.arange(-9, 33.1, .5)
    # Approximate centres of the recorded rings as they move in from the corner.
    baseline = np.interp(centres, [-9, -4, -2, 1, 5, 9, 14, 19, 22, 25, 28, 31, 33],
                         [-8, -5, -3, -2, 0, 1, 3, 6, 8, 10, 12, 14, 15])
    x, rise, tip, aspect = np.meshgrid(centres, np.arange(-2, 3), np.arange(13.5, 20, .5),
                                       (.84, .92, 1., 1.08, 1.16), indexing='ij')
    y = baseline[:, None, None, None] + rise
    ellipses = np.column_stack((x.ravel(), y.ravel(), (tip-y).ravel(), aspect.ravel()))
    ellipses = ellipses[ellipses[:, 2] >= 1.5]
    col = 64 - XX if corner % 2 else XX
    row = 30 - YY if corner >= 2 else YY
    outer = WHITE & (row < 14)
    tip_region = WHITE & (row >= 14) & (row <= 22)

    def distance(params, region):
        """Measure radial error in lattice cells at the observed emitter centres."""
        cx, cy, radius, stretch = params.T
        dx = (col[region] - cx[:, None]) / stretch[:, None]
        dy = row[region] - cy[:, None]
        return np.abs(np.hypot(dx, dy) - radius[:, None])

    def strokes(region):
        """Rasterise candidate outlines in blocks to bound the temporary workspace."""
        return np.concatenate([(distance(chunk, region) <= .70).astype(np.float32)
                               for chunk in np.array_split(ellipses, 32)])

    stems, tips = strokes(outer), strokes(tip_region)
    enough = stems.sum(axis=1) >= 3
    stems, tips, ellipses = stems[enough], tips[enough], ellipses[enough]
    actual = poses[:len(native), outer].astype(np.float32)
    remaining = actual.copy()
    extra_stem = stems.sum(1)[:, None] - stems @ actual.T
    extra_tip = tips.sum(1)[:, None] - tips @ native[:, tip_region].astype(np.float32).T
    penalty = 1.35 * extra_stem + 1.20 * extra_tip
    error = np.full((len(poses), CENTRE.sum()), 9., dtype=np.float32)
    for _ in range(4):
        gain = stems @ remaining.T - penalty
        for frame, best in enumerate(gain.argmax(0)):
            if gain[best, frame] > 1.75:
                remaining[frame, stems[best] > 0] = 0
                d = distance(ellipses[best:best + 1], CENTRE)[0]
                error[frame] = np.minimum(error[frame], d)
    return error


def attribute(previous, base, native, hardware, visible, phases):
    """Assign an ambiguous dot to the stroke that explains it across separate sightings."""
    groups, seen, possible, retained, distances = [], [], [], [], []
    for i, poses in enumerate(previous):
        example = native[START[i]:START[i] + MEASURED[i]]
        radial_error = curvature(i, poses, example)
        silhouette = poses.copy()
        silhouette[:, CENTRE] = False
        small = silhouette.sum((1, 2)) < 8
        silhouette[small] = poses[small]
        _, index = np.unique(silhouette.reshape(len(poses), -1), axis=0, return_inverse=True)
        groups.append(index + len(seen))
        for group in range(index.max() + 1):
            frames = np.flatnonzero(index == group)
            seen.append(np.isin(phases[:, i], frames))
            possible.append(poses[frames][:, CENTRE].any(0))
            retained.append(base[i][frames][:, CENTRE].any(0))
            distances.append(radial_error[frames].min(0))

    seen = np.asarray(seen, np.float32)
    possible = np.asarray(possible)
    distances = np.asarray(distances)
    reference, readable = hardware[:, CENTRE], visible[:, CENTRE]
    lit = seen @ (reference & readable).astype(np.float32)
    dark = seen @ (~reference & readable).astype(np.float32)
    owners = seen.T @ possible.astype(np.float32)
    alone = seen @ (reference & readable & (owners == 1)).astype(np.float32)
    accepted = np.asarray(retained) | (
        possible & ((distances <= .45) | ((alone >= 2) & (lit >= 4 * dark)))
        & ~((dark >= 2) & (dark > .45 * lit))
    )
    # For each still-missing dot, prefer the contour covering the most sightings
    # and penalise a proposed owner when the same pose was observed dark there.
    for _ in range(8):
        missing = reference & readable & ((seen.T @ accepted.astype(np.float32)) == 0)
        gain = seen @ missing.astype(np.float32) - 2.2 * dark - .20 * np.minimum(distances, 3.)
        gain[~possible | accepted] = -np.inf
        best = gain.argmax(axis=0)
        columns = np.flatnonzero(gain[best, np.arange(len(best))] > .35)
        if not columns.size:
            break
        accepted[best[columns], columns] = True
    output = [pose.copy() for pose in base]
    for i, group in enumerate(groups):
        output[i][:, CENTRE] |= accepted[group] & previous[i][:, CENTRE]
    return output


def main():
    """Write the calibrated artwork; reserve the final passage for verification."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', type=Path, default=Path.home() / 'Videos' /
                        'レコーディング 2026-11-29 210930.mp4')
    parser.add_argument('--out', type=Path, default=PROJECT_ROOT / ASSET)
    args = parser.parse_args()
    frames, _ = decode(args.video, (400, 208))
    hw, _, _, _, visible = measure_camera(frames, '210930')
    raw = archived_asset(BASELINE)
    baseline = [DotSequence(t).frames == 2 for t in raw['tracks']]
    split = [DotSequence(t) for t in archived_asset(BEFORE)['tracks']]
    native = DotSequence(archived_asset(UNSPLIT)['waves'][0]['dots']).frames[:66] == 2
    observed = np.r_[34:100, 124:201]
    phases = np.concatenate((first_pass(split), exterior_phases(hw[124:201], visible[124:201], split)))
    result = attribute([t.frames == 2 for t in split], baseline, native,
                       hw[observed], visible[observed], phases)
    for track, dots in zip(raw['tracks'], result, strict=True):
        packed = zlib.compress((dots.astype(np.uint8) * 2).tobytes(), 9)
        track['packed'] = base64.b85encode(packed).decode('ascii')
    args.out.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + '\n', 'utf-8', newline='\n')


if __name__ == '__main__':
    main()
