"""Photo-calibrated 910MD layers; dynamic fields never contain burned-in reference text."""

import json
import logging
from collections import OrderedDict

import numpy as np
import pygame

from car_dsp_lab.views.dpx910_canvas import Canvas910, att_lamp
from car_dsp_lab.views.reference_dots import feather_mask
from car_dsp_lab.views.reference_view import fit_rect

ATT_PHOTO_RECT = (43, 613, 53, 22)


class Skin910:
    """Compose measured graphics with separate one-dot text layers."""

    def __init__(self, profile, *, appearance="selected"):
        """Load continuous photographic graphics and the upper dot emitter."""
        self.profile = profile
        # Keep composition/scaling in 32-bit surfaces; 24-bit photo PNGs force a
        # slower conversion path on each changing frame.
        self.base = pygame.image.load(str(profile.folder / "skin_off.png")).convert(32)
        self.reference = pygame.image.load(str(profile.folder / "reference.png")).convert(32)
        if self.base.get_size() != (1600, 744):
            raise ValueError("910MDのスキン寸法が不正です。")
        masks = pygame.image.load(str(profile.folder / "cell_masks.png")).convert(32)
        if masks.get_size() != (864, 624):
            raise ValueError("910MDのセルマスク寸法が不正です。")
        self.cells = []
        for row, col, x, y, w, h in profile.cells:
            sprite = masks.subsurface((col * 48, row * 24, w, h)).copy()
            colors = profile.approx["cell_colors"]
            color = (
                colors[0]
                if row < 13
                else colors[1]
                if row < profile.approx["color_split_row"]
                else colors[2]
            )
            sprite.fill(color, special_flags=pygame.BLEND_RGB_MULT)
            self.cells.append((row, col, sprite, (x, y)))
        atlas = pygame.image.load(str(profile.folder / "symbol_colors.png")).convert(32)
        self.symbols = {
            name: (atlas.subsurface(values["atlas"]).copy(), tuple(values["rect"][:2]))
            for name, values in profile.data["symbols"].items()
        }
        font_data = json.loads((profile.folder / "glyphs.json").read_text(encoding="utf-8"))
        identity = font_data.get("font_provenance", {})
        logging.getLogger(__name__).info(
            "910 text loaded; version=%s; family=%s; source_sha256=%s; assets=%s",
            font_data.get("version"),
            identity.get("family"),
            identity.get("file_sha256"),
            profile.folder,
        )
        numeric = font_data.get("numeric_atlas")
        self.numeric = {}
        if numeric:
            atlas = pygame.image.load(str(profile.folder / numeric["file"])).convert(32)
            for bank, role in numeric["roles"].items():
                for char, details in role["digits"].items():
                    self.numeric[bank, char] = (
                        atlas.subsurface(details["atlas"]).copy(),
                        role["top_px"],
                    )
        logo = font_data.get("dsp_logo")
        if logo:
            # Replace only the photographed word. The arc remains its original
            # continuous graphic, and the whole DSP indicator shares ON/OFF.
            sprite, _position = self.symbols["dsp"]
            rect = pygame.Rect(logo["relative_rect"])
            sprite.fill((0, 0, 0), rect)
            artwork = pygame.image.load(str(profile.folder / logo["file"])).convert(32)
            if artwork.get_size() != rect.size:
                raise ValueError("DSPロゴの寸法が不正です。")
            sprite.blit(artwork, rect.topleft)
        self.legend = pygame.image.load(str(profile.folder / "frequency.png")).convert(32)
        self.hd = self._load_photo_quality(logo)
        att = pygame.Rect(ATT_PHOTO_RECT)
        self.symbols["att"] = att_lamp(self.base.subsurface(att), low=8, full=17), att.topleft
        self._prepared_size = self._prepared = None
        self.text_dot = pygame.Surface((9, 9))
        a = np.indices((9, 9)).astype(float) - 4
        radius = profile.approx.get("text_dot_radius_px", 2.5)
        distance_squared = a[0] ** 2 + a[1] ** 2
        # A flat phosphor core keeps individual dots round and visible after
        # window scaling. Stroke width still comes from one lit grid cell.
        core = (
            np.clip((radius + 0.4 - np.sqrt(distance_squared)) / 0.8, 0, 1)
            if profile.approx.get("text_dot_style") == "flat_core"
            else np.exp(-((distance_squared / radius**2) ** 2))
        )
        intensity = np.clip(
            core + 0.2 * np.exp(-distance_squared / 10),
            0,
            1,
        )
        pygame.surfarray.blit_array(
            self.text_dot, (intensity[..., None] * profile.approx["text_color"]).astype(np.uint8)
        )
        if numeric and numeric.get("letter_emitter"):
            emitter = numeric["letter_emitter"]
            self.text_dot = pygame.image.load(str(profile.folder / emitter["file"])).convert(32)
            if self.text_dot.get_size() != (9, 9):
                raise ValueError("Chaparral用の発光点の寸法が不正です。")
        self._text_key = self._text_frame = None
        self.text_offset = tuple(profile.approx.get("text_dot_offset_px", (0, 0)))
        fade = feather_mask((1600, 744), 16)
        self.fade = pygame.surfarray.make_surface(
            np.rint(fade[..., None] * np.full(3, 255)).astype(np.uint8)
        )
        self.observed = OrderedDict()
        self._key = self._canvas = None
        self._fit_key = self._fit = None
        # Keep the old photo path explicit for historical reference checks.
        # Normal launches use the user's selected enhanced artwork.
        if appearance not in ("selected", "photo"):
            raise ValueError("不明なDPX-910MD外観です。")
        self.selected = None
        if appearance == "selected" and (profile.folder / "selected_skin.json").is_file():
            self.selected = Canvas910(profile)

    def _load_photo_quality(self, logo):
        """Load original-size photographic pieces for one resize to the window."""
        path = self.profile.folder / "photo_quality.json"
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if (
            data.get("version") != 1
            or data.get("canvas") != [2400, 1116]
            or data.get("scale") != 1.5
        ):
            raise ValueError("DPX-910MDの高画質素材の寸法が不正です。")
        base = pygame.image.load(str(path.parent / "skin_off_hd.png")).convert(32)
        atlas = pygame.image.load(str(path.parent / "symbol_colors_hd.png")).convert(32)
        legend = pygame.image.load(str(path.parent / "frequency_hd.png")).convert(32)
        if base.get_size() != (2400, 1116) or set(data["symbols"]) != set(self.symbols):
            raise ValueError("DPX-910MDの高画質素材が一致しません。")
        symbols = {
            name: (atlas.subsurface(entry["atlas"]).copy(), tuple(entry["rect"][:2]))
            for name, entry in data["symbols"].items()
        }
        if logo:
            # The independent, approved DSP word is resized directly to the
            # final window, rather than through the larger photographic atlas.
            word = pygame.Rect([round(v * data["scale"]) for v in logo["relative_rect"]])
            symbols["dsp"][0].fill((0, 0, 0), word)
        att = pygame.Rect([round(v * data["scale"]) for v in ATT_PHOTO_RECT])
        symbols["att"] = att_lamp(base.subsurface(att), low=9, full=19), att.topleft
        logging.getLogger(__name__).info(
            "910 photo loaded; canvas=2400x1116; source_sha256=%s; original silhouettes; direct window scaling",
            data["source_sha256"],
        )
        return {"base": base, "symbols": symbols, "legend": legend, "data": data, "logo": logo}

    @staticmethod
    def _frame_key(frame, calibration, overlay):
        """Share content identity between native review and direct window drawing."""
        return (
            frame.main_cells.tobytes(),
            frame.info_pixels.tobytes(),
            frame.numbers,
            frame.side_left.tobytes(),
            frame.side_right.tobytes(),
            tuple(frame.indicators.items()),
            frame.observed_index,
            calibration,
            overlay,
        )

    def info(self, pixels, numbers=()):
        """Draw one emitter per lit cell; keep one common optical origin."""
        key = pixels.tobytes(), tuple(numbers)
        if key == self._text_key:
            return self._text_frame
        _x, _y, w, h = self.profile.data["info_roi"]
        surface = pygame.Surface((w, h))
        surface.fill((0, 0, 0))
        rows, cols = np.nonzero(pixels > 0.1)
        offset_x, offset_y = self.text_offset
        surface.fblits(
            [
                (
                    self.text_dot,
                    (
                        round((col + 0.5) * w / 256) - 4 + offset_x,
                        round((row + 0.5) * h / self.profile.data["info_grid"][1]) - 4 + offset_y,
                    ),
                )
                for row, col in zip(rows, cols)
            ],
            pygame.BLEND_RGB_MAX,
        )
        for number in numbers:
            sprite, top = self.numeric[number.bank, number.digit]
            if number.clip_columns is not None:
                left, right = number.clip_columns
                surface.set_clip((round(left * w / 256), 0, round((right - left) * w / 256), h))
            surface.blit(
                sprite,
                (round(number.column * w / 256) + offset_x, top),
                special_flags=pygame.BLEND_RGB_MAX,
            )
            surface.set_clip(None)
        self._text_key, self._text_frame = key, surface
        return surface

    def render(self, frame, *, calibration=False, overlay=False):
        """Compose graphics and one-dot text; comparison photos stay read-only."""
        frame.validate()
        key = self._frame_key(frame, calibration, overlay)
        if key == self._key:
            return self._canvas
        if self.selected and frame.observed_index is None:
            result = self.selected.draw(
                frame,
                (1600, 744),
                self.info(frame.info_pixels, frame.numbers),
                calibration=calibration,
                overlay=overlay,
            )
            self._key, self._canvas = key, result
            return result
        if frame.observed_index is not None:
            index = frame.observed_index
            if index not in self.observed:
                path = self.profile.folder / "observed" / f"{index + 1:03d}.jpg"
                self.observed[index] = pygame.transform.smoothscale(
                    pygame.image.load(str(path)).convert(32), (1600, 744)
                )
                if len(self.observed) > 3:
                    self.observed.popitem(last=False)
            self.observed.move_to_end(index)
            result = self.observed[index].copy()
        else:
            result = self.base.copy()
            result.blit(self.legend, (260, 601), special_flags=pygame.BLEND_RGB_MAX)
            for name, lit in frame.indicators.items():
                if lit and name not in ("dsp", "att") and name in self.symbols:
                    sprite, xy = self.symbols[name]
                    result.blit(sprite, xy, special_flags=pygame.BLEND_RGB_MAX)
            for side, mask in (("left", frame.side_left), ("right", frame.side_right)):
                for i, lit in enumerate(mask):
                    if lit:
                        sprite, xy = self.symbols[f"side_{side}_{i}"]
                        result.blit(sprite, xy, special_flags=pygame.BLEND_RGB_MAX)
                for i in range(9):
                    sprite, xy = self.symbols[f"arc_{side}_{i}"]
                    result.blit(sprite, xy, special_flags=pygame.BLEND_RGB_MAX)
            for row, col, sprite, xy in self.cells:
                if frame.main_cells[row, col] > 0.1:
                    result.blit(sprite, xy, special_flags=pygame.BLEND_RGB_MAX)
            result.blit(
                self.info(frame.info_pixels, frame.numbers),
                self.profile.data["info_roi"][:2],
                special_flags=pygame.BLEND_RGB_MAX,
            )
        if overlay:
            ref = self.reference.copy()
            ref.set_alpha(110)
            result.blit(ref, (0, 0))
        # Keep these lamps tied to the live state over recordings and overlays.
        for name in ("dsp", "att"):
            sprite, xy = self.symbols[name]
            result.blit(self.base, xy, pygame.Rect(xy, sprite.get_size()))
            if frame.indicators.get(name, False):
                result.blit(sprite, xy, special_flags=pygame.BLEND_RGB_MAX)
        if calibration:
            for row, col, x, y, w, h in self.profile.cells:
                pygame.draw.rect(result, (96, 112, 158), (x + 9, y + 8, w - 18, h - 16), 1)
            pygame.draw.rect(result, (235, 105, 200), self.profile.data["info_roi"], 1)
        result.blit(self.fade, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        self._key, self._canvas = key, result
        return result

    def fitted(self, frame, size, *, calibration=False, overlay=False):
        """Fit the display to the window and retain its black outer margins."""
        frame.validate()
        key = self._frame_key(frame, calibration, overlay), tuple(size)
        if key == self._fit_key:
            return self._fit
        result = pygame.Surface(size)
        result.fill((0, 0, 0))
        selected = self.selected if frame.observed_index is None else None
        rect = fit_rect(selected.size if selected else (1600, 744), size)
        if selected:
            result.blit(
                selected.draw(
                    frame,
                    rect.size,
                    self.info(frame.info_pixels, frame.numbers),
                    calibration=calibration,
                    overlay=overlay,
                ),
                rect,
            )
        elif self.hd and frame.observed_index is None and not calibration and not overlay:
            result.blit(self._draw_photo_quality(frame, rect.size), rect)
        else:
            image = self.render(frame, calibration=calibration, overlay=overlay)
            result.blit(pygame.transform.smoothscale(image, rect.size), rect)
        self._fit_key, self._fit = key, result
        return result

    def _prepare_photo_quality(self, size):
        """Resize fixed pieces once when the window size changes."""
        if tuple(size) == self._prepared_size:
            return self._prepared
        sx, sy = size[0] / 2400, size[1] / 1116

        def piece(image, position, xscale=sx, yscale=sy):
            """Keep both the original photo position and its aspect-consistent size."""
            w, h = image.get_size()
            target = max(1, round(w * xscale)), max(1, round(h * yscale))
            return pygame.transform.smoothscale(image, target), (
                round(position[0] * xscale),
                round(position[1] * yscale),
            )

        symbols = {name: piece(image, xy) for name, (image, xy) in self.hd["symbols"].items()}
        logo = self.hd["logo"]
        if logo:
            image, _xy = symbols["dsp"]
            artwork = pygame.image.load(str(self.profile.folder / logo["file"])).convert(32)
            word, position = piece(artwork, logo["relative_rect"][:2], sx * 1.5, sy * 1.5)
            image.blit(word, position)
        cells = [
            (row, col, *piece(image, xy, sx * 1.5, sy * 1.5)) for row, col, image, xy in self.cells
        ]
        legend = piece(self.hd["legend"], self.hd["data"]["frequency_rect"][:2])
        x, y, w, h = self.profile.data["info_roi"]
        info_rect = (
            round(x * sx * 1.5),
            round(y * sy * 1.5),
            round(w * sx * 1.5),
            round(h * sy * 1.5),
        )
        prepared = {
            "base": pygame.transform.smoothscale(self.hd["base"], size),
            "symbols": symbols,
            "cells": cells,
            "legend": legend,
            "info_rect": info_rect,
            "fade": pygame.transform.smoothscale(self.fade, size),
        }
        self._prepared_size, self._prepared = tuple(size), prepared
        return prepared

    def _draw_photo_quality(self, frame, size):
        """Compose original-size fixed graphics and the unchanged numeral/text layer."""
        parts = self._prepare_photo_quality(size)
        result = parts["base"].copy()
        result.blit(*parts["legend"], special_flags=pygame.BLEND_RGB_MAX)
        for name, lit in frame.indicators.items():
            if lit and name in parts["symbols"]:
                result.blit(*parts["symbols"][name], special_flags=pygame.BLEND_RGB_MAX)
        for side, mask in (("left", frame.side_left), ("right", frame.side_right)):
            for i, lit in enumerate(mask):
                if lit:
                    result.blit(
                        *parts["symbols"][f"side_{side}_{i}"], special_flags=pygame.BLEND_RGB_MAX
                    )
            for i in range(9):
                result.blit(
                    *parts["symbols"][f"arc_{side}_{i}"], special_flags=pygame.BLEND_RGB_MAX
                )
        for row, col, image, xy in parts["cells"]:
            if frame.main_cells[row, col] > 0.1:
                result.blit(image, xy, special_flags=pygame.BLEND_RGB_MAX)
        x, y, w, h = parts["info_rect"]
        field = pygame.transform.smoothscale(self.info(frame.info_pixels, frame.numbers), (w, h))
        result.blit(field, (x, y), special_flags=pygame.BLEND_RGB_MAX)
        result.blit(parts["fade"], (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        return result
