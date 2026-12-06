"""Compare actual Pygame Hall pixels with fixed optical references and EQ baseline.

Master reproduction and agreement with photographed factory shapes are reported
separately. In particular, the source contains two unequal optical l readings;
using one common l cannot claim 99% agreement with both camera silhouettes.
"""

import hashlib
import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from prepare_dpx9000_hall import QUAD, TIMES
from rebuild_dpx9000_art import HEADER
from review_dpx9000_effects import f1, rectify, source_frame
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import EQ_EXAMPLES, Info9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_modes import ASSETS
from car_dsp_lab.views.dpx9000_text import Text9000
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/hall_buttons_20261115"
REFERENCE = OUT.parent / "hall_header_20261113"


def mask(rows):
    """Read the binary source master without any shape threshold adjustment."""
    return np.array([[v == "1" for v in row] for row in rows], bool)


def image(rgb):
    """Convert row-major RGB analysis pixels to a Pygame surface."""
    return pygame.surfarray.make_surface(np.asarray(rgb, np.uint8).transpose(1, 0, 2))


def digest(data):
    """Fingerprint the actual byte output, not just configuration values."""
    return hashlib.sha256(data).hexdigest()


def baseline(font, display):
    """Repeat exactly the pre-edit EQ/numeral/cheetah observations."""
    signatures = {}
    for info in (
        Info9000("eq", "Rock"),
        Info9000("eq", "Pops"),
        Info9000("eq_band", "1kHz", value="+03"),
        Info9000("eq_band", "16kHz", value="-1.5"),
        Info9000("eq_entry", "EQ調整モード", offset=60),
        Info9000("tuner"),
        Info9000("clock", source="TUNER", period="AM", value="11:43"),
    ):
        signatures[str(info)] = digest(pygame.image.tobytes(font.render(info), "RGB"))
    for name, gains in EQ_EXAMPLES.items():
        for bit, value in enumerate(display.patterns.eq_curve(gains)):
            signatures[f"curve:{name}:{bit}"] = digest(value.tobytes())
    for age in (0, 0.6, 0.8, 1.2, 1.8, 2.4):
        signatures[f"cheetah:{age}"] = digest(display.patterns.cheetah(age).tobytes())
        red, white = display.patterns.eq_sweep(
            EQ_EXAMPLES["Pops"],
            EQ_EXAMPLES["Dance"],
            age / 20,
            *display.patterns.eq_curve(EQ_EXAMPLES["Dance"]),
        )
        signatures[f"eq_sweep:{age}"] = digest(red.tobytes() + white.tobytes())
    return signatures


def native_symbol():
    """Read the same fixed nine exposures at narrow cores, not diffuse glow."""
    sy, sx = coordinates(QUAD, 33, 17)
    samples, crops = [], []
    for second in TIMES:
        raw = source_frame("youtube", second)
        smooth = gaussian_filter(raw.astype(float), (0.35, 0.35, 0))
        samples.append(
            np.max(
                [
                    np.stack(
                        [
                            map_coordinates(smooth[..., c], [sy + dy, sx + dx], order=1)
                            for c in range(3)
                        ],
                        -1,
                    )
                    for dy, dx in ((0, 0), (-0.25, 0), (0.25, 0), (0, -0.25), (0, 0.25))
                ],
                0,
            )
        )
        crops.append(rectify(raw, QUAD, (660, 340)))
    red, green, blue = np.moveaxis(np.median(samples, 0), -1, 0)
    return (green > 235) & (blue > 220) & (green >= red * 0.9), np.median(crops, 0)


