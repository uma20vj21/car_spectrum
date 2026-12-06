"""Render shared Chaparral/numeral masters and provisional native Japanese dots."""

import json
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pygame

from car_dsp_lab.models.dpx9000 import Info9000

COMMON = Path(__file__).resolve().parents[1] / "assets/dpx910"
ASSETS = Path(__file__).resolve().parents[1] / "assets/dpx9000"


class Text9000:
    """Use one 1560x131 optical space for every page, without a 910MD state."""

    def __init__(self):
        """Read the canonical common bank; the external OTF is build-time only."""
        data = json.loads((COMMON / "glyphs.json").read_text(encoding="utf-8"))
        if data.get("text_grid") != [256, 21]:
            raise ValueError("共通文字資産の格子が異なります。")
        self.bank = data["glyphs"]
        self.badges = data["time_badges"]
        # MD4 is one character longer than CD. Reduce only the empty box
        # padding, preserving every A/P-TIME letter and the full-size font.
        for name, rows in self.badges.items():
            mask = np.array([[v == "1" for v in row] for row in rows], bool)[:, 2:-2].copy()
            mask[1:20, 0] = mask[1:20, -1] = True
            self.badges[name] = ["".join("1" if v else "0" for v in row) for row in mask]
        self.clock = data["clock_icon"]
        numeric = data["numeric_atlas"]
        self.numerals = numeric["roles"]["glyphs"]["digits"]
        self.numeric_top = numeric["roles"]["glyphs"]["top_px"]
        self.atlas = pygame.image.load(str(COMMON / numeric["file"])).convert(32)
        self.dot = pygame.image.load(str(COMMON / numeric["letter_emitter"]["file"])).convert(32)
        extra = json.loads((ASSETS / "effects.json").read_text(encoding="utf-8"))
        japanese = json.loads((ASSETS / "japanese.json").read_text(encoding="utf-8"))
        if japanese.get("version") != 1 or japanese.get("cell_grid") != [16, 16]:
            raise ValueError("日本語の元セル寸法が不正です。")
        for char in "調整モード":
            rows = japanese["glyphs"][char]
            if len(rows) != 21 or any(len(row) != 16 or set(row) - {"0", "1"} for row in rows):
                raise ValueError("日本語の点灯表が不正です。")
        # Independent override: rebuilding legacy effects must not restore
        # the previous reduced/thinned Japanese substitutes.
        self.bank = {**self.bank, **japanese["glyphs"]}
        self.icons = extra["icons"]
        self.glyphs = {}
        self.japanese = None
        self.frames = OrderedDict()
        self.eq_symbol = self.symbol("eq")
        header = json.loads((ASSETS / "hall_header.json").read_text(encoding="utf-8"))
        for key, width, height in (("symbol_rows", 33, 17), ("hall_rows", 165, 87)):
            rows = header[key]
            if len(rows) != height or any(
                len(row) != width or set(row) - {"0", "1"} for row in rows
            ):
                raise ValueError("Hall専用の点灯表が不正です。")
        # This independent asset retains the filled floor. Scene regeneration
        # must not restore the former hollow, thinned symbol.
        self.hall_symbol = self.points(["0" * 33] * 2 + header["symbol_rows"] + ["0" * 33] * 2)
        hall = np.array([[v == "1" for v in row] for row in header["hall_rows"]])
        rgb_hall = hall[..., None] * np.asarray((190, 255, 248), np.uint8)
        hall_image = pygame.surfarray.make_surface(rgb_hall.astype(np.uint8).transpose(1, 0, 2))
        hall_height = round(16 * 131 / 21)
        self.hall_prefix = pygame.transform.smoothscale(
            hall_image, (round(hall_height * hall.shape[1] / hall.shape[0]), hall_height)
        )
        repaired = json.loads((ASSETS / "bold_eq.json").read_text(encoding="utf-8"))
        rows = repaired["rows"]
        if (
            repaired.get("version") != 1
            or len(rows) != 26
            or any(len(row) != 41 or set(row) - {"0", "1"} for row in rows)
        ):
            raise ValueError("EQ専用の太字輪郭が不正です。")
        bold = np.asarray([[v == "1" for v in row] for row in rows])
        # The factory EQ prefix has solid thick strokes, unlike the ordinary
        # one-dot Chaparral letters. Keep its own silhouette and common cap.
        rgb = bold[..., None] * np.asarray((190, 255, 248), np.uint8)
        prefix = pygame.surfarray.make_surface(rgb.astype(np.uint8).transpose(1, 0, 2))
        height = round(16 * 131 / 21)
        self.eq_prefix = pygame.transform.smoothscale(
            prefix, (round(height * bold.shape[1] / bold.shape[0]), height)
        )
        self.source_symbols = {name: self.symbol(name) for name in ("TUNER", "CD")}

    def symbol(self, name):
        """Render measured artwork instead of a narrow generic icon."""
        rows = self.icons[name]["rows"]
        width = self.icons[name]["grid"][0]
        if (
            not 1 <= width <= 40
            or len(rows) != 21
            or any(len(row) != width or set(row) - {"0", "1"} for row in rows)
        ):
            raise ValueError("9000MJ上部アイコンの点灯表が不正です。")
        return self.points(rows)

    def points(self, rows):
        """Draw the same phosphor emitter at the shared grid's cell centres."""
        mask = np.array([[v == "1" for v in row] for row in rows], bool)
        image = pygame.Surface((max(1, round(mask.shape[1] * 1560 / 256)), 131), depth=32)
        yy, xx = np.nonzero(mask)
        image.fblits(
            [
                (self.dot, (round((x + 0.5) * 1560 / 256) - 4, round((y + 0.5) * 131 / 21) - 4))
                for y, x in zip(yy, xx)
            ],
            pygame.BLEND_RGB_MAX,
        )
        return image

    def glyph(self, char):
        """Preserve each master numeral's exact pixels and measured advance."""
        if char not in self.glyphs:
            if char in self.numerals:
                d = self.numerals[char]
                image = pygame.Surface((round(d["advance_columns"] * 1560 / 256), 131), depth=32)
                image.blit(self.atlas.subsurface(d["atlas"]), (0, self.numeric_top))
            elif char == " ":
                image = pygame.Surface((round(10 * 1560 / 256), 131), depth=32)
            else:
                rows = self.bank.get(char)
                if rows is None:
                    if self.japanese is None:
                        from car_dsp_lab.processing.japanese_text import JapaneseText

                        self.japanese = JapaneseText()
                    rows = self.japanese.glyph(char)
                image = self.points(
                    rows or self.bank.get("_", ["0" * 10] * 18 + ["1" * 10] + ["0" * 10] * 2)
                )
            if len(self.glyphs) >= 512:
                self.glyphs.pop(next(iter(self.glyphs)))
            self.glyphs[char] = image
        return self.glyphs[char]

    def word(self, image, text, column, *, clip=None):
        """Join natural-width letters; clipping scrolls instead of shrinking."""
        left = round(column * 1560 / 256)
        old_clip = image.get_clip()
        if clip is not None:
            image.set_clip(clip)
        for char in text:
            glyph = self.glyph(char)
            image.blit(glyph, (left, 0), special_flags=pygame.BLEND_RGB_MAX)
            left += glyph.get_width() + round(1560 / 256)
        image.set_clip(old_clip)
        return left

    def fixed_time(self, image, value, columns=(182, 198, 214, 224, 240), *, scroll=0):
        """Replace changed numerals at fixed slots."""
        text = value.rjust(len(columns))
        if len(text) > len(columns):
            # Canonical sprites already contain side bearings. Extended
            # minutes use those bearings rather than squeezing the digits.
            glyphs = [self.glyph(char) for char in text]
            width = sum(g.get_width() for g in glyphs)
            left = round(174 * 1560 / 256)
            clip = pygame.Rect(left, 0, 1560 - left, 131)
            old = image.get_clip()
            image.set_clip(clip)
            x = (
                1550 - width
                if width <= clip.w - 10
                else left - int(scroll * 1560 / 256) % (width + 36)
            )
            for glyph in glyphs:
                image.blit(glyph, (x, 0), special_flags=pygame.BLEND_RGB_MAX)
                x += glyph.get_width()
            image.set_clip(old)
            return
        for char, col in zip(text, columns):
            if char != " ":
                image.blit(
                    self.glyph(char),
                    (round(col * 1560 / 256), 0),
                    special_flags=pygame.BLEND_RGB_MAX,
                )

    def render(self, info: Info9000):
        """Compose fixed fields before a single common fit to the 9000MJ band."""
        if info in self.frames:
            self.frames.move_to_end(info)
            return self.frames[info]
        image = pygame.Surface((1560, 131), depth=32)
        if info.kind == "aux":
            time_text = info.value.rjust(5)
            time_glyphs = [self.glyph(char) for char in time_text]
            time_width = sum(g.get_width() for g in time_glyphs)
            time_left = min(174, 253 - time_width * 256 / 1560)
            left, right = 0, round((time_left - 4) * 1560 / 256)
            clip = pygame.Rect(left, 0, max(1, right - left), 131)
            width = sum(self.glyph(c).get_width() + 6 for c in info.text)
            offset = round(info.offset * 1560 / 256) % (width + 24 * 6) if width > clip.w else 0
            self.word(image, info.text, (left - offset) * 256 / 1560, clip=clip)
            if len(time_text) <= 5:
                self.fixed_time(image, time_text)
            else:
                x = round(253 * 1560 / 256) - time_width
                for glyph in time_glyphs:
                    image.blit(glyph, (x, 0), special_flags=pygame.BLEND_RGB_MAX)
                    x += glyph.get_width()
        elif info.kind == "playback":
            self.word(image, info.source, 2)
            for char, col in zip(f"-{info.track:02d}"[-3:], (53, 61, 77)):
                image.blit(
                    self.glyph(char),
                    (round(col * 1560 / 256), 0),
                    special_flags=pygame.BLEND_RGB_MAX,
                )
            image.blit(
                self.points(self.badges[info.badge]),
                (round(92 * 1560 / 256), 0),
                special_flags=pygame.BLEND_RGB_MAX,
            )
            self.fixed_time(image, info.value, scroll=info.offset)
        elif info.kind == "volume":
            # The volume label has wider spacing than the ordinary source text.
            for char, col in zip(info.text, (3, 22, 40, 52, 68, 85)):
                self.word(image, char, col)
            self.fixed_time(image, info.value, columns=(191, 209))
        elif info.kind == "clock":
            if info.source != "ALL_OFF":
                self.word(image, info.source, 2)
            image.blit(
                self.points(self.clock),
                (round(96 * 1560 / 256), 0),
                special_flags=pygame.BLEND_RGB_MAX,
            )
            self.word(image, info.period, 124)
            self.fixed_time(image, info.value)
        elif info.kind == "tuner":
            # Fixed frequency slots retain the physical FM2 baseline and size.
            self.word(image, "FM2-", 2)
            for char, col in zip("78.0", (103, 122, 141, 159)):
                image.blit(
                    self.glyph(char),
                    (round(col * 1560 / 256), 0),
                    special_flags=pygame.BLEND_RGB_MAX,
                )
            self.word(image, "MHz", 179)
        elif info.kind in ("eq", "eq_band"):
            image.blit(
                self.eq_prefix,
                (round(2 * 1560 / 256), round(2 * 131 / 21)),
                special_flags=pygame.BLEND_RGB_MAX,
            )
            image.blit(
                self.eq_symbol, (round(35 * 1560 / 256), 0), special_flags=pygame.BLEND_RGB_MAX
            )
            if info.kind == "eq_band":
                self.word(image, info.text, 70)
                glyphs = [self.glyph(c) for c in info.value]
                width = sum(g.get_width() for g in glyphs) + max(0, len(glyphs) - 1) * 6
                left = 1550 - width
                # Ordinary signed values share a fixed right edge. Unusually
                # long fractional parent values scroll in their own box rather
                # than colliding with the fixed frequency or changing font size.
                clip_left = round(158 * 1560 / 256)
                if left < clip_left:
                    left = clip_left - (info.offset * 6) % (width + 36)
                self.word(
                    image,
                    info.value,
                    left * 256 / 1560,
                    clip=pygame.Rect(clip_left, 0, 1560 - clip_left, 131),
                )
            else:
                self.word(image, info.text, 70 - info.offset)
        elif info.kind == "dsp":
            image.blit(
                self.hall_prefix,
                (round(2 * 1560 / 256), round(2 * 131 / 21)),
                special_flags=pygame.BLEND_RGB_MAX,
            )
            image.blit(
                self.hall_symbol, (round(35 * 1560 / 256), 0), special_flags=pygame.BLEND_RGB_MAX
            )
            self.word(image, info.text, 72)
        elif info.kind == "source":
            # Recognisable source silhouettes remain graphical icons.
            if info.source in ("TUNER", "CD", "MD", "DISC_CH"):
                icon = self.source_symbols["TUNER" if info.source == "TUNER" else "CD"]
                image.blit(
                    icon, (-round(info.offset * 1560 / 256), 0), special_flags=pygame.BLEND_RGB_MAX
                )
            self.word(image, info.text, (3 if info.source == "AUX" else 34) - info.offset)
        elif info.kind != "characters":
            self.word(image, info.text, 2 - info.offset)
            if info.kind in ("eq_entry", "dsp_entry") and info.offset > 0:
                # Only the departing edge fades, rather than dimming the page.
                pixels = pygame.surfarray.pixels3d(image)
                width = round(5 * 1560 / 256)
                pixels[:width] = (pixels[:width] * np.linspace(0, 1, width)[:, None, None]).astype(
                    np.uint8
                )
                del pixels
        self.frames[info] = image
        if len(self.frames) > 16:
            self.frames.popitem(last=False)
        return image
