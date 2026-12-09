"""Draw an original crosslight display in the existing Pygame receiver surface."""

from collections import OrderedDict
from math import pi, sin

import numpy as np
import pygame

from car_dsp_lab.processing.dpx770_spectrum import BANDS, FREQUENCIES, SEGMENTS
from car_dsp_lab.processing.japanese_text import FONT, unicode_coverage

SIZE = (960, 480)
_INK = (210, 249, 255)
_BLUE = (58, 171, 248)
_CYAN = (71, 211, 210)
_RED = (251, 104, 113)
_DARK_CELL = (27, 27, 48)
_SEATS = {
    "Front": (True, True, False, False),
    "Front Left": (True, False, False, False),
    "Front Right": (False, True, False, False),
    "Rear": (False, False, True, True),
    "All": (True, True, True, True),
}
_DOLPHIN = (
    "...........##.....",
    "...........###....",
    ".......#########..",
    ".....#############",
    "....###########...",
    "#######.#####.....",
    ".####....###......",
    ".##.......##......",
)


def _point(column, row):
    """Compress the small steps at the front and narrow the grid into depth."""
    z = row / SEGMENTS
    depth = 0.55 * z if z <= 1 / 3 else 0.55 / 3 + 1.225 * (z - 1 / 3)
    width = 802 - 195 * depth
    return round(480 + (column / (2 * BANDS) - 0.5) * width), round(426 - 260 * depth)


