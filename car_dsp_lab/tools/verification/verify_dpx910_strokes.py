"""Legacy page and upper glyph catalog helpers; current checks are upper-only.

Outputs stay in reports/reference_910/digits_dsp. The reference photographs are
read-only, and neither audio files nor Windows settings are changed.
"""

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from dpx910_strokes import pixels

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx910 import PAGES

REPORT = PROJECT_ROOT / "reports/reference_910/digits_dsp"


def page_catalog(controller, skin):
    """Render every source page plus mode, title, loading and popup paths."""
    c = controller
    rows = []

    def field():
        """Include the separate canonical numeral layer in every captured page."""
        frame = c.tick()
        return skin.info(frame.info_pixels, frame.numbers).copy()

    for source_name, pages in PAGES.items():
        c.handle("source_" + source_name)
        for i, page in enumerate(pages):
            c.state.source_info_page = i
            c.state.disc_title = "夜のドライブ 音楽曲名"
            c.state.track_title = "アーティスト 0123456789"
            c.state.dnps = c.state.snps = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            rows.append((source_name + " / " + page, field()))
    c.handle("source_MD")
    c.state.loading = True
    rows.append(("Loading", field()))
    c.state.loading = False
    c.state.brand = True
    rows.append(("Brand", field()))
    c.state.brand = False
    for mode in range(10):
        c.state.analyzer_mode = mode
        c.state.eq_adjust_active = True
        c.state.last_eq_action = 0
        rows.append(("EQ / mode " + str(mode), field()))
    c.state.eq_adjust_active = False
    for db in (-80, -56, -32, -8, 0):
        c.state.volume_db, c.state.volume_until = db, 10
        rows.append(("Volume " + str(db), field()))
    c.state.volume_until = 0
    canvas = pygame.Surface((1560, len(rows) * 160))
    canvas.fill((0, 0, 0))
    label_font = pygame.font.SysFont("meiryo", 19)
    for i, (title, field) in enumerate(rows):
        canvas.blit(label_font.render(title, True, (193, 219, 220)), (4, i * 160))
        canvas.blit(field, (0, i * 160 + 25))
    pygame.image.save(canvas, str(REPORT / "all_pages.png"))
    return [title for title, _ in rows]


def glyph_catalog(data):
    """Expose every supported glyph and the clock's actual dot positions."""
    font = pygame.font.SysFont("meiryo", 16)
    for name in (
        "glyphs",
        "photo_glyphs",
        "main_glyphs",
        "volume_glyphs",
        "time_badges",
        "clock_glyphs",
        "clock_periods",
    ):
        bank = data[name]
        cell_width = max(160, max(len(rows[0]) for rows in bank.values()) * 3 + 20)
        canvas = pygame.Surface((6 * cell_width, 32 + ((len(bank) + 5) // 6) * 100))
        canvas.fill((0, 0, 0))
        canvas.blit(font.render(name, True, (203, 225, 225)), (4, 3))
        for i, (char, pattern) in enumerate(bank.items()):
            left, top = (i % 6) * cell_width, 32 + (i // 6) * 100
            canvas.blit(font.render(char, True, (203, 225, 225)), (left + 3, top))
            mask = pixels(pattern)
            for y, x in np.ndindex(mask.shape):
                color = (126, 239, 210) if mask[y, x] else (12, 23, 24)
                pygame.draw.circle(canvas, color, (left + 6 + x * 3, top + 27 + y * 3), 1)
        pygame.image.save(canvas, str(REPORT / ("font_" + name + ".png")))
    mask = pixels(data["clock_icon"])
    ring = pixels(data["clock_separator"])
    canvas = pygame.Surface((560, 310))
    canvas.fill((0, 0, 0))
    for panel, title in enumerate(("時計の点灯位置", "消灯枠の確認用色表示")):
        left = panel * 280
        canvas.blit(font.render(title, True, (203, 225, 225)), (left + 5, 3))
        for y, x in np.ndindex(mask.shape):
            color = (126, 239, 210) if mask[y, x] else (13, 23, 25)
            if panel and ring[y, x]:
                color = (232, 84, 190)
            pygame.draw.circle(canvas, color, (left + 18 + x * 13, 42 + y * 12), 4)
    pygame.image.save(canvas, str(REPORT / "clock_dots.png"))


def main():
    """Run the current photograph and DSP acceptance checks."""
    from verify_dpx910_digits_dsp import main as verify

    return verify()


if __name__ == "__main__":
    raise SystemExit(main())
