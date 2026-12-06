"""Audit shared characters, upper icons, measured EQ and offscreen page layouts.

The font master is the user-approved replacement, not the factory typeface.
Camera point comparisons concern observed cells rather than invented detail.
No native window or audio output is opened by this tool.
"""

import json
import os
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import HD, coordinates
from review_dpx9000_effects import OUT, f1, native_occupancy, occupancy, rectify, save, source_frame
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import EQ_EXAMPLES, Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.dpx9000_text import ASSETS, COMMON, Text9000
from car_dsp_lab.views.reference_view import ReferenceRenderer, ReferenceView


def bounds(mask):
    """Record lit width/height, excluding empty bearings and window margins."""
    y, x = np.nonzero(mask)
    return [int(np.ptp(x) + 1), int(np.ptp(y) + 1)] if len(x) else [0, 0]


def font_audit(font):
    """Compare each Latin grid and each numerical optical sprite to its master."""
    common = json.loads((COMMON / "glyphs.json").read_text(encoding="utf-8"))
    results = []
    for char, rows in common["glyphs"].items():
        if char in "調整モード":
            continue
        expected = np.array([[v == "1" for v in row] for row in rows])
        actual = np.array([[v == "1" for v in row] for row in font.bank[char]])
        results.append(
            {
                "character": char,
                "kind": "Chaparral/common grid",
                "lit_size_dots": bounds(actual),
                "same_size": actual.shape == expected.shape,
                **f1(actual, expected),
            }
        )
    for char, details in font.numerals.items():
        master = pygame.surfarray.array3d(font.atlas.subsurface(details["atlas"]))
        drawn = pygame.surfarray.array3d(font.glyph(char))
        actual = drawn[: master.shape[0], font.numeric_top : font.numeric_top + master.shape[1]]
        results.append(
            {
                "character": char,
                "kind": "restored-aid optical sprite",
                "lit_size_px": bounds((actual.max(2) > 0).T),
                "same_size": actual.shape == master.shape,
                "same_rgb": bool(np.array_equal(actual, master)),
                **f1(actual.max(2) > 0, master.max(2) > 0),
            }
        )
    return {
        "scope": "User-approved common masters; not 99% against the factory typeface",
        "all_passed_99": all(r["f1"] >= 0.99 and r["same_size"] for r in results),
        "characters": results,
        "japanese": {
            "font": "Meiryo (user-approved substitute)",
            "characters": list("調整モード"),
            "factory_match_claimed": False,
        },
    }


def icon_audit(font, metadata):
    """Read source cores independently and compare actual Pygame emitter centres."""
    results = []
    for name, data in metadata["icons"].items():
        cols, rows = data["grid"]
        raw = source_frame(data["source"], data["time_s"])
        yy, xx = coordinates(data["quad_xy"], cols, rows)
        smooth = gaussian_filter(raw.astype(float), (0.35, 0.35, 0))
        radius = data["sample_radius"]
        samples = [
            np.stack(
                [map_coordinates(smooth[..., c], [yy + dy, xx + dx], order=1) for c in range(3)], -1
            )
            for dy, dx in ((0, 0), (-radius, 0), (radius, 0), (0, -radius), (0, radius))
        ]
        r, g, b = np.moveaxis(np.max(samples, 0), -1, 0)
        expected = (g > data["core_green_gt"]) & (b > data["core_blue_gt"]) & (g >= r * 0.95)
        surface = font.symbol(name)
        rgb = pygame.surfarray.array3d(surface).transpose(1, 0, 2)
        y, x = np.meshgrid(np.arange(rows) + 2, np.arange(cols), indexing="ij")
        px = np.round((x + 0.5) * 1560 / 256).astype(int)
        py = np.round((y + 0.5) * 131 / 21).astype(int)
        actual = rgb[py, px, 1] > 140
        score = f1(actual, expected)
        record = {
            "icon": name,
            "time_s": data["time_s"],
            "grid": data["grid"],
            **score,
            "scope": "Observed core occupancy on calibrated grid; sub-dot silhouette remains camera-limited",
        }
        results.append(record)
        reference = rectify(raw, data["quad_xy"], (cols * 12, rows * 12))
        top = round(2 * 131 / 21)
        bottom = round((2 + rows) * 131 / 21)
        image = pygame.transform.smoothscale(
            surface.subsurface((0, top, surface.get_width(), bottom - top)), (cols * 12, rows * 12)
        )
        app = pygame.surfarray.array3d(image).transpose(1, 0, 2)
        save(reference, OUT / f"icon_{name}_reference.png")
        save(app, OUT / f"icon_{name}_app.png")
        save(
            ((reference.astype(float) + app) / 2).astype(np.uint8), OUT / f"icon_{name}_overlay.png"
        )
    return results


