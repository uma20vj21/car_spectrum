"""Check actual Pygame cores, observed circle fixtures and live-input behaviour.

Circle overlays use controlled measured poses. They do not claim that a random
audio-driven frame recovers the factory random sequence or undocumented mapping.
"""

import hashlib
import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from rebuild_dpx9000_art import HD
from review_dpx9000_effects import f1, rectify, source_frame
from review_dpx9000_fields import read_cores
from study_dpx9000_remaining import card, render

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import EQ_EXAMPLES, Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_bubbles import AquamarineBubbles, Bubble
from car_dsp_lab.processing.dpx9000_modes import ASSETS, DotSequence
from car_dsp_lab.views.dpx9000_text import Text9000
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/bold_aquamarine_20261115"
BACKUP = PROJECT_ROOT / "backups/dpx9000_bold_aquamarine_20261115"


def digest(data):
    """Compare exact approved bytes for artwork outside this correction."""
    return hashlib.sha256(data).hexdigest()


def image(rgb):
    """Convert row-major analysis pixels to a Pygame surface."""
    return pygame.surfarray.make_surface(np.asarray(rgb, np.uint8).transpose(1, 0, 2))


def baseline(font, display):
    """Keep EQ curves, sweep, cheetah, clock and ordinary font output unchanged."""
    result = {}
    for name, gains in EQ_EXAMPLES.items():
        r, w = display.patterns.eq_curve(gains)
        result["curve:" + name] = digest(r.tobytes() + w.tobytes())
    for age in (0, 0.04, 0.1, 0.15, 0.8, 1.2, 1.8, 2.4):
        r, w = display.patterns.eq_sweep(
            EQ_EXAMPLES["Pops"],
            EQ_EXAMPLES["Dance"],
            age,
            *display.patterns.eq_curve(EQ_EXAMPLES["Dance"]),
        )
        result["sweep:" + str(age)] = digest(r.tobytes() + w.tobytes())
        result["cheetah:" + str(age)] = digest(display.patterns.cheetah(age).tobytes())
    for info in (Info9000("tuner"), Info9000("clock", source="TUNER", period="AM", value="11:43")):
        result[str(info)] = digest(pygame.image.tobytes(font.render(info), "RGB"))
    return result


def glyphs(font):
    """Measure actual logo pixels at one common scale, with no letter-wise fitting."""
    report = {}
    for name, filename, key, logo in (
        ("EQ", "bold_eq.json", "rows", font.eq_prefix),
        ("Hall", "hall_header.json", "hall_rows", font.hall_prefix),
    ):
        data = json.loads((ASSETS / filename).read_text(encoding="utf-8"))
        source = np.array([[v == "1" for v in row] for row in data[key]])
        expected_image = pygame.transform.smoothscale(
            image(source[..., None] * np.array((190, 255, 248))), logo.get_size()
        )
        expected = pygame.surfarray.array3d(expected_image).transpose(1, 0, 2)[..., 1] > 127
        actual = pygame.surfarray.array3d(logo).transpose(1, 0, 2)[..., 1] > 127
        bounds = (
            {"E": (0, 0, 17, 25), "Q": (18, 0, 23, 26)}
            if name == "EQ"
            else data["letter_bounds_xywh"]
        )
        scores = {}
        for letter, (x, y, w, h) in bounds.items():
            left, top = (
                round(x * logo.get_width() / source.shape[1]),
                round(y * logo.get_height() / source.shape[0]),
            )
            right, bottom = (
                round((x + w) * logo.get_width() / source.shape[1]),
                round((y + h) * logo.get_height() / source.shape[0]),
            )
            scores[letter] = {
                "master_bounds_xywh": [x, y, w, h],
                **f1(actual[top:bottom, left:right], expected[top:bottom, left:right]),
            }
        old_name = "review_art.json" if name == "EQ" else filename
        old_data = json.loads(
            (BACKUP / "src/car_dsp_lab/assets/dpx9000" / old_name).read_text(encoding="utf-8")
        )
        old_rows = old_data["header"]["bold_eq"]["rows"] if name == "EQ" else old_data[key]
        old = np.array([[v == "1" for v in row] for row in old_rows])
        diff = np.zeros((*source.shape, 3), np.uint8)
        diff[old] += np.array((180, 70, 0), np.uint8)
        diff[source] += np.array((0, 180, 230), np.uint8)
        pygame.image.save(
            pygame.transform.scale(image(diff), (source.shape[1] * 8, source.shape[0] * 8)),
            str(OUT / f"{name}_before_after_overlay.png"),
        )
        report[name] = {
            "letters": scores,
            "changed_xy": np.argwhere(source != old)[:, ::-1].tolist(),
            "before_after_core_f1": f1(source, old),
            "factory_ROM_identity_claimed": False,
        }
    return report


