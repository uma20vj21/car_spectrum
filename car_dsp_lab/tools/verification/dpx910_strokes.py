"""Build-time, one-dot text strokes; audio and runtime drawing do not thin pixels.

The two directional passes follow the Guo/Hall thinning conditions described in
the scikit-image reference implementation. This implementation evaluates the
neighbours directly instead of storing a copied lookup table:
https://github.com/scikit-image/scikit-image/blob/v0.25.2/skimage/morphology/_skeletonize.py
"""

import numpy as np
from scipy.ndimage import label


def pixels(pattern):
    """Decode readable 0/1 rows from a stored font bank."""
    return np.array([[v == "1" for v in row] for row in pattern], dtype=bool)


def encoded(mask):
    """Keep one readable 0/1 string per row in a generated font asset."""
    return ["".join("1" if point else "0" for point in row) for row in mask]


def thin_strokes(mask, *, keep_baseline=True):
    """Reduce thick strokes while keeping connected letters and isolated dots.

    Two alternating directions remove only removable edge dots. They protect
    holes and connections, unlike eroding every edge. The final position can be
    shifted down to retain the original typographic baseline.
    """
    result = np.asarray(mask, dtype=bool).copy()
    if not result.any() or not solid_squares(result).any():
        return result
    bottom = int(np.where(result.any(1))[0][-1])
    while True:
        before = int(result.sum())
        for direction in (0, 1):
            border = np.pad(result, 1)
            east = border[1:-1, 2:]
            ne = border[:-2, 2:]
            north = border[:-2, 1:-1]
            nw = border[:-2, :-2]
            west = border[1:-1, :-2]
            sw = border[2:, :-2]
            south = border[2:, 1:-1]
            se = border[2:, 2:]
            turns = (
                (~east & (ne | north)).astype(np.uint8)
                + (~north & (nw | west))
                + (~west & (sw | south))
                + (~south & (se | east))
            )
            paired_a = (east | ne).astype(np.uint8) + (north | nw) + (west | sw) + (south | se)
            paired_b = (ne | north).astype(np.uint8) + (nw | west) + (sw | south) + (se | east)
            neighbours = np.minimum(paired_a, paired_b)
            edge = ~((ne | north | ~se) & east) if direction == 0 else ~((sw | south | ~nw) & west)
            remove = (turns == 1) & (neighbours >= 2) & (neighbours <= 3) & edge
            result &= ~remove
        if int(result.sum()) == before:
            break
    if keep_baseline:
        shift = bottom - int(np.where(result.any(1))[0][-1])
        if shift:
            result = np.pad(result[:-shift], ((shift, 0), (0, 0)))
    return resolve_collisions(result)


def resolve_collisions(mask):
    """Remove dot-grid collisions locally, protecting long straight strokes.

    A second whole-letter thinning pass bends an already-sampled centreline.
    Only redundant corners of a solid 2x2 are considered here. Foreground
    connections and enclosed background holes must both remain unchanged.
    """
    result = np.asarray(mask, dtype=bool).copy()

    def straight_run(y, x, dy, dx):
        """Measure the full horizontal or vertical line through one dot."""
        total = 1
        for sign in (-1, 1):
            yy, xx = y + sign * dy, x + sign * dx
            while 0 <= yy < result.shape[0] and 0 <= xx < result.shape[1] and result[yy, xx]:
                total += 1
                yy, xx = yy + sign * dy, xx + sign * dx
        return total

    for _ in range(result.size):
        blocks = np.argwhere(solid_squares(result))
        if not len(blocks):
            break
        count = label(result, np.ones((3, 3), bool))[1]
        holes = label(~np.pad(result, 1))[1]
        changed = False
        for y, x in blocks:
            corners = [(int(y + dy), int(x + dx)) for dy, dx in ((0, 0), (0, 1), (1, 0), (1, 1))]
            corners.sort(
                key=lambda p: (max(straight_run(*p, 0, 1), straight_run(*p, 1, 0)), -p[0], -p[1])
            )
            for py, px in corners:
                result[py, px] = False
                if (
                    label(result, np.ones((3, 3), bool))[1] == count
                    and label(~np.pad(result, 1))[1] == holes
                ):
                    changed = True
                    break
                result[py, px] = True
            if changed:
                break
        if not changed:
            raise ValueError("A text junction needs a reviewed one-dot transcription.")
    return result


def solid_squares(mask):
    """Locate solid 2x2 blocks, which expose remaining thick text strokes."""
    return mask[:-1, :-1] & mask[1:, :-1] & mask[:-1, 1:] & mask[1:, 1:]