def eq_audit(display, renderer, config):
    """Compare measured named curves without changing the source thresholds."""
    results = []
    for name, second in (("Pops", 154.0), ("Dance", 158.0), ("Vocal", 162.0), ("Flat", 164.0)):
        red, white = display.patterns.eq_curve(EQ_EXAMPLES[name])
        canvas = renderer.canvas([0] * 11, visual=Visual9000(Info9000("eq", name), red, white))
        app = pygame.surfarray.array3d(canvas.subsurface(config.center_roi)).transpose(1, 0, 2)
        actual = occupancy(app, "youtube", rendered=True)
        candidates = []
        for offset in (-1 / 30, 0, 1 / 30):
            raw = source_frame("youtube", second + offset)
            expected = native_occupancy(raw, HD, "youtube")
            score = f1(np.stack(actual), np.stack(expected))
            candidates.append((score["f1"], score, offset, raw))
        _, score, offset, raw = max(candidates, key=lambda v: v[0])
        record = {
            "name": name,
            "time_s": second,
            "gains_display_only": EQ_EXAMPLES[name],
            **score,
            "exposure_offset_s": offset,
            "exposure_candidates": [{"offset_s": v[2], **v[1]} for v in candidates],
            "passed_90": score["f1"] >= 0.9,
        }
        results.append(record)
        reference = rectify(raw, HD, config.center_roi[2:])
        save(reference, OUT / f"eq_{name}_reference.png")
        save(app, OUT / f"eq_{name}_app.png")
        save(((reference.astype(float) + app) / 2).astype(np.uint8), OUT / f"eq_{name}_overlay.png")
        pygame.image.save(canvas, str(OUT / f"eq_{name}_canvas.png"))
    return {
        "scope": "Named photographed display examples, not measured acoustic filter responses",
        "alignment": "Same predeclared +/- one 30Hz exposure frame as the mode review; RGB rules unchanged",
        "all_passed_90": all(r["passed_90"] for r in results),
        "curves": results,
        "Rock": "Provisional curve: source entry lacks a simultaneous Rock name",
    }


def text_pages(font):
    """Show all page families at the common scale for visual inspection."""
    pages = [
        Info9000("tuner"),
        Info9000("clock", source="CD", period="PM", value="11:59"),
        Info9000("playback", source="MD4", track=44, badge="P-TIME", value="99:59"),
        Info9000("playback", source="CD", track=5, badge="A-TIME", value="19:52"),
        Info9000("eq", "Pops"),
        Info9000("eq", "500Hz  +4.5"),
        Info9000("text", "EQ調整モード"),
        Info9000("source", "Tuner", source="TUNER", offset=-65),
        Info9000("source", "DISC-CH", source="DISC_CH", offset=-50),
        Info9000("source", "Aux Mode", source="AUX"),
    ]
    sheet = pygame.Surface((1560, len(pages) * 141))
    for index, page in enumerate(pages):
        sheet.blit(font.render(page), (0, index * 141))
    pygame.image.save(sheet, str(OUT / "text_pages.png"))


def banner_audit():
    """Check measured translation in the unclipped part of both source banners."""
    path = OUT.parent / "number_study/source_header_motion.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    results = []
    for name, start, hold, leading, span in (
        ("tuner", 381.4, 43 / 60, 65, (382.1, 382.5)),
        ("disc", 382.8, 8 / 15, 50, (383.3, 383.6)),
    ):
        frames = [v for v in data[name] if span[0] <= v["time_s"] <= span[1]]
        errors = []
        for frame in frames:
            col = leading - max(0, frame["time_s"] - start - hold) * 139
            predicted_x = 590.25 + col * 670.5 / 256
            errors.append((predicted_x - frame["x_min"]) * 256 / 670.5)
        results.append(
            {
                "source": name,
                "hold_s": hold,
                "velocity_columns_s": 139,
                "samples": len(errors),
                "maximum_error_columns": max(map(abs, errors)),
                "passed_one_dot": max(map(abs, errors)) <= 1,
            }
        )
    return results


def previews(config, photo, scene, renderer):
    """Save full layouts without displaying a window or acquiring audio devices."""
    clock = [100.0]
    controller = ReferenceController(
        config,
        no_audio=True,
        character_scene=scene,
        clock=lambda: clock[0],
        output=Mock(no_audio=True),
    )
    controller.display.action("skip")
    view = ReferenceView(renderer)
    captures = []
    for name, action, panel in (
        ("character", None, "display"),
        ("clock", "clock", "display"),
        ("eq", "eq_preset", "eq"),
        ("heart", "mode_next", "display"),
    ):
        if action:
            controller.display.action(action)
        if name == "eq":
            controller.display.action("eq_preset")  # Show the independently named Pops example.
        if name == "heart":
            controller.display.state.custom = False
            controller.display.state.analyzer = 2
            controller.display.state.eq_active = False
        clock[0] += 1
        controller.tick()
        # A deterministic visual PCM snapshot, without playing a test tone.
        controller.target = np.linspace(0.25, 0.85, 11)
        controller.analyzer.values = controller.target.copy()
        controller.frame_step = 4
        controller.visual = controller.display.tick(
            controller.character_clock.elapsed, controller.analyzer.heights, 4, controller.target
        )
        controller.notice = (
            "オフスクリーン描画の確認画像（実ウィンドウのスクリーンショットではありません）"
        )
        screen = pygame.Surface((1280, 900))
        view.panel = panel
        view.draw(screen, controller)
        path = OUT / f"preview_{name}.png"
        pygame.image.save(screen, str(path))
        captures.append(screen)
    sheet = pygame.Surface((1280, 900))
    for i, image in enumerate(captures):
        sheet.blit(pygame.transform.smoothscale(image, (640, 450)), (i % 2 * 640, i // 2 * 450))
    pygame.image.save(sheet, str(OUT / "preview_overview.png"))
    controller.close()


def main():
    """Generate independent audit records and inspectable offscreen artifacts."""
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    display = Display9000(config)
    font = Text9000()
    metadata = json.loads((ASSETS / "effects.json").read_text(encoding="utf-8"))
    report = {
        "fonts": font_audit(font),
        "icons": icon_audit(font, metadata),
        "eq": eq_audit(display, renderer, config),
        "banners": banner_audit(),
        "native_window_shown": False,
    }
    text_pages(font)
    previews(config, photo, scene, renderer)
    (OUT / "information_results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "fonts_99": report["fonts"]["all_passed_99"],
                "icons": report["icons"],
                "eq": report["eq"],
                "banners": report["banners"],
            },
            ensure_ascii=False,
        )
    )
    pygame.quit()


if __name__ == "__main__":
    main()