def main():
    """Save overlays and distinguish source uncertainty from renderer fidelity."""
    pygame.display.init()
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    font = Text9000()
    display = Display9000(config)
    display.action("skip")
    actual_header = font.render(Info9000("dsp", "Theater"))
    pygame.image.save(actual_header, str(OUT / "implemented_header.png"))
    master = json.loads((ASSETS / "hall_header.json").read_text(encoding="utf-8"))
    candidate = json.loads((REFERENCE / "candidate.json").read_text(encoding="utf-8"))
    actual = pygame.surfarray.array3d(actual_header).transpose(1, 0, 2)
    xs = np.rint((np.arange(33) + 0.5) * 1560 / 256).astype(int) + round(35 * 1560 / 256)
    ys = np.rint((np.arange(17) + 2.5) * 131 / 21).astype(int)
    symbol = actual[np.ix_(ys, xs)][..., 1] > 130
    expected, native = native_symbol()
    portions = {"whole": np.ones((17, 33), bool)}
    portions["border"] = np.zeros((17, 33), bool)
    portions["border"][[0, -1]] = True
    portions["border"][:, [0, -1]] = True
    for name, bounds in (
        ("left_diamond", (1, 1, 13, 14)),
        ("crossing", (10, 1, 14, 11)),
        ("floor", (1, 11, 31, 5)),
    ):
        x, y, w, h = bounds
        portions[name] = np.zeros((17, 33), bool)
        portions[name][y : y + h, x : x + w] = True
    symbol_scores = {name: f1(symbol[area], expected[area]) for name, area in portions.items()}
    # The entire word is registered/scaled once; never fit individual letters.
    prefix_rect = pygame.Rect(
        round(2 * 1560 / 256), round(2 * 131 / 21), *font.hall_prefix.get_size()
    )
    prefix = actual_header.subsurface(prefix_rect)
    recovered = pygame.surfarray.array3d(prefix).transpose(1, 0, 2)[..., 1] > 127
    source_letters, adopted_letters = mask(candidate["hall_rows"]), mask(master["hall_rows"])

    def projected(value):
        """Apply the same whole-word optical transform once to both references."""
        scaled = pygame.transform.smoothscale(
            image(value[..., None] * np.array((190, 255, 248))), prefix.get_size()
        )
        return pygame.surfarray.array3d(scaled).transpose(1, 0, 2)[..., 1] > 127

    source_projected, adopted_projected = projected(source_letters), projected(adopted_letters)
    letter_scores = {}
    for name, bounds in master["letter_bounds_xywh"].items():
        x, y, w, h = bounds
        # One global scale maps all glyphs; no per-letter fitting or offsets.
        left, top = round(x * prefix.get_width() / 165), round(y * prefix.get_height() / 87)
        right = round((x + w) * prefix.get_width() / 165)
        bottom = round((y + h) * prefix.get_height() / 87)
        crop = np.s_[top:bottom, left:right]
        letter_scores[name] = {
            "optical_bounds_xywh": bounds,
            "render_vs_adopted_master": f1(recovered[crop], adopted_projected[crop]),
            "render_vs_source_exposure": f1(recovered[crop], source_projected[crop]),
        }
    source_mask = image(expected[..., None] * np.array((190, 255, 248)))
    actual_symbol = actual_header.subsurface(
        (round(35 * 1560 / 256), 0, font.hall_symbol.get_width(), 131)
    ).subsurface((0, round(2 * 131 / 21), font.hall_symbol.get_width(), round(17 * 131 / 21)))
    panels = (image(native), pygame.transform.smoothscale(actual_symbol, (660, 340)))
    overlay = panels[0].copy()
    translucent = panels[1].copy()
    translucent.set_alpha(128)
    overlay.blit(translucent, (0, 0))
    sheet = pygame.Surface((1980, 380))
    labels = pygame.font.SysFont("arial", 19)
    for i, (title, panel) in enumerate(
        zip(
            ("Registered source (nine exposures)", "Actual Pygame symbol", "50% Overlay"),
            (*panels, overlay),
        )
    ):
        sheet.blit(labels.render(title, True, (235, 245, 245)), (i * 660 + 4, 4))
        sheet.blit(panel, (i * 660, 35))
    pygame.image.save(sheet, str(OUT / "symbol_overlay.png"))
    pygame.image.save(
        pygame.transform.scale(source_mask, (660, 340)), str(OUT / "symbol_reference_cores.png")
    )
    # Compare directly at render resolution. A down-and-up inverse mapping
    # would introduce a second filter and shift thin edges by one pixel.
    word_overlay = np.zeros((*recovered.shape, 3), np.uint8)
    word_overlay[source_projected] += np.array((200, 80, 0), np.uint8)
    word_overlay[recovered] += np.array((0, 170, 230), np.uint8)
    pygame.image.save(
        pygame.transform.scale(image(word_overlay), (990, 522)),
        str(OUT / "hall_letters_overlay.png"),
    )
    raw = source_frame("youtube", 90)
    pygame.image.save(
        image(rectify(raw, HEADER, (1640, 174))), str(OUT / "header_reference_aid.png")
    )
    display.action("dsp")
    entry_signatures = []
    for second in (0, 0.6, 1.2, 2, 2.6, 4):
        visual = display.tick(second, [0] * 11, 0, np.zeros(11))
        canvas = renderer.canvas([0] * 11, visual=visual)
        pygame.image.save(canvas, str(OUT / f"dsp_{second:g}s.png"))
        entry_signatures.append(
            {
                "second": second,
                "kind": visual.info.kind,
                "text": visual.info.text,
                "offset": visual.info.offset,
            }
        )
    before = json.loads((OUT / "baseline.json").read_text(encoding="utf-8"))
    unchanged = {key: value == before.get(key) for key, value in baseline(font, display).items()}
    old_club = (
        PROJECT_ROOT
        / "backups/dpx9000_hall_buttons_20261115/src/car_dsp_lab/assets/dpx9000/club_disco.json"
    )
    club_equal = digest((ASSETS / "club_disco.json").read_bytes()) == digest(old_club.read_bytes())
    report = {
        "symbol_fixed_reference_scores": symbol_scores,
        "letters": letter_scores,
        "factory_font_99_percent_confirmed": False,
        "master_note": master["limitations"],
        "eq_and_common_output_unchanged": unchanged,
        "club_asset_unchanged": club_equal,
        "entry_timeline": entry_signatures,
    }
    (OUT / "review.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return (
        0
        if min(item["f1"] for item in symbol_scores.values()) >= 0.9
        and all(item["render_vs_adopted_master"]["f1"] >= 0.99 for item in letter_scores.values())
        and all(unchanged.values())
        and club_equal
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
