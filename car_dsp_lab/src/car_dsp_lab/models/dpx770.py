"""Emitter positions on the 770MD glass, indexed from the back edge forwards."""

from functools import lru_cache
from pathlib import Path

import numpy as np

ASSETS = Path(__file__).resolve().parents[1] / "assets/dpx770"
FREQUENCIES = ("60", "120", "250", "500", "1k", "2k", "4k", "8k", "16k")
BANDS = len(FREQUENCIES)
ROWS, COLUMNS = 32, 24
ROW, COLUMN = np.indices((ROWS, COLUMNS))

# Spans of the fully lit Blue-6 drawing on p.41. Between blue rungs, the
# extra strips on either wing end in steps before the main nine pairs.
BLUE_SITES = np.zeros((ROWS, COLUMNS), dtype=bool)
BLUE_SITES[:2] = True
BLUE_SITES[2:7, 1:23] = True
BLUE_SITES[3:7:2, 3:21] = False
BLUE_SITES[7:10, 2:22] = True
BLUE_SITES[7:10:2, 3:21] = False
BLUE_SITES[10:17:2, 3:21] = True
BLUE_SITES[18:25:2, 5:19] = True
WHITE_SITES = ~BLUE_SITES & (COLUMN >= 3) & (COLUMN < 21)
BLUE_SITES.flags.writeable = WHITE_SITES.flags.writeable = False


@lru_cache(maxsize=4)
def motion(name):
    """Read only the requested on/off lamp masks, independent of photo files."""
    width = {"curtain": COLUMNS, "dolphin": 60, "source": 10, "eye": 24}[name]
    with np.load(ASSETS / "motion.npz", allow_pickle=False) as archive:
        masks = np.unpackbits(archive[name], count=width, axis=-1).astype(bool)
    masks.flags.writeable = False
    return masks
