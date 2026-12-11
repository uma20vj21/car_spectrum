"""The twelve five-by-seven character blocks and the separate turning source icon."""

import json
from bisect import bisect_right
from collections import OrderedDict
from math import ceil

import numpy as np
import pygame

from car_dsp_lab.models.dpx770 import ASSETS, motion
from car_dsp_lab.processing.japanese_text import JapaneseText

SLOTS = 12
_SLOT_PITCH = 51.3
_SOURCE_CHANGES = (41, 47, 54, 60, 67, 73, 80, 86, 93, 99, 105, 112)
_SOURCE_POSES = (0, 1, 2, 3, 4, 5, 2, 3, 4, 5, 2, 1, 0)


def _emitter(pitch, color, bloom):
    extent = ceil(pitch * 3.8)
    y, x = np.mgrid[-extent : extent + 1, -extent : extent + 1] / pitch
    radius = x * x + y * y
    core = np.exp(-0.75 * ((x / 0.37) ** 4 + (y / 0.37) ** 4))
    edge = np.exp(-radius / (2 * 0.46**2))
    glow = np.exp(-radius / (2 * 1.8**2))
    rgb = core[..., None] * color + edge[..., None] * (20, 54, 55) + glow[..., None] * bloom
    return pygame.surfarray.make_surface(rgb.clip(0, 255).astype("uint8").swapaxes(0, 1))


class Header770:
    def __init__(self):
        data = json.loads((ASSETS / "characters.json").read_text(encoding="utf8"))
        bits = np.arange(7)[:, None]
        self.latin = {k: ((np.array(v) >> bits) & 1).astype(bool) for k, v in data.items()}
        self.japanese = JapaneseText()
        self.lines = OrderedDict()
        self.blocks = OrderedDict()
        self.dots = {
            8.55: _emitter(8.55, (136, 167, 154), (0, 14, 18)),
            4.275: _emitter(4.275, (136, 167, 154), (0, 14, 18)),
            11.7: _emitter(11.7, (5, 124, 205), (0, 4, 13)),
        }
        self.source = motion("source")
        self.water = motion("dolphin")

    def _line(self, text):
        text = text[:512]
        if text in self.lines:
            self.lines.move_to_end(text)
            return self.lines[text]
        fine = any(char not in self.latin for char in text)
        height = 16 if fine else 7
        chunks = []
        for char in text:
            if char in self.latin:
                cell = self.latin[char]
                if fine:
                    cell = np.pad(cell.repeat(2, 0).repeat(2, 1), ((1, 1), (0, 0)))
            else:
                rows = self.japanese.glyph(char) or self.japanese.glyph("_")
                cell = np.array([list(row) for row in rows[2:18]]) == "1"
            chunks.extend((cell, np.zeros((height, 2 if fine else 1), bool)))
        line = np.concatenate(chunks, axis=1)
        self.lines[text] = line
        if len(self.lines) > 32:
            self.lines.popitem(last=False)
        return line

    def _block(self, panel, mask, center, pitch):
        if not mask.any():
            return
        key = pitch, mask.shape, mask.tobytes()
        sprite = self.blocks.get(key)
        dot = self.dots[pitch]
        radius = dot.get_width() // 2
        if sprite is None:
            height, width = mask.shape
            sprite = pygame.Surface(
                (
                    ceil((width - 1) * pitch) + dot.get_width(),
                    ceil((height - 1) * pitch) + dot.get_height(),
                )
            )
            for row, column in zip(*np.nonzero(mask)):
                sprite.blit(
                    dot,
                    (round(column * pitch), round(row * pitch)),
                    special_flags=pygame.BLEND_RGB_ADD,
                )
            self.blocks[key] = sprite
            if len(self.blocks) > 384:
                self.blocks.popitem(last=False)
        else:
            self.blocks.move_to_end(key)
        panel.blit(
            sprite,
            (round(center[0]) - radius, round(center[1]) - radius),
            special_flags=pygame.BLEND_RGB_ADD,
        )

    def _text(self, panel, text, first, slots, age=0.0, always=False):
        if not text or slots <= 0:
            return
        line = self._line(text)
        fine = line.shape[0] == 16
        width, pitch = (12, 4.275) if fine else (6, 8.55)
        columns = np.arange(slots * width)
        if always or line.shape[1] > len(columns):
            elapsed = age if always else max(0, age - 0.65)
            gap = len(columns) if always else width * 2
            columns = (columns + int(elapsed * 66 / pitch)) % (line.shape[1] + gap)
        visible = np.zeros((line.shape[0], len(columns)), bool)
        inside = columns < line.shape[1]
        visible[:, inside] = line[:, columns[inside]]
        for i in range(slots):
            mask = visible[:, i * width : i * width + (width if fine else 5)]
            self._block(panel, mask, (172 + (first + i) * _SLOT_PITCH, 36 if fine else 41.5), pitch)

    def paint(self, panel, frame):
        tick = int(frame.display_age * 30) % 230
        pose = _SOURCE_POSES[bisect_right(_SOURCE_CHANGES, tick)]
        self._block(panel, self.source[pose], (36, 42), 11.7)
        clock_slots = min(8, len(frame.time_text))
        clock_start = SLOTS - clock_slots
        title_slots = clock_start - 1 if clock_slots else SLOTS
        if frame.dolphin_age is None:
            self._text(panel, frame.title, 0, title_slots, frame.title_age, frame.scroll_always)
        else:
            # Cross from end to end of the available blocks even when a clock is lit.
            scene = self.water[int(frame.dolphin_age * 15) % len(self.water)]
            indices = np.linspace(0, scene.shape[1] - 1, title_slots * 5).round().astype(int)
            strip = scene[:, indices]
            for i in range(title_slots):
                self._block(panel, strip[:, i * 5 : i * 5 + 5], (172 + i * _SLOT_PITCH, 41.5), 8.55)
        self._text(panel, frame.time_text, clock_start, clock_slots)
