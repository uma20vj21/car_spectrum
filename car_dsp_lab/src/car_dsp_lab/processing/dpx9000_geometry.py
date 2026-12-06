"""Rasterise complete shapes on the physical, alternating red/white emitters."""

import numpy as np

YY, XX = np.indices((32, 64))
WHITE = (XX + YY) % 2 == 0
_ROOM_REAR_ROW = 18
_ROOM_LEFT_SEAM = 29 - YY
_ROOM_RIGHT_SEAM = 35 + YY


def transform(mask, *, bit=2, cx=31.5, cy=15.5, scale=1.0, sy=None, dx=0.0, dy=0.0):
    """Inverse-sample the diagonal emitter lattice, avoiding scattered point moves.

    Each destination queries the source shape. Enlargements therefore remain
    filled, and dark holes move with their surrounding artwork.
    """
    sy = scale if sy is None else sy
    x = (XX - cx - dx) / scale + cx
    y = (YY - cy - dy) / sy + cy
    parity = 0 if bit == 2 else 1
    u = np.rint((x + y - parity) / 2).astype(int)
    v = np.rint((x - y - parity) / 2).astype(int)
    ix, iy = u + v + parity, u - v
    valid = (ix >= 0) & (ix < 64) & (iy >= 0) & (iy < 32)
    valid &= WHITE if bit == 2 else ~WHITE
    result = np.zeros((32, 64), np.float32)
    result[valid] = mask[iy[valid], ix[valid]]
    return result


def room_boundaries():
    """Keep the measured back-wall, floor and side-wall seams continuously dark."""
    upper = (YY <= _ROOM_REAR_ROW) & ((abs(XX - 11) <= 1) | (abs(XX - 53) <= 1))
    horizontal = (YY == _ROOM_REAR_ROW) & (XX >= 10) & (XX <= 54)
    lower = (YY >= _ROOM_REAR_ROW) & (
        (abs(XX - _ROOM_LEFT_SEAM) <= 1) | (abs(XX - _ROOM_RIGHT_SEAM) <= 1)
    )
    return upper | horizontal | lower


def room_surfaces():
    """Build full-brightness red poses from the floor to the top of the panel."""
    height = np.arange(_ROOM_REAR_ROW + 2)[:, None, None]
    inside = (XX + height > _ROOM_LEFT_SEAM + 1) & (XX - height < _ROOM_RIGHT_SEAM - 1)
    rows = (YY + height > _ROOM_REAR_ROW) & (YY < 31)
    return (rows & inside & ~room_boundaries() & ~WHITE).astype(np.float32)