class View770:
    def __init__(self):
        # Keep text surfaces per renderer so selecting another deck releases them.
        self.font = pygame.font.Font(str(FONT), 16)
        self.coverage = unicode_coverage(FONT)
        self.texts = OrderedDict()
        self._cells = []
        for column in range(2 * BANDS):
            left = column + (0.13 if column % 2 == 0 else 0.07)
            right = column + (0.93 if column % 2 == 0 else 0.87)
            self._cells.append(
                [
                    (
                        _point(left, row + 0.14),
                        _point(right, row + 0.14),
                        _point(right, row + 0.74),
                        _point(left, row + 0.74),
                    )
                    for row in range(SEGMENTS)
                ]
            )
        self._rail = [pygame.Rect(182 + i * 25, 156, 18, 4) for i in range(24)]
        self.base = pygame.Surface(SIZE)
        self.base.fill((7, 9, 17))
        pygame.draw.rect(self.base, (15, 15, 28), (9, 8, 942, 464), border_radius=16)
        pygame.draw.rect(self.base, (31, 40, 58), (9, 8, 942, 464), width=1, border_radius=16)
        pygame.draw.line(self.base, (34, 45, 61), (32, 122), (928, 122))
        for column in self._cells:
            for cell in column:
                pygame.draw.polygon(self.base, _DARK_CELL, cell)
        for cell in self._rail:
            pygame.draw.rect(self.base, _DARK_CELL, cell)
        for band, label in enumerate(FREQUENCIES):
            left, y = _point(band * 2, 0)
            center, _ = _point(band * 2 + 1, 0)
            right, _ = _point(band * 2 + 2, 0)
            pygame.draw.line(self.base, (33, 117, 135), (left + 3, y + 16), (right - 3, y + 16))
            value = self._text(label, _CYAN)
            self.base.blit(value, value.get_rect(center=(center, y + 27)))

    def _text(self, text, color, scale=1):
        text = text[:256]
        key = text, color, scale
        if key in self.texts:
            self.texts.move_to_end(key)
            return self.texts[key]
        supported = "".join(char if ord(char) in self.coverage else "_" for char in text)
        value = self.font.render(supported, False, color)
        if scale > 1 and value.get_width() > 0:
            value = pygame.transform.scale(
                value, (value.get_width() * scale, value.get_height() * scale)
            )
        self.texts[key] = value
        if len(self.texts) > 64:
            self.texts.popitem(last=False)
        return value

    def _title(self, panel, frame):
        source = self._text(frame.source, _CYAN)
        panel.blit(source, (37, 26))
        box = pygame.Rect(36, 51, 888, 60)
        if frame.time_text:
            clock = self._text(frame.time_text, _BLUE)
            panel.blit(clock, clock.get_rect(midright=box.midright))
            box.w -= clock.get_width() + 24
        if frame.dolphin_age is not None:
            self._dolphin(panel, box, frame.dolphin_age)
            return
        line = self._text(frame.title, _INK, scale=2)
        if line.get_width() <= box.w and not frame.scroll_always:
            panel.blit(line, line.get_rect(center=box.center))
            return
        y = box.centery - line.get_height() // 2
        travel = line.get_width() + (box.w if frame.scroll_always else 50)
        elapsed = max(0, frame.title_age - 0.65) if not frame.scroll_always else frame.title_age
        offset = int(elapsed * 66) % travel
        clip = panel.get_clip()
        panel.set_clip(box)
        try:
            panel.blit(line, (box.left - offset, y))
            panel.blit(line, (box.left + travel - offset, y))
        finally:
            panel.set_clip(clip)

    @staticmethod
    def _dolphin(panel, box, age):
        elapsed = age % 5.0
        direction = -1 if int(age / 5.0) % 2 else 1
        progress = min(1.0, elapsed / 2.65)
        travel = min(box.w * 0.57, 418)
        water = box.bottom - 11
        for x in range(box.left + 10, box.right - 8, 12):
            shift = int(age * 8) % 7
            pygame.draw.rect(panel, _BLUE, (x + shift, water, 7, 2))
        if progress < 1:
            x = round(box.centerx + (progress - 0.5) * direction * travel)
            y = water + 2 - round(38 * sin(pi * progress))
            for row, dots in enumerate(_DOLPHIN):
                for col, dot in enumerate(dots):
                    dx = (col - len(dots) // 2) * direction
                    if dot == "#" and y + row * 3 < water - 2:
                        pygame.draw.rect(panel, _INK, (x + dx * 3, y + row * 3, 2, 2))
        for start, side in ((0.0, -1), (2.48, 1)):
            splash = elapsed - start
            if not 0 <= splash < 0.75:
                continue
            center = round(box.centerx + side * direction * travel * 0.48)
            for velocity in (-35, -18, 5, 26):
                x = center + round(velocity * splash)
                y = water + round(-64 * splash + 86 * splash * splash)
                pygame.draw.rect(panel, _INK, (x, y - 2, 2, 2))

    def _indicators(self, panel, frame):
        accent = _RED if frame.red_enabled else _BLUE
        status = (
            f"{'DSP' if frame.dsp_enabled else 'DIRECT'}   {'EQ' if frame.eq_enabled else 'FLAT'}"
        )
        header = self._text(status, accent)
        panel.blit(header, header.get_rect(topright=(921, 25)))
        panel.blit(self._text("ANG", accent), (28, 328))
        for part in range(7):
            y = 353 + part * 8
            pygame.draw.line(panel, _CYAN if part < 4 else accent, (30, y), (61 - part * 4, y), 2)
        panel.blit(self._text("POSI", accent), (870, 288))
        active = _SEATS.get(frame.position, _SEATS["All"])
        for seat, lit in enumerate(active):
            x, y = 876 + (seat % 2) * 24, 312 + (seat // 2) * 24
            pygame.draw.rect(panel, _INK if lit else _DARK_CELL, (x, y, 13, 12), 2, border_radius=3)
        if frame.attenuated:
            panel.blit(self._text("ATT", accent), (878, 378))

    def fitted(self, frame, size):
        panel = self.base.copy()
        if not frame.blackout:
            lighting = frame.crosslight
            for band, row in zip(*np.nonzero(lighting.blue | lighting.white)):
                white = lighting.white[band, row]
                color, glow = (_INK, (85, 116, 148)) if white else (_BLUE, (36, 63, 109))
                for column in (band * 2, band * 2 + 1):
                    shape = self._cells[column][row]
                    pygame.draw.lines(panel, glow, True, shape, 2)
                    pygame.draw.polygon(panel, color, shape)
            if lighting.back_rail:
                for cell in self._rail:
                    pygame.draw.rect(panel, _BLUE, cell)
            self._indicators(panel, frame)
            self._title(panel, frame)
        if size == SIZE:
            return panel
        scale = min(size[0] / SIZE[0], size[1] / SIZE[1])
        dims = tuple(max(1, round(value * scale)) for value in SIZE)
        scaled = pygame.transform.smoothscale(panel, dims)
        if dims == size:
            return scaled
        result = pygame.Surface(size)
        result.blit(scaled, scaled.get_rect(center=result.get_rect().center))
        return result
