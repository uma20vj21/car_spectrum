"""Package the user's chosen restored numerals without redrawing their shapes.

Reference RGB pixels are retained, with a single uniform fit per display size.
No threshold, stroke thinning, dot removal, recoloring or horizontal squeeze is
applied to the artwork. A threshold locates the crop only. Originals stay intact.
"""

import hashlib
import math

import numpy as np
import pygame

ROLES = {
    "main_glyphs": (16, 1),
    "clock_glyphs": (16, 1),
    "volume_glyphs": (16, 1),
    "photo_glyphs": (16, 1),
    "glyphs": (16, 1),
}


def build_numerals(folder, assets):
    """Keep source crop coordinates and all 50 exactly-sized runtime sprites."""
    atlas = pygame.Surface((1120, 560), depth=32)
    atlas.fill((0, 0, 0))
    digits, sources, crops = {}, {}, {}
    for filename, characters in (
        ("digits_1_5_restored.png", "12345"),
        ("digits_6_0_restored.png", "67890"),
    ):
        path = folder / filename
        sheet = pygame.image.load(str(path)).convert(32)
        sources[filename] = hashlib.sha256(path.read_bytes()).hexdigest()
        edges = np.linspace(0, sheet.get_width(), 6).round().astype(int)
        for index, char in enumerate(characters):
            x0, x1 = int(edges[index]), int(edges[index + 1])
            panel = sheet.subsurface((x0, 0, x1 - x0, sheet.get_height()))
            rgb = pygame.surfarray.array3d(panel).transpose(1, 0, 2).astype(float)
            green = rgb[..., 1]
            mask = (green > green.max() * 0.45) & (green - rgb[..., 0] > 20)
            yy, xx = np.where(mask)
            # Keep six source pixels of the original glow around the ink box.
            left, right = max(0, int(xx.min()) - 6), min(x1 - x0, int(xx.max()) + 7)
            top, bottom = max(0, int(yy.min()) - 6), min(sheet.get_height(), int(yy.max()) + 7)
            rect = [x0 + left, top, right - left, bottom - top]
            crops[char] = sheet.subsurface(rect).copy()
            digits[char] = {
                "source": filename,
                "source_rect": rect,
                "source_ink_rect": [
                    x0 + int(xx.min()),
                    int(yy.min()),
                    int(xx.max() - xx.min() + 1),
                    int(yy.max() - yy.min() + 1),
                ],
            }
    roles = {}
    for row, (name, (height_dots, top_dots)) in enumerate(ROLES.items()):
        height = round(height_dots * 100 / 16)
        roles[name] = {"top_px": round(top_dots * 100 / 16), "height_px": height, "digits": {}}
        for index, char in enumerate("0123456789"):
            source = crops[char]
            width = round(source.get_width() * height / source.get_height())
            sprite = pygame.transform.smoothscale(source, (width, height))
            rect = [index * 112 + 2, row * 112 + 2, width, height]
            atlas.blit(sprite, rect[:2])
            roles[name]["digits"][char] = {
                "atlas": rect,
                "advance_columns": math.ceil(width / (1560 / 256)) + 1,
                "sprite_sha256": hashlib.sha256(pygame.image.tobytes(sprite, "RGB")).hexdigest(),
            }
    pygame.image.save(atlas, str(assets / "numerals.png"))
    # Give Chaparral dots the same optical emitter as the chosen numeral art.
    # Only this one light point is used for letter strokes; numerals stay intact.
    one = digits["1"]
    source = pygame.image.load(str(folder / one["source"])).convert(32)
    x, y, w, _h = one["source_ink_rect"]
    strip = source.subsurface((x, y, w, 14))
    green = pygame.surfarray.array3d(strip)[..., 1].T.astype(float)
    yy, xx = np.indices(green.shape)
    weights = np.maximum(green - green.max() * 0.45, 0)
    cx, cy = (
        x + round(float((xx * weights).sum() / weights.sum())),
        y + round(float((yy * weights).sum() / weights.sum())),
    )
    emitter_rect = [cx - 14, cy - 14, 28, 28]
    emitter = pygame.transform.smoothscale(source.subsurface(emitter_rect), (9, 9))
    pygame.image.save(emitter, str(assets / "font_dot.png"))
    return {
        "file": "numerals.png",
        "sources": sources,
        "digits": digits,
        "roles": roles,
        "basis": "User explicitly chose the restored aid as the canonical numeral shape",
        "transformation": "Original RGB crop with six source pixels padding; uniform smoothscale; no redrawing",
        "device_dot_counts_claimed": False,
        "letter_emitter": {
            "file": "font_dot.png",
            "source": one["source"],
            "source_rect": emitter_rect,
            "target_size": [9, 9],
        },
    }
