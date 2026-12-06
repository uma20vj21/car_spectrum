"""Build Chaparral one-dot letters and canonical restored numeral artwork.

Only development reads the user-provided OTF. Runtime needs the generated
point tables and PNG atlas. Fixed face legends keep their photographic art.
"""

import hashlib
import json

import numpy as np
import pygame
import pygame.freetype
from build_dpx910_dsp import build_dsp_logo
from build_dpx910_numerals import build_numerals
from dpx910_strokes import encoded, pixels, resolve_collisions, solid_squares, thin_strokes

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx910 import ASSETS

REFERENCES = PROJECT_ROOT / "docs/reference/dpx910"


def bank(font, characters, *, top, height, padding=1, rows=21):
    """Use one common scale and baseline; uniformly fit the whole source bank."""
    surfaces = {char: font.render(char, True, (255, 255, 255)) for char in sorted(set(characters))}
    rects = {char: image.get_bounding_rect() for char, image in surfaces.items()}
    if any(not rect.width or not rect.height for rect in rects.values()):
        raise ValueError("Chaparralに必要な文字の字形がありません。")
    upper = min(rect.top for rect in rects.values())
    lower = max(rect.bottom for rect in rects.values())
    scale = height / (lower - upper)
    result = {}
    for char, image in surfaces.items():
        rect = rects[char]
        width = max(1, round(rect.width * scale))
        # Find the stroke centre while the OTF is still at its original size.
        # Thinning an already-small 14-row letter turns serifs into hooks and
        # bends horizontal bars (notably F and H). Map high-resolution stroke
        # centres to the shared display grid before resolving grid collisions.
        crop = image.subsurface((rect.left, upper, rect.width, lower - upper))
        alpha = pygame.surfarray.array_alpha(crop).T
        try:
            centre = thin_strokes(alpha > 128, keep_baseline=False)
            yy, xx = np.nonzero(centre)
            mask = np.zeros((height, width), bool)
            target_y = np.minimum(height - 1, ((yy + 0.5) * height / alpha.shape[0]).astype(int))
            target_x = np.minimum(width - 1, ((xx + 0.5) * width / alpha.shape[1]).astype(int))
            mask[target_y, target_x] = True
            mask = resolve_collisions(mask)
            # A tapered V/v/w endpoint can fall one grid row above the shared
            # baseline after high-resolution thinning. Keep its final centre
            # point at the font's original baseline without shifting the cap.
            baseline = font.render("H", True, (255, 255, 255)).get_bounding_rect().bottom
            if char.isalpha() and rect.bottom == baseline:
                bottom = int(np.nonzero(mask)[0].max())
                expected_bottom = min(height - 1, int((baseline - upper - 0.5) * scale))
                if expected_bottom > bottom:
                    points = np.flatnonzero(mask[bottom])
                    for group in np.split(points, np.flatnonzero(np.diff(points) > 1) + 1):
                        mask[bottom + 1 : expected_bottom + 1, round(float(group.mean()))] = True
        except ValueError as error:
            raise ValueError(
                f"Chaparralの交点を確認してください: {char!r}, height={height}"
            ) from error
        if not mask.any() or solid_squares(mask).any():
            raise ValueError(f"Chaparralの1ドット変換に失敗しました: {char!r}")
        canvas = np.zeros((rows, width + padding * 2), bool)
        canvas[top : top + height, padding : padding + width] = mask
        # Font punctuation consists of dots; keep each small dot one emitter.
        if char in ".:":
            from scipy.ndimage import label

            groups, count = label(canvas, np.ones((3, 3), bool))
            for group in range(1, count + 1):
                yy, xx = np.where(groups == group)
                if xx.max() - xx.min() < 3 and yy.max() - yy.min() < 3:
                    canvas[groups == group] = False
                    canvas[round(float(yy.mean())), round(float(xx.mean()))] = True
        result[char] = encoded(canvas)
    return result, {
        "source_y": [upper, lower],
        "height_dots": height,
        "top_dots": top,
        "uniform_scale": scale,
        "padding_columns": padding,
    }


def word(letters, text):
    """Join the common glyphs without changing any character's size or baseline."""
    parts = []
    for char in text:
        if parts:
            parts.append(np.zeros((21, 1), bool))
        parts.append(pixels(letters[char]))
    return np.concatenate(parts, axis=1)


def badge(letters, prefix, width):
    """Keep the frame and common-size lettering separated by a dark dot."""
    canvas = np.zeros((21, width), bool)
    canvas[0, 2:-2] = canvas[18, 2:-2] = True
    canvas[1, 1] = canvas[1, -2] = canvas[17, 1] = canvas[17, -2] = True
    canvas[2:17, 0] = canvas[2:17, -1] = True
    label = word(letters, prefix + "-TIME")
    start = (width - label.shape[1]) // 2
    canvas[:, start : start + label.shape[1]] |= label
    return encoded(canvas)


