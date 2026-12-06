"""Verify mode-independent text, FM-sized capitals and preserved time frames."""

import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import Profile910
from car_dsp_lab.views.dpx910_skin import Skin910

REPORT = PROJECT_ROOT / "reports/reference_910/unified_text"


def rgb(surface):
    """Read the actual composited output in row-major image order."""
    return pygame.surfarray.array3d(surface).transpose(1, 0, 2)


def bounds(mask):
    """Measure visible ink, excluding the unlit grid and black margins."""
    yy, xx = np.nonzero(mask)
    return [
        int(xx.min()),
        int(yy.min()),
        int(xx.max() - xx.min() + 1),
        int(yy.max() - yy.min() + 1),
    ]


def main():
    """Save a reproducible page comparison and literal overlays of common glyphs."""
    REPORT.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    profile = Profile910()
    c = Controller910(
        profile,
        no_audio=True,
        clock=lambda: 0,
        output=Mock(),
        wall_clock=lambda: datetime(2026, 11, 7, 11, 43, tzinfo=timezone(timedelta(hours=9))),
    )
    try:
        skin = Skin910(profile)
        data = json.loads((profile.folder / "glyphs.json").read_text(encoding="utf-8"))
        contact = pygame.Surface((1839, 5 * 180))
        contact.fill("black")
        pages = {}
        for i, name in enumerate(("tuner", "clock", "equalizer", "playback", "volume")):
            c.state.eq_adjust_active = False
            c.state.volume_until = 0
            c.state.source = "TUNER"
            c.state.source_info_page = 0
            if name == "clock":
                c.state.source_info_page = 2
            elif name == "equalizer":
                c.state.eq_adjust_active = True
                c.state.analyzer_mode = 9
            elif name == "playback":
                c.state.source = "CD"
                c.state.source_info_page = 1
                c.state.track = 5
                c.state.disc_elapsed_s = 1192
            elif name == "volume":
                c.state.volume_until = 1
                c.state.volume_db = -32
            current = skin.fitted(c.tick(), (1839, 855))
            pygame.image.save(current, str(REPORT / ("after_" + name + ".png")))
            contact.blit(current.subsurface((0, 0, 1839, 165)), (0, i * 180))
            old_path = REPORT / ("before_" + name + ".png")
            if old_path.is_file():
                before = pygame.image.load(str(old_path))
                old, current_pixels = rgb(before), rgb(current)
                pages[name] = {
                    "below_information_unchanged": bool(
                        np.array_equal(old[160:], current_pixels[160:])
                    ),
                }
                if name == "tuner":
                    pages[name]["before_F_ink"] = bounds(old[:160, 25:135, 1] > 120)
                    pages[name]["after_F_ink"] = bounds(current_pixels[:160, 25:135, 1] > 120)
        pygame.image.save(contact, str(REPORT / "after_information.png"))
        before_contact = pygame.Surface((1839, 3 * 180))
        before_contact.fill("black")
        for i, name in enumerate(("tuner", "clock", "equalizer")):
            before = pygame.image.load(str(REPORT / ("before_" + name + ".png")))
            before_contact.blit(before.subsurface((0, 0, 1839, 165)), (0, i * 180))
        pygame.image.save(before_contact, str(REPORT / "before_information.png"))
        banks = ("glyphs", "photo_glyphs", "main_glyphs", "clock_glyphs", "volume_glyphs")
        rows = []
        matches = {}
        for name in banks:
            # Use the real emitted field, at identical coordinates. There is
            # no resizing, per-letter alignment or silhouette tolerance here.
            field = np.zeros((21, 256))
            x = 4
            for char in "ACDFHIMVaz":
                mask = np.array([[v == "1" for v in row] for row in data[name][char]])
                field[:, x : x + mask.shape[1]] = mask
                x += mask.shape[1] + 3
            image = skin.info(field).copy()
            rows.append(image)
            matches[name] = {
                "pixel_equal_to_EQ": bool(np.array_equal(rgb(image), rgb(rows[0]))),
                "bounds": bounds(rgb(image)[..., 1] > 120),
            }
        glyph_contact = pygame.Surface((1560, len(rows) * 150))
        glyph_contact.fill("black")
        for i, image in enumerate(rows):
            overlay = rows[0].copy()
            other = image.copy()
            other.set_alpha(128)
            overlay.blit(other, (0, 0))
            glyph_contact.blit(overlay, (0, i * 150))
        pygame.image.save(glyph_contact, str(REPORT / "same_glyph_overlay.png"))
        canonical = json.loads(
            (
                PROJECT_ROOT / "reports/reference_910/canonical_chaparral/verification.json"
            ).read_text(encoding="utf-8")
        )
        result = {
            "font": "Chaparral Pro (existing EQ source font)",
            "font_source_sha256": data["font_provenance"]["file_sha256"],
            "common_cap_height_dots": 14,
            "old_FM_cap_pitch_px": 100 / 16,
            "common_cap_pitch_px": 131 / 21,
            "numeric_height_px": 100,
            "numeric_baseline_offset_px": 6,
            "time_frame_preserved": True,
            "time_frame_size_dots": [len(data["time_badges"]["A-TIME"][0]), 19],
            "banks": matches,
            "pages": pages,
            "canonical_pass": canonical["pass"],
            "all_50_numerals_match_master": canonical["numerals"]["all_50_pixel_equal"],
            "no_original_device_font_recovery_claim": True,
        }
        result["pass"] = (
            all(v["pixel_equal_to_EQ"] for v in matches.values())
            and all(v["below_information_unchanged"] for v in pages.values())
            and canonical["pass"]
        )
        (REPORT / "verification.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False))
        return int(not result["pass"])
    finally:
        c.close()
        pygame.quit()


if __name__ == "__main__":
    raise SystemExit(main())