def red_review(display, renderer, config):
    """Compare both travel directions with the fixed original normal exposures."""
    data = json.loads((ASSETS / "aquamarine.json").read_text(encoding="utf-8"))["red_normal"]
    records = []
    indices = (0, 12, 30, 54, 78, 104, 105, 150, 207)
    sheet = pygame.Surface((1920, len(indices) * 348))
    for row, index in enumerate(indices):
        second = 218 + data["source_frame_indices"][index] / data["fps"]
        raw = source_frame("youtube", second)
        expected = read_cores(raw, HD)[0]
        mask = display.patterns.motion["red_5"].at(index / data["fps"], 1)
        _, panel, actual = render(
            renderer, config, Visual9000(Info9000("empty"), mask, np.zeros((32, 64)))
        )
        records.append({"index": index, "source_time_s": second, **f1(actual[0], expected)})
        sheet.blit(
            card(f"RED-5 {second:.3f}s / normal-only", rectify(raw, HD, (640, 320)), panel),
            (0, row * 348),
        )
    pygame.image.save(sheet, str(OUT / "red_repaired_overlay.png"))
    return records


def circle_review(renderer, config):
    """Rasterise isolated measured rings, retaining their observed hollow centre."""
    data = json.loads((ASSETS / "review_art.json").read_text(encoding="utf-8"))["sequences"][
        "white_5"
    ]
    residual = DotSequence(data["residual"])
    cases = (
        (10, "large"),
        (15, "large"),
        (20, "large"),
        (25, "large"),
        (35, "large"),
        (5, "small"),
        (10, "small"),
        (15, "small"),
    )
    sheet = pygame.Surface((1920, len(cases) * 348))
    records = []
    for row, (index, kind) in enumerate(cases):
        circles = data["circles"][index]
        circle = (
            max(circles, key=lambda c: c[2])
            if kind == "large"
            else min(circles, key=lambda c: c[2])
        )
        x, y, radius, thickness = circle
        engine = AquamarineBubbles()
        engine.items = [Bubble(x, y, radius, 18 if kind == "large" else 12, 0, thickness)]
        second = data["start_s"] + index / data["fps"]
        raw = source_frame("youtube", second)
        expected = read_cores(raw, HD)[1]
        _, panel, actual = render(
            renderer, config, Visual9000(Info9000("empty"), np.zeros((32, 64)), engine.render())
        )
        x0, x1 = max(0, int(np.floor(x - radius - 1))), min(64, int(np.ceil(x + radius + 2)))
        y0, y1 = max(0, int(np.floor(y - radius - 1))), min(32, int(np.ceil(y + radius + 2)))
        box = np.s_[y0:y1, x0:x1]
        circle_only = f1(actual[1][box], expected[box])
        # The camera ROI also contains independent tiny bubbles. Include those
        # observed objects in the controlled pose, rather than excluding their
        # pixels or treating them as missing parts of the large hollow ring.
        # This residual was traced before this correction, independently of the
        # current expected readback and its false-negative list.
        seeds = (residual.frames[index] & 2) > 0
        seed_y, seed_x = np.nonzero(seeds[y0:y1, x0:x1])
        engine.items += [
            Bubble(float(sx + x0), float(sy + y0), 0.65, 10, 0) for sy, sx in zip(seed_y, seed_x)
        ]
        _, panel, actual = render(
            renderer,
            config,
            Visual9000(Info9000("empty"), np.zeros((32, 64)), engine.render()),
        )
        records.append(
            {
                "index": index,
                "kind": kind,
                "source_time_s": second,
                "measured_circle": circle,
                "fixture_scope": "Measured ring and separately traced nearby seeds; controlled pose, not random audio phase",
                "circle_only_full_ROI_diagnostic": circle_only,
                "nearby_seed_objects": len(seed_y),
                **f1(actual[1][box], expected[box]),
            }
        )
        rect = pygame.Rect(
            round(x0 * panel.get_width() / 64),
            round(y0 * panel.get_height() / 32),
            max(1, round((x1 - x0) * panel.get_width() / 64)),
            max(1, round((y1 - y0) * panel.get_height() / 32)),
        )
        rect.clamp_ip(panel.get_rect())
        reference = image(rectify(raw, HD, panel.get_size())).subsurface(rect)
        sheet.blit(
            card(
                f"{kind} circle {second:.3f}s / measured pose",
                pygame.surfarray.array3d(reference).transpose(1, 0, 2),
                panel.subsurface(rect),
            ),
            (0, row * 348),
        )
    pygame.image.save(sheet, str(OUT / "bubble_circle_overlays.png"))
    return records


