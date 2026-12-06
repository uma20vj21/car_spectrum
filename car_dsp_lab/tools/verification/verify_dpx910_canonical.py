"""Verify literal restored-aid numerals and the selected Chaparral point tables.

Numeral expectations are read independently from the two retained source PNGs.
Every role is compared at its actual native size with zero pixel tolerance.
No original-device 99% claim is made after the user's source-basis change.
"""

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
import verify_dpx910_strokes as catalogs
from dpx910_strokes import pixels, solid_squares

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import Numeric910, Profile910
from car_dsp_lab.views.dpx910_skin import Skin910

REPORT = PROJECT_ROOT / "reports/reference_910/canonical_chaparral"
REFERENCES = PROJECT_ROOT / "docs/reference/dpx910"
BANKS = (
    "glyphs",
    "main_glyphs",
    "clock_glyphs",
    "volume_glyphs",
    "photo_glyphs",
    "time_badges",
    "clock_periods",
)


def rgb(image):
    """Read native output pixels in image row/column order."""
    return pygame.surfarray.array3d(image).transpose(1, 0, 2)


def save(image, name):
    """Save a final review image in the designated report folder."""
    pygame.image.save(image, str(REPORT / name))


def numeric_checks(data, skin):
    """Compare all 50 displayed sprites against the original restored masters."""
    numeric = data["numeric_atlas"]
    sheets = {
        name: pygame.image.load(str(REFERENCES / "numerals" / name)).convert(32)
        for name in numeric["sources"]
    }
    source_hashes = {
        name: hashlib.sha256((REFERENCES / "numerals" / name).read_bytes()).hexdigest() == digest
        for name, digest in numeric["sources"].items()
    }
    results = {}
    contact = pygame.Surface((1600, 360))
    contact.fill((0, 0, 0))
    font = pygame.font.SysFont("meiryo", 17)
    zero = np.zeros((skin.profile.data["info_grid"][1], 256))
    offset = skin.text_offset[0]
    for bank, role in numeric["roles"].items():
        results[bank] = {}
        for char, entry in role["digits"].items():
            _x, _y, w, h = entry["atlas"]
            source = numeric["digits"][char]
            crop = sheets[source["source"]].subsurface(source["source_rect"])
            expected = pygame.transform.smoothscale(crop, (w, h))
            run = Numeric910(bank, char, 4)
            field = skin.info(zero, (run,))
            left = round(4 * 1560 / 256) + offset
            actual = field.subsurface((left, role["top_px"], w, h)).copy()
            a, b = rgb(expected), rgb(actual)
            equal = bool(np.array_equal(a, b))
            error = int(np.abs(a.astype(int) - b.astype(int)).max())
            results[bank][char] = {
                "pixel_equal": equal,
                "max_channel_error": error,
                "shape_match": 1.0 if equal else None,
                "size_px": [w, h],
                "source_rect": source["source_rect"],
            }
            if bank == "main_glyphs":
                index = int(char)
                x, y = (index % 5) * 320, (index // 5) * 180
                contact.blit(
                    font.render(char + "  source / app / overlay", True, (198, 225, 225)),
                    (x + 3, y + 3),
                )
                contact.blit(expected, (x + 8, y + 32))
                contact.blit(actual, (x + 112, y + 32))
                over = expected.copy()
                actual.set_alpha(128)
                over.blit(actual, (0, 0))
                contact.blit(over, (x + 216, y + 32))
                contact.blit(
                    font.render("100% pixels" if equal else "MISMATCH", True, (145, 230, 195)),
                    (x + 3, y + 140),
                )
    save(contact, "numerals_overlay.png")
    roles_image = pygame.Surface((1560, 5 * 160))
    roles_image.fill((0, 0, 0))
    for i, bank in enumerate(numeric["roles"]):
        roles_image.blit(font.render(bank, True, (195, 225, 225)), (3, i * 160))
        runs = tuple(Numeric910(bank, char, 4 + j * 24) for j, char in enumerate("0123456789"))
        roles_image.blit(skin.info(zero, runs), (0, i * 160 + 25))
    save(roles_image, "numerals_roles.png")
    return {
        "source_hashes": source_hashes,
        "roles": results,
        "all_50_pixel_equal": all(
            e["pixel_equal"] for values in results.values() for e in values.values()
        ),
    }


def letter_checks(data, skin):
    """Read displayed emitter centres back and check their source point tables."""
    mismatches = []
    thick = []
    bounds = []
    count = 0
    emitter_peak = pygame.surfarray.array3d(skin.text_dot)[..., 1].max()
    for bank in BANKS:
        for char, rows in data[bank].items():
            count += 1
            mask = pixels(rows)
            if solid_squares(mask).any():
                thick.append(bank + ":" + char)
            yy, xx = np.where(mask)
            measured = [
                int(xx.min()),
                int(yy.min()),
                int(xx.max() - xx.min() + 1),
                int(yy.max() - yy.min() + 1),
            ]
            if measured != data["glyph_dimensions"][bank][char]:
                bounds.append(bank + ":" + char)
            grid_rows = skin.profile.data["info_grid"][1]
            height = skin.profile.data["info_roi"][3]
            points = np.zeros((grid_rows, 256))
            points[:, 10 : 10 + mask.shape[1]] = mask
            field = rgb(skin.info(points))
            observed = np.zeros_like(mask)
            for row, col in np.ndindex(mask.shape):
                x = round((col + 10 + 0.5) * 1560 / 256) + skin.text_offset[0]
                y = round((row + 0.5) * height / grid_rows) + skin.text_offset[1]
                patch = field[max(0, y - 1) : min(height, y + 2), x - 1 : x + 2, 1]
                observed[row, col] = patch.max() > emitter_peak * 0.45
            if not np.array_equal(observed, mask):
                mismatches.append(bank + ":" + char)
    identity = json.loads((REFERENCES / "chaparral_source.json").read_text(encoding="utf-8"))
    correct_font = (
        data["font_provenance"]["family"] == "Chaparral Pro"
        and data["font_provenance"]["file_sha256"] == identity["sha256"]
    )
    return {
        "font": "Chaparral Pro",
        "correct_font_identity": correct_font,
        "entries": count,
        "thick_entries": thick,
        "bounds_mismatches": bounds,
        "rendered_point_mismatches": mismatches,
        "japanese": "Existing provisional glyphs; not supplied by Chaparral",
    }


def main():
    """Save overlays and reject any loss or change in the canonical numeral pixels."""
    REPORT.mkdir(parents=True, exist_ok=True)
    pygame.font.init()
    profile = Profile910()
    data = json.loads((profile.folder / "glyphs.json").read_text(encoding="utf-8"))
    skin = Skin910(profile)
    result = {
        "basis": "User-selected restored-aid numerals and user-provided Chaparral Pro",
        "original_device_99_claimed": False,
        "comparison_tolerance_px": 0,
    }
    result["numerals"] = numeric_checks(data, skin)
    result["letters"] = letter_checks(data, skin)
    c = Controller910(
        profile,
        no_audio=True,
        clock=lambda: 0,
        output=Mock(),
        wall_clock=lambda: datetime(2026, 11, 6, 11, 43, tzinfo=timezone(timedelta(hours=9))),
    )
    try:
        catalogs.REPORT = REPORT
        catalogs.glyph_catalog(data)
        result["pages"] = catalogs.page_catalog(c, skin)
        for name in ("playback", "clock", "volume", "brand", "tuner"):
            c.state.volume_until = 0
            c.state.brand = False
            c.handle("source_TUNER" if name == "tuner" else "source_CD")
            if name == "clock":
                c.state.source_info_page = 5
            if name == "volume":
                c.state.volume_until = 10
                c.state.volume_db = -32
            if name == "brand":
                c.state.brand = True
            save(skin.render(c.tick()), name + ".png")
    finally:
        c.close()
    letters = result["letters"]
    result["pass"] = (
        result["numerals"]["all_50_pixel_equal"]
        and all(result["numerals"]["source_hashes"].values())
        and letters["correct_font_identity"]
        and not letters["thick_entries"]
        and not letters["bounds_mismatches"]
        and not letters["rendered_point_mismatches"]
    )
    (REPORT / "verification.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "all_50_pixel_equal": result["numerals"]["all_50_pixel_equal"],
                "letters": letters,
                "pass": result["pass"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return int(not result["pass"])


if __name__ == "__main__":
    raise SystemExit(main())
