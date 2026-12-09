"""Animate the selected clear skin while retaining its literal fixed artwork."""

import hashlib
import json
import logging

import numpy as np
import pygame
from scipy.ndimage import gaussian_filter


def att_lamp(image, *, low, full):
    """Light the existing ATT strokes and retain the surrounding off pixels."""
    pixels = pygame.surfarray.array3d(image)
    strength = np.clip((pixels[..., 1].astype(float) - low) / (full - low), 0, 1)
    strength = np.clip(strength + 0.2 * gaussian_filter(strength, 1.2), 0, 1)
    light = np.rint(strength[..., None] * (255, 211, 44))
    return pygame.surfarray.make_surface(np.maximum(pixels, light).astype(np.uint8))


class Canvas910:
    """Keep selected-image pixels independent of the live text and lamp state."""

    def __init__(self, profile):
        """Load validated source geometry and construct independent light layers."""
        self.data = json.loads((profile.folder / "selected_skin.json").read_text(encoding="utf-8"))
        data = self.data
        path = profile.folder / data["file"]
        self.source = pygame.image.load(str(path)).convert(32)
        self.size = self.source.get_size()
        if (
            data.get("version") != 1
            or list(self.size) != data["canvas"]
            or hashlib.sha256(path.read_bytes()).hexdigest() != data["sha256"]
            or len(data["cells"]) != 468
            or {(r, c) for r, c, *_ in data["cells"]}
            != {(r, c) for r in range(26) for c in range(18)}
            or any(len(data["sides"][side]) != 17 for side in ("left", "right"))
        ):
            raise ValueError("DPX-910MDの選択画像と座標データが一致しません。")
        self.base = self.source.copy()
        self.base.fill((0, 0, 0), data["info_clear_rect"])
        # Repeat only empty, photographed dot grid; never retain FM2/78.0 text.
        tile = self.source.subsurface(data["blank_grid_tile"])
        grid = pygame.Surface(data["info_rect"][2:])
        for y in range(0, grid.get_height(), tile.get_height()):
            for x in range(0, grid.get_width(), tile.get_width()):
                grid.blit(tile, (x, y))
        self.base.blit(grid, data["info_rect"][:2])
        self.lamps = {}
        for name, rect in data["lamps"].items():
            self.lamps[name] = self._lamp(rect, starts_unlit=name == "att")
        self.sides = {
            side: [self._lamp(rect) for rect in rectangles]
            for side, rectangles in data["sides"].items()
        }
        self.cells = []
        for row, col, x, y, w, h in data["cells"]:
            # Emission uses the measured segment silhouette, without enlarging
            # it into adjacent rows. Only a small optical halo extends outside.
            rect = pygame.Rect(x - 3, y - 3, w + 6, h + 6)
            values = pygame.surfarray.array3d(self.source.subsurface(rect)).mean(2)
            strength = np.clip((values - 12) / 48, 0, 1)
            strength = np.clip(strength + 0.25 * gaussian_filter(strength, 1.2), 0, 1)
            color = profile.approx["cell_colors"][0 if row < 13 else 1 if row < 15 else 2]
            sprite = pygame.surfarray.make_surface(
                np.rint(strength[..., None] * color).astype(np.uint8)
            )
            self.cells.append((row, col, sprite, rect))
        self._prepared_size = self._prepared = None
        logging.getLogger(__name__).info(
            "910 selected skin loaded; canvas=%sx%s; source_sha256=%s; literal fixed artwork",
            *self.size,
            data["sha256"],
        )

    def _lamp(self, rect, *, starts_unlit=False):
        """Store the ON artwork and keep the matching off artwork in the base."""
        rect = pygame.Rect(rect)
        if not self.source.get_rect().contains(rect):
            raise ValueError("選択画像の点灯座標が画像の外側です。")
        original = self.source.subsurface(rect).copy()
        if starts_unlit:
            return att_lamp(original, low=12, full=72), rect
        off = original.copy()
        off.fill((20, 20, 20), special_flags=pygame.BLEND_RGB_MULT)
        self.base.blit(off, rect)
        return original, rect

    def prepare(self, size):
        """Scale each original piece directly to the final viewport once per resize."""
        size = tuple(size)
        if size == self._prepared_size:
            return self._prepared
        sx, sy = size[0] / self.size[0], size[1] / self.size[1]

        def rectangle(rect):
            """Use shared boundary rounding to prevent resize seams."""
            x, y, w, h = rect
            left, top = round(x * sx), round(y * sy)
            return pygame.Rect(
                left, top, max(1, round((x + w) * sx) - left), max(1, round((y + h) * sy) - top)
            )

        source = pygame.transform.smoothscale(self.source, size)
        base = pygame.transform.smoothscale(self.base, size)

        # Crop ON layers from one whole-image resize: neighbouring boundaries
        # remain pixel-aligned and static text cannot acquire a second filter.
        def fixed(piece):
            """Copy original ON pixels at the exact resized source coordinates."""
            _image, rect = piece
            target = rectangle(rect)
            return source.subsurface(target).copy(), target

        lamps = {name: fixed(piece) for name, piece in self.lamps.items() if name != "att"}
        if "att" in self.lamps:
            image, rect = self.lamps["att"]
            target = rectangle(rect)
            lamps["att"] = pygame.transform.smoothscale(image, target.size), target
        prepared = {
            "base": base,
            "reference": source,
            "info_rect": rectangle(self.data["info_rect"]),
            "lamps": lamps,
            "sides": {
                side: [fixed(piece) for piece in pieces] for side, pieces in self.sides.items()
            },
            "cells": [
                (r, c, pygame.transform.smoothscale(image, rectangle(rect).size), rectangle(rect))
                for r, c, image, rect in self.cells
            ],
        }
        self._prepared_size, self._prepared = size, prepared
        return prepared

    def draw(self, frame, size, info, *, calibration=False, overlay=False):
        """Draw a real changing frame; the selected sample text is never baked in."""
        parts = self.prepare(size)
        output = parts["base"].copy()
        for name, (image, rect) in parts["lamps"].items():
            if frame.indicators.get(name, False):
                output.blit(image, rect)
        for side, values in (("left", frame.side_left), ("right", frame.side_right)):
            for lit, (image, rect) in zip(values, parts["sides"][side]):
                if lit:
                    output.blit(image, rect)
        for row, col, image, rect in parts["cells"]:
            if frame.main_cells[row, col] > 0.1:
                output.blit(image, rect, special_flags=pygame.BLEND_RGB_MAX)
        info_rect = parts["info_rect"]
        output.blit(
            pygame.transform.smoothscale(info, info_rect.size),
            info_rect,
            special_flags=pygame.BLEND_RGB_MAX,
        )
        if overlay:
            ref = parts["reference"].copy()
            ref.set_alpha(110)
            live_lamps = [
                (output.subsurface(rect).copy(), rect)
                for name, (_image, rect) in parts["lamps"].items()
                if name in ("dsp", "att")
            ]
            output.blit(ref, (0, 0))
            output.blits(live_lamps, doreturn=False)
        if calibration:
            for _row, _col, _image, rect in parts["cells"]:
                pygame.draw.rect(output, (96, 112, 158), rect, 1)
            pygame.draw.rect(output, (235, 105, 200), info_rect, 1)
        return output
