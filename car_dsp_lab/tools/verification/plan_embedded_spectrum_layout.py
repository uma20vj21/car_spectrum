"""Draw proposed embedded display bounds without changing the application.

The button dimensions follow DeckPanel's desktop layout at 1086 by 653 logical
pixels. Report headings and AUX text are schematic labels, not device glyphs.
"""

import json
import os
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

from car_dsp_lab.common.paths import PROJECT_ROOT

OUT = PROJECT_ROOT / "reports/embedded_spectrum_plan_20261115"
BODY = (1086, 653)
HEADING = 54


def label_font(size):
    """Use an installed Japanese font only for explanatory report labels."""
    for name in ("meiryo.ttc", "YuGothM.ttc"):
        path = Path("C:/Windows/Fonts") / name
        if path.is_file():
            return pygame.font.Font(str(path), size)
    raise FileNotFoundError("配置案の日本語ラベル用フォントが見つかりません。")


def desktop_layout():
    """Return unchanged button rectangles and a proposed inner display area."""
    # Container: 12px margin + 10px padding + its 1px border on each side.
    inset = 23
    deck_width, deck_height = BODY[0] - inset * 2, BODY[1] - inset * 2
    scale = max(1, min(2.5, deck_width / 1056, deck_height / 592))
    display_height = deck_height - (10 + 64) * scale
    side = min(96 * scale, max(64 * scale, deck_width * 0.09))
    transport = min(144 * scale, max(100 * scale, deck_width * 0.135))
    volume = min(82 * scale, max(48 * scale, display_height * 0.13))
    buttons = {}
    left = inset + 10 * scale
    top = inset + display_height * 0.075
    for text, height, gap in (
        ("ラジオ＋", 44 * scale, 6 * scale),
        ("ラジオ−", 44 * scale, 10 * scale),
        ("音量＋", volume, 12 * scale),
        ("音量−", volume, 0),
    ):
        buttons[text] = [left, top, side, height]
        top += height + gap
    right = inset + deck_width - 12 * scale - transport
    for index, text in enumerate(("Open", "前の曲", "再生・停止", "次の曲")):
        buttons[text] = [
            right,
            inset + display_height * 0.065 + index * 50 * scale,
            transport,
            44 * scale,
        ]
    width = (deck_width - 36 * scale) / 7
    for index, text in enumerate(("機器／設定", "EQ", "DSP", "SPEANA", "DISP", "ATT", "SRC")):
        buttons[text] = [
            inset + index * (width + 6 * scale),
            inset + display_height + 10 * scale,
            width,
            64 * scale,
        ]
    safe_left = left + side + 14 * scale
    safe_right = right - 14 * scale
    return {
        "body": BODY,
        "buttons": buttons,
        "safe_rect": [safe_left, inset, safe_right - safe_left, display_height],
        "note": "Code-derived proposal only; final Flutter bounds require native verification.",
    }


def artwork(model):
    """Load the offscreen probe and remove only 910's existing fit margins."""
    image = pygame.image.load(str(OUT / f"{model}_fit_probe.png"))
    if model == "910":
        data = json.loads(
            (PROJECT_ROOT / "src/car_dsp_lab/assets/dpx910/selected_skin.json").read_text(
                encoding="utf-8"
            )
        )
        width, height = data["canvas"]
        fitted_height = round(image.get_width() * height / width)
        top = (image.get_height() - fitted_height) // 2
        image = image.subsurface((0, top, image.get_width(), fitted_height)).copy()
    return image


def draw_layout(model, layout):
    """Fit the complete display between the existing controls and label it."""
    image = pygame.Surface((BODY[0], BODY[1] + HEADING + 44))
    image.fill((8, 11, 18))
    normal, small = label_font(16), label_font(13)
    name = "DPX-9000MJ" if model == "9000" else "DPX-910MD"
    title = normal.render(f"配置案 {name}（未実装・操作ボタンは既存位置）", True, "#d6eee9")
    image.blit(title, (18, 12))
    x, y, width, height = layout["safe_rect"]
    pygame.draw.rect(image, "black", (x, y + HEADING, width, height))
    panel = artwork(model)
    factor = min(width / panel.get_width(), height / panel.get_height())
    panel = pygame.transform.smoothscale(
        panel, (round(panel.get_width() * factor), round(panel.get_height() * factor))
    )
    px = round(x + (width - panel.get_width()) / 2)
    py = round(y + (height - panel.get_height()) / 2)
    # Clear only the report's old header. The implemented font is not changed.
    header_height = round(panel.get_height() * (0.18 if model == "910" else 0.195))
    panel.fill("black", (0, 0, panel.get_width(), header_height))
    title = normal.render("AUX  ＜曲名を横スクロール＞", True, "#83f2dc")
    elapsed = normal.render("1:23", True, "#83f2dc")
    panel.blit(title, (12, max(4, header_height // 3)))
    panel.blit(elapsed, (panel.get_width() - 66, max(4, header_height // 3)))
    image.blit(panel, (px, py + HEADING))
    pygame.draw.rect(image, "#385151", (x, y + HEADING, width, height), width=1)
    for text, (left, top, button_width, button_height) in layout["buttons"].items():
        rect = pygame.Rect(left, top + HEADING, button_width, button_height)
        pygame.draw.rect(image, "#111b2a", rect, border_radius=6)
        pygame.draw.rect(image, "#52717a", rect, width=1, border_radius=6)
        label = normal.render(text, True, "#d6eee9")
        image.blit(label, label.get_rect(center=rect.center))
    caption = small.render(
        "枠線と上部の曲名・時間は配置説明用です。実装済みのAUX画面ではありません。",
        True,
        "#a8b9b9",
    )
    image.blit(caption, (18, HEADING + BODY[1] + 8))
    pygame.image.save(image, str(OUT / f"layout_{model}.png"))
    return [px, py, panel.get_width(), panel.get_height()]


def main():
    """Write reviewable layouts and numerical bounds under reports only."""
    pygame.font.init()
    layout = desktop_layout()
    layout["panels"] = {model: draw_layout(model, layout) for model in ("9000", "910")}
    (OUT / "layout_plan.json").write_text(
        json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
