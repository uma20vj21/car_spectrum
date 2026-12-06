"""Review actual Pygame layers against independent source-frame observations.

Keep colour thresholds and dot-centre geometry fixed during a run. The movie
sampling uncertainty is one 30Hz frame; comparison never stretches time to fit.
This checks observed artwork, not the unknown factory sound-response algorithm.
"""

import json
import os
import subprocess

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import MODE_NAMES, Info9000, State9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer

ROOT = PROJECT_ROOT / "reports/reference_9000"
OUT = ROOT / "effects_review"


def source_frame(name, second):
    """Read one public source sample without playing or saving its audio."""
    size = (1920, 1080) if name == "youtube" else (1276, 720)
    result = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-ss",
            str(max(0, second)),
            "-i",
            str(ROOT / "expanded_study" / f"{name}.mp4"),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        check=True,
        capture_output=True,
    )
    return np.frombuffer(result.stdout, np.uint8).reshape(size[1], size[0], 3)


def rectify(rgb, quad, size):
    """Fit one measured camera plane to the display rectangle."""
    matrix, values = [], []
    for (u, v), (x, y) in zip(((0, 0), (1, 0), (1, 1), (0, 1)), quad):
        matrix.extend(([u, v, 1, 0, 0, 0, -x * u, -x * v], [0, 0, 0, u, v, 1, -y * u, -y * v]))
        values.extend((x, y))
    a = np.linalg.solve(matrix, values)
    u, v = np.meshgrid((np.arange(size[0]) + 0.5) / size[0], (np.arange(size[1]) + 0.5) / size[1])
    d = a[6] * u + a[7] * v + 1
    x, y = (a[0] * u + a[1] * v + a[2]) / d, (a[3] * u + a[4] * v + a[5]) / d
    smooth = gaussian_filter(rgb.astype(float), (0.35, 0.35, 0))
    return np.stack(
        [map_coordinates(smooth[..., c], [y, x], order=1) for c in range(3)], -1
    ).astype(np.uint8)


def occupancy(rgb, source, *, rendered=False):
    """Classify phosphor cores at the fixed 64x32 cell centres."""
    h, w = rgb.shape[:2]
    y, x = np.meshgrid(
        (np.arange(32) + 0.5) * h / 32 - 0.5, (np.arange(64) + 0.5) * w / 64 - 0.5, indexing="ij"
    )
    radius = (0.7 if source == "instagram" else 1.2) * w / (245 if source == "instagram" else 546)
    samples = []
    for dy, dx in ((0, 0), (-radius, 0), (radius, 0), (0, -radius), (0, radius)):
        samples.append(
            np.stack(
                [
                    map_coordinates(rgb[..., c].astype(float), [y + dy, x + dx], order=1)
                    for c in range(3)
                ],
                -1,
            )
        )
    r, g, b = np.moveaxis(np.max(samples, 0), -1, 0)
    white = (g > 175) & (b > 165) & (g >= r * 0.97) & (b >= r * 0.96)
    red = (r > (215 if source == "instagram" else 195)) & (r - g > 20) & (r - b > 45)
    if rendered:
        # The renderer's measured unlit dots stay below 80. Its exposure is
        # independent of the camera; use the fixed emissive/on threshold here.
        red = (r > 115) & (r - g > 50) & (r - b > 50)
        white = (g > 140) & (b > 130) & (g >= r * 0.95)
    return red, white


def native_occupancy(rgb, quad, source):
    """Measure original camera cores once, before enlargement for the overlay.

    Re-sampling the enlarged inspection image a second time changes narrow
    phosphor-core colours. Retain the same thresholds and physical positions.
    """
    matrix, values = [], []
    for (u, v), (x, y) in zip(((0, 0), (1, 0), (1, 1), (0, 1)), quad):
        matrix.extend(([u, v, 1, 0, 0, 0, -x * u, -x * v], [0, 0, 0, u, v, 1, -y * u, -y * v]))
        values.extend((x, y))
    a = np.linalg.solve(matrix, values)
    u, v = np.meshgrid((np.arange(64) + 0.5) / 64, (np.arange(32) + 0.5) / 32)
    den = a[6] * u + a[7] * v + 1
    x, y = (a[0] * u + a[1] * v + a[2]) / den, (a[3] * u + a[4] * v + a[5]) / den
    smooth = gaussian_filter(rgb.astype(float), (0.35, 0.35, 0))
    radius = 0.7 if source == "instagram" else 1.2
    samples = []
    for dy, dx in ((0, 0), (-radius, 0), (radius, 0), (0, -radius), (0, radius)):
        samples.append(
            np.stack(
                [map_coordinates(smooth[..., c], [y + dy, x + dx], order=1) for c in range(3)], -1
            )
        )
    r, g, b = np.moveaxis(np.max(samples, 0), -1, 0)
    return (
        (r > (215 if source == "instagram" else 195)) & (r - g > 20) & (r - b > 45),
        (g > 175) & (b > 165) & (g >= r * 0.97) & (b >= r * 0.96),
    )