def build_font_assets():
    """Regenerate all upper text from the selected font and unchanged image masters."""
    pygame.font.init()
    pygame.freetype.init()
    identity = json.loads((REFERENCES / "chaparral_source.json").read_text(encoding="utf-8"))
    from pathlib import Path

    path = Path(identity["path"])
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != identity["sha256"]:
        raise ValueError("指定されたChaparralファイルが見つからないか、内容が変わっています。")
    family = pygame.freetype.Font(str(path), 128).name
    if "Chaparral" not in family:
        raise ValueError("指定フォントの内部名がChaparralではありません。")
    font = pygame.font.Font(str(path), 128)
    layout = json.loads((REFERENCES / "text_layout.json").read_text(encoding="utf-8"))
    data = {
        key: layout[key]
        for key in ("field_layout", "clock_layout", "clock_icon", "clock_separator")
    }
    # The EQ display already used this ASCII font repertoire. Increase its
    # common grid from 16 to 21 rows while retaining the physical dot pitch.
    # Capitals then match the old FM height and descenders remain unclipped.
    common, condition = bank(
        font, [chr(i) for i in range(33, 127) if not chr(i).isdigit()], top=0, height=21
    )
    conditions = {}
    for name in ("glyphs", "main_glyphs", "clock_glyphs", "volume_glyphs", "photo_glyphs"):
        data[name] = dict(common)
        conditions[name] = dict(condition)
    data["photo_glyphs"]["M_small"] = data["photo_glyphs"]["M"]
    for char, lines in layout["legacy_japanese_glyphs"].items():
        data["glyphs"][char] = encoded(np.pad(pixels(lines), ((2, 3), (0, 0))))
    badge_width = max(word(common, name).shape[1] for name in ("A-TIME", "P-TIME")) + 8
    data["time_badges"] = {
        name: badge(common, name[0], badge_width) for name in ("A-TIME", "P-TIME")
    }
    data["clock_periods"] = {name: encoded(word(common, name)) for name in ("AM", "PM")}
    data["clock_icon"] = encoded(np.pad(pixels(layout["clock_icon"]), ((2, 3), (0, 0))))
    data["clock_separator"] = encoded(np.pad(pixels(layout["clock_separator"]), ((2, 3), (0, 0))))
    data.update(
        version=9,
        text_grid=[256, 21],
        unified_font={
            "basis": "Existing EQ Chaparral, one common scale and baseline",
            "cap_height_reference": "Previous FM2",
            "numeric_height_px": 100,
        },
        stroke_scope="upper_information_only",
        stroke_width_dots=1,
        space_columns=max(1, round(font.size(" ")[0] * conditions["glyphs"]["uniform_scale"])),
        numeric_atlas=build_numerals(REFERENCES / "numerals", ASSETS),
        dsp_logo=build_dsp_logo(REFERENCES / "numerals", ASSETS),
        font_provenance={
            "family": family,
            "file_sha256": identity["sha256"],
            "bank_conditions": conditions,
            "latin": "User-selected Chaparral; high-resolution stroke centres before uniform dot mapping",
            "conversion": "128px OTF / alpha > 128 / Guo-Hall centres / shared grid / local straight-stroke-preserving collision resolution",
            "japanese": "Existing provisional dot glyphs; this OTF has no Japanese glyphs",
            "numerals": "Literal restored-aid artwork, selected by the user; no hand-drawn numeral paths",
        },
    )
    for name in (
        "glyphs",
        "main_glyphs",
        "clock_glyphs",
        "volume_glyphs",
        "photo_glyphs",
        "time_badges",
        "clock_periods",
    ):
        if any(solid_squares(pixels(rows)).any() for rows in data[name].values()):
            raise ValueError(f"太い2×2点が残っています: {name}")
    data["glyph_dimensions"] = {}
    for name in (
        "glyphs",
        "main_glyphs",
        "clock_glyphs",
        "volume_glyphs",
        "photo_glyphs",
        "time_badges",
        "clock_periods",
    ):
        data["glyph_dimensions"][name] = {}
        for char, rows in data[name].items():
            yy, xx = np.where(pixels(rows))
            data["glyph_dimensions"][name][char] = [
                int(xx.min()),
                int(yy.min()),
                int(xx.max() - xx.min() + 1),
                int(yy.max() - yy.min() + 1),
            ]
    (ASSETS / "glyphs.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return data


if __name__ == "__main__":
    build_font_assets()
