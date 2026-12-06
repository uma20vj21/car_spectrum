"""Native KH Dot Akihabara cells for both decks; uncovered symbols become _."""

import struct
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pygame

FONT = Path(__file__).resolve().parents[1] / "assets/dpx9000/KH-Dot-Akihabara-16.ttf"


def unicode_coverage(path):
    """Read real Unicode cmap entries; SDL metrics also describe missing boxes."""
    data = path.read_bytes()
    count = struct.unpack_from(">H", data, 4)[0]
    tables = {
        data[p : p + 4]: struct.unpack_from(">II", data, p + 8)
        for p in range(12, 12 + count * 16, 16)
    }
    offset, _length = tables[b"cmap"]
    subtables = struct.unpack_from(">H", data, offset + 2)[0]
    result = set()
    for index in range(subtables):
        platform, encoding, relative = struct.unpack_from(">HHI", data, offset + 4 + index * 8)
        if platform != 0 and not (platform == 3 and encoding in (1, 10)):
            continue
        start = offset + relative
        form = struct.unpack_from(">H", data, start)[0]
        if form == 4:
            segments = struct.unpack_from(">H", data, start + 6)[0] // 2
            end_at = start + 14
            begin_at = end_at + segments * 2 + 2
            delta_at, range_at = begin_at + segments * 2, begin_at + segments * 4
            for segment in range(segments):
                lo = struct.unpack_from(">H", data, begin_at + segment * 2)[0]
                hi = struct.unpack_from(">H", data, end_at + segment * 2)[0]
                delta = struct.unpack_from(">h", data, delta_at + segment * 2)[0]
                relative = struct.unpack_from(">H", data, range_at + segment * 2)[0]
                for code in range(lo, min(hi, 0xFFFE) + 1):
                    glyph = (
                        ((code + delta) & 0xFFFF)
                        if relative == 0
                        else struct.unpack_from(
                            ">H", data, range_at + segment * 2 + relative + (code - lo) * 2
                        )[0]
                    )
                    if glyph:
                        result.add(code)
        elif form == 12:
            groups = struct.unpack_from(">I", data, start + 12)[0]
            for group in range(groups):
                lo, hi, glyph = struct.unpack_from(">III", data, start + 16 + group * 12)
                result.update(range(lo + (glyph == 0), min(hi, 0x10FFFF) + 1))
    return frozenset(result)


class JapaneseText:
    """Render original 16-dot cells lazily with one fixed vertical origin."""

    def __init__(self):
        """Load the bundled OFL font without installing it on Windows."""
        pygame.font.init()
        self.font = pygame.font.Font(str(FONT), 16)
        self.coverage = unicode_coverage(FONT)
        self.cache = OrderedDict()
        calibration = self.font.render("調整モード", True, "white")
        mask = pygame.surfarray.array_alpha(calibration).T > 127
        self.top = int(np.where(mask.any(axis=1))[0][0])

    def glyph(self, char):
        """Return padded point rows, or None when the font has no such glyph."""
        if len(char) != 1 or ord(char) not in self.coverage:
            return None
        if char in self.cache:
            self.cache.move_to_end(char)
            return self.cache[char]
        raw = pygame.surfarray.array_alpha(self.font.render(char, True, "white")).T > 127
        cell = np.zeros((21, 16), bool)
        part = raw[self.top : self.top + 16, :16]
        cell[2 : 2 + part.shape[0], : part.shape[1]] = part
        rows = tuple("".join("1" if v else "0" for v in row) for row in cell)
        self.cache[char] = rows
        if len(self.cache) > 512:
            self.cache.popitem(last=False)
        return rows