def f1(actual, expected):
    """Score lit dots only; black window margins never count as agreement."""
    tp = int(np.sum(actual & expected))
    fp = int(np.sum(actual & ~expected))
    fn = int(np.sum(~actual & expected))
    return {
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 1.0,
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def save(rgb, path):
    """Save analysis RGB in its native row-major orientation."""
    pygame.image.save(pygame.surfarray.make_surface(rgb.transpose(1, 0, 2)), str(path))


def main():
    """Compare first/middle/last observations and export their overlay evidence."""
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    display = Display9000(config)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    metadata = json.loads((photo.parent / "effects.json").read_text(encoding="utf-8"))
    state = State9000()
    state.custom = False
    results = []
    review = []
    font = pygame.font.SysFont("meiryo", 15)
    names = [(i, f"preset_{i}") for i in (0, 2, 3, 4, 5, 6, 7, 8, 9)]
    names += [(10, "drumming"), (11, "dynamics"), (12, "driving")]
    names += [(None, name) for name in ("opening", "source_tuner", "source_disc", "source_aux")]
    names += [(None, f"red_{i}") for i in range(1, 11) if i != 7]
    names += [(None, f"white_{i}") for i in range(1, 11) if i != 2]
    for mode, name in names:
        seq = display.patterns.sequences[name]
        data = metadata["sequences"][name]
        anchors = sorted({0, len(seq.frames) // 2, len(seq.frames) - 1})
        record = {
            "name": MODE_NAMES[mode] if mode is not None else name,
            "sequence": name,
            "samples": [],
        }
        for index in anchors:
            t = (index + 0.01) / seq.fps
            component = name.split("_")[0] if name.startswith(("red_", "white_")) else None
            if mode is not None:
                state.custom = False
                state.analyzer = mode
                display.patterns.red_phase = display.patterns.white_phase = t
                red, white = display.patterns.render(state, 0, [0] * 11, 0, np.ones(11))
            elif component:
                state.custom = True
                state.red = int(name.split("_")[1]) - 1 if component == "red" else 11
                state.white = int(name.split("_")[1]) - 1 if component == "white" else 11
                display.patterns.red_phase = display.patterns.white_phase = t
                red, white = display.patterns.render(state, 0, [0] * 11, 0, np.ones(11))
            else:
                cells = seq.at(t, loop=False)
                red, white = (cells & 1 > 0).astype(float), (cells & 2 > 0).astype(float)
            visual = Visual9000(Info9000("text", record["name"]), red, white)
            canvas = renderer.canvas([0] * 11, visual=visual)
            app = pygame.surfarray.array3d(canvas.subsurface(config.center_roi)).transpose(1, 0, 2)
            actual_red, actual_white = occupancy(app, data["source"], rendered=True)
            original = data.get("source_frame_indices", list(range(len(seq.frames))))[index]
            timestamp = data["start_s"] + original / seq.fps
            candidates = []
            # A single exposure can straddle one source frame. Restrict this
            # uncertainty in advance to +/- one frame, never a fitted phase.
            for offset in (-1 / 30, 0, 1 / 30):
                raw = source_frame(data["source"], timestamp + offset)
                rectified = rectify(raw, data["quad_xy"], config.center_roi[2:])
                expected_red, expected_white = native_occupancy(
                    raw, data["quad_xy"], data["source"]
                )
                if component == "red":
                    expected_white[:] = False
                elif component == "white":
                    expected_red[:] = False
                # Red and white are separate foreground classes. Swapping
                # the two colours cannot pass by retaining the same union.
                score = f1(
                    np.stack((actual_red, actual_white)), np.stack((expected_red, expected_white))
                )
                candidates.append((score["f1"], score, offset, rectified))
            _, score, offset, reference = max(candidates, key=lambda v: v[0])
            record["samples"].append(
                {"index": index, "source_time_s": timestamp, "exposure_offset_s": offset, **score}
            )
            if index == anchors[len(anchors) // 2]:
                stem = name
                overlay = ((app.astype(float) + reference.astype(float)) * 0.5).astype(np.uint8)
                save(overlay, OUT / f"{stem}_overlay.png")
                if not component:
                    save(reference, OUT / f"{stem}_reference.png")
                    save(app, OUT / f"{stem}_app.png")
                if stem in ("preset_0", "preset_2", "drumming", "opening", "source_disc"):
                    pygame.image.save(canvas, str(OUT / f"{stem}_canvas.png"))
                review.append((record["name"], app))
        record["minimum_f1"] = min(s["f1"] for s in record["samples"])
        record["passed_90"] = record["minimum_f1"] >= 0.9
        results.append(record)
        print(f"{record['name']}: {record['minimum_f1']:.4f}", flush=True)
    sheet = pygame.Surface((4 * 440, ((len(review) + 3) // 4) * 250))
    sheet.fill((3, 5, 8))
    for i, (name, rgb) in enumerate(review):
        x, y = i % 4 * 440, i // 4 * 250
        sheet.blit(font.render(name, True, (220, 235, 240)), (x + 7, y + 4))
        image = pygame.surfarray.make_surface(rgb.transpose(1, 0, 2))
        sheet.blit(pygame.transform.smoothscale(image, (424, 209)), (x + 7, y + 30))
    pygame.image.save(sheet, str(OUT / "modes.png"))
    report = {
        "scope": "Observed representative point states. Live sound-response mapping is approximate and tested separately.",
        "thresholds": "fixed RGB core rules from source measurement; foreground F1; +/-1 source frame exposure uncertainty",
        "results": results,
        "all_passed_90": all(r["passed_90"] for r in results),
    }
    (OUT / "overlay_results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    pygame.quit()


if __name__ == "__main__":
    main()