def live_snapshots(display, renderer):
    """Drive a varying level for ten seconds and preserve several actual screens."""
    display.action("skip")
    display.state.custom = False
    display.state.analyzer = 4
    frames = []
    for index in range(600):
        second = index / 60
        strength = 0.18 + (0.70 if index % 90 < 18 else 0.20 if index % 60 < 30 else 0)
        frame = display.tick(second, [10] * 11, 3, np.ones(11) * strength)
        if index in (90, 180, 330, 480):
            name = f"live_bubbles_{second:g}s.png"
            pygame.image.save(renderer.canvas([10] * 11, visual=frame), str(OUT / name))
            frames.append(
                {
                    "second": second,
                    "level": strength,
                    "objects": len(display.patterns.bubbles.items),
                    "image": name,
                }
            )
    return frames


def main():
    """Export evidence separately for static geometry, live behaviour and regressions."""
    pygame.display.init()
    pygame.font.init()
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    display, font = Display9000(config), Text9000()
    previous = json.loads((OUT / "baseline.json").read_text(encoding="utf-8"))
    actual = baseline(font, display)
    unchanged = {key: value == previous[key] for key, value in actual.items()}
    assets_unchanged = {
        name: digest((ASSETS / name).read_bytes())
        == digest((BACKUP / "src/car_dsp_lab/assets/dpx9000" / name).read_bytes())
        for name in ("club_disco.json", "sound_fields.json", "review_art.json", "batch_art.json")
    }
    report = {
        "glyphs": glyphs(font),
        "red": red_review(display, renderer, config),
        "circles": circle_review(renderer, config),
        "unchanged_outputs": unchanged,
        "unchanged_assets": assets_unchanged,
        "live_snapshots": live_snapshots(display, renderer),
        "sound_response": "Approved approximation: current loudness/onset, size by level, random birth positions",
    }
    failed = [r for kind in ("red", "circles") for r in report[kind] if r["f1"] < 0.9]
    report["failed_geometry_cases"] = failed
    (OUT / "verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "red_cases": len(report["red"]),
                "circle_cases": len(report["circles"]),
                "failed": failed,
                "unchanged": all(unchanged.values()) and all(assets_unchanged.values()),
            }
        ),
        flush=True,
    )
    return 0 if not failed and all(unchanged.values()) and all(assets_unchanged.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
