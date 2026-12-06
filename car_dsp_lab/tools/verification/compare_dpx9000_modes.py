"""Compare Peak Hold and Dynamics without changing the application or assets.

Reference coordinates and core tests are fixed before scoring. Enlargements
are inspection aids; measurements come from the original decoded pixels.
Camera-derived spectrum heights check geometry, never the factory audio law.
"""

import hashlib
import json
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ["SDL_VIDEODRIVER"] = "dummy"
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from compare_dpx9000_drumming import sharp
from review_dpx9000_effects import f1, rectify, save, source_frame
from review_dpx9000_revision import QUAD as HD
from review_dpx9000_revision import reference_sites, rendered_sites
from review_peak_hold import white_fixture
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx9000 import Info9000, State9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_modes import Patterns9000
from car_dsp_lab.views.reference_view import ReferenceRenderer

ROOT = PROJECT_ROOT / "reports/reference_9000"
DYNAMICS = ROOT / "dynamics_image"
PEAK = ROOT / "peak_hold_image"
# Original camera plane used by the legacy coupled-mode capture. This keeps
# comparison registration separate from any new per-object silhouette fitting.
IG = [(604, 288), (847, 287), (849, 409.5), (603, 410.5)]
YY, XX = np.indices((32, 64))
WHITE = (YY + XX) % 2 == 0


def fingerprints():
    """Guard executable sources and shipped assets against incidental writes."""
    folder = PROJECT_ROOT / "src/car_dsp_lab"
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }


def read_ig_cores(rgb):
    """Read warm white emitters on their lattice, excluding their optical halo.

    The camera renders many white dots yellow. Requiring G and B to nearly
    equal R, as the legacy builder did, discards those dots. This reader uses
    fixed brightness thresholds and disjoint physical colour sites instead.
    It does not repair unreadable cells or certify a factory-master bitmap.
    """
    y, x = coordinates(IG, 64, 32)
    smooth = gaussian_filter(rgb.astype(float), (0.35, 0.35, 0))
    values = np.max(
        [
            np.stack(
                [map_coordinates(smooth[..., c], [y + dy, x + dx], order=1) for c in range(3)],
                -1,
            )
            for dy, dx in ((0, 0), (-0.65, 0), (0.65, 0), (0, -0.65), (0, 0.65))
        ],
        0,
    )
    r, g, b = np.moveaxis(values, -1, 0)
    white = (g > 180) & (b > 155) & WHITE
    red = (r > 200) & (r - g > 16) & (r - b > 45) & ~WHITE
    return red, white, values


def to_rgb(surface):
    """Convert a Pygame surface to a height-first RGB array."""
    return pygame.surfarray.array3d(surface).transpose(1, 0, 2)


def draw(renderer, config, red, white, title):
    """Read the real Pygame output, rather than treating masks as its pixels."""
    canvas = renderer.canvas([0] * 11, visual=Visual9000(Info9000("text", title), red, white))
    panel = canvas.subsurface(config.center_roi)
    sites = rendered_sites(canvas, config.center_roi)
    enlarged = pygame.transform.smoothscale(panel, (1280, 640))
    return canvas, enlarged, sites


def triptych(path, panels):
    """Make a labelled reference/current/overlay sheet at a common camera plane."""
    sheet = pygame.Surface((1920, 355))
    sheet.fill((0, 0, 0))
    for index, (title, surface) in enumerate(panels):
        card = pygame.Surface((640, 355))
        card.fill((0, 0, 0))
        size = 18
        font = pygame.font.SysFont("meiryo", size)
        while font.size(title)[0] > 632 and size > 12:
            size -= 1
            font = pygame.font.SysFont("meiryo", size)
        card.blit(font.render(title, True, (235, 245, 245)), (4, 2))
        card.blit(pygame.transform.smoothscale(surface, (640, 320)), (0, 30))
        sheet.blit(card, (index * 640, 0))
    pygame.image.save(sheet, str(path))


def overlay(reference, app):
    """Blend two already-registered views without a per-picture shape warp."""
    rgb = ((to_rgb(reference).astype(float) + to_rgb(app)) / 2).astype(np.uint8)
    return pygame.surfarray.make_surface(rgb.transpose(1, 0, 2))


def compare_dynamics(patterns, renderer, config):
    """Compare three known source times and audit all legacy colour sites."""
    sequence = patterns.sequences["dynamics"]
    state = State9000(analyzer=11, custom=False)
    patterns.active = True
    results = []
    for second in (128.3, 128.7, 129.1):
        source = source_frame("instagram", second)
        expected_red, expected_white, values = read_ig_cores(source)
        elapsed = second - 128.3
        patterns.red_phase = patterns.white_phase = elapsed
        red, white = patterns.render(state, elapsed, [0] * 11, 0, np.ones(11))
        # The named-mode path must reach the expected owning asset.
        for bit, mask in ((1, red), (2, white)):
            if not np.array_equal(mask, patterns.motion["dynamics"].at(elapsed, bit)):
                raise AssertionError("Dynamics mode routing changed")
        canvas, app, drawn = draw(renderer, config, red, white, "Dynamics")
        reference = sharp(expected_red, expected_white)
        mixed = overlay(reference, app)
        prefix = f"{second:.1f}"
        save(source, DYNAMICS / f"reference_{prefix}_original.png")
        save(rectify(source, IG, (1280, 640)), DYNAMICS / f"reference_{prefix}_aid.png")
        pygame.image.save(reference, str(DYNAMICS / f"reference_{prefix}_cores.png"))
        pygame.image.save(app, str(DYNAMICS / f"current_{prefix}_panel.png"))
        pygame.image.save(mixed, str(DYNAMICS / f"overlay_{prefix}.png"))
        triptych(
            DYNAMICS / f"comparison_{prefix}.png",
            (
                (f"実機のコア抽出候補 {second:.1f}秒", reference),
                ("現行Pygame・素材の同時刻", app),
                ("50% OverRay・にじみを形に含めない", mixed),
            ),
        )
        if second == 128.3:
            pygame.image.save(canvas, str(DYNAMICS / "current_app.png"))
            pygame.image.save(mixed, str(DYNAMICS / "overlay.png"))
            pygame.image.save(reference, str(DYNAMICS / "reference_deglowed_1280x640.png"))
            triptych(
                DYNAMICS / "comparison.png",
                (
                    ("実機のコア抽出候補・暖色の白を含む", reference),
                    ("現行Pygame・Dynamics", app),
                    ("50% OverRay", mixed),
                ),
            )
        # Count how many readable warm-white sites the old near-neutral test
        # rejects. This is a colour-reader diagnosis, not motion-phase scoring.
        r, g, b = np.moveaxis(values, -1, 0)
        legacy_white_test = (g > 175) & (b > 165) & (g >= r * 0.97) & (b >= r * 0.96)
        rejected = expected_white & ~legacy_white_test
        results.append(
            {
                "source_time_s": second,
                "app_elapsed_s": elapsed,
                "reference_red": int(expected_red.sum()),
                "reference_white": int(expected_white.sum()),
                "rendered_red": int(drawn[0].sum()),
                "rendered_white": int(drawn[1].sum()),
                "red": f1(drawn[0], expected_red),
                "white": f1(drawn[1], expected_white),
                "warm_white_rejected_by_legacy_test": int(rejected.sum()),
                "rejected_rgb_median": np.median(values[rejected], axis=0).tolist(),
            }
        )
    frames = sequence.frames
    wrong_red = ((frames & 1 > 0) & WHITE).sum(axis=(1, 2))
    wrong_white = ((frames & 2 > 0) & ~WHITE).sum(axis=(1, 2))
    density = []
    for fraction in (0, 0.25, 0.5, 0.75):
        age = fraction / sequence.fps
        red, white = (patterns.motion["dynamics"].at(age, bit) for bit in (1, 2))
        _, _, drawn = draw(renderer, config, red, white, "Dynamics")
        density.append(
            {
                "time_s": age,
                "white_dots": int(drawn[1].sum()),
                "white_on_red_sites": int((drawn[1] & ~WHITE).sum()),
                "red_dots": int(drawn[0].sum()),
                "red_on_white_sites": int((drawn[0] & WHITE).sum()),
            }
        )
    return {
        "mode": "Dynamics",
        "mode_routing": "analyzer=11,custom=False -> dynamics; routing verified",
        "camera_quad_xy": IG,
        "source_fps": sequence.fps,
        "source_frames": len(frames),
        "known_source_times": results,
        "wrong_colour_source_sites": {
            "red_on_white_min_max": [int(wrong_red.min()), int(wrong_red.max())],
            "white_on_red_min_max": [int(wrong_white.min()), int(wrong_white.max())],
        },
        "actual_pygame_density_examples": density,
        "limitations": [
            "Instagram movie is about 30fps; one-frame source timing uncertainty",
            "Camera is overexposed; extracted cores are comparison candidates, not factory masters",
            "Global legacy camera plane is fixed; no fitting to the current app silhouette",
            "Exact boundary/intermediate tests do not measure real-time flicker frequency",
        ],
    }


def compare_peak_geometry(renderer, config):
    """Separate WHT-2 shape from the unknown recorded song's spectrum."""
    source = source_frame("youtube", 251.0)
    expected = reference_sites(source)[1]
    mask = white_fixture(expected)
    canvas, app, drawn = draw(renderer, config, np.zeros((32, 64)), mask, "Peak Hold / WHT-2")
    reference = sharp(np.zeros((32, 64), bool), expected)
    mixed = overlay(reference, app)
    pygame.image.save(canvas, str(PEAK / "current_wht2_geometry.png"))
    pygame.image.save(reference, str(PEAK / "reference_wht2_cores.png"))
    pygame.image.save(mixed, str(PEAK / "overlay_wht2_geometry.png"))
    triptych(
        PEAK / "comparison_wht2_geometry.png",
        (
            ("実機WHT-2・白い発光コア", reference),
            ("現行・同じ高さで形状のみ検査", app),
            ("50% OverRay（音への反応は未検証）", mixed),
        ),
    )
    save(rectify(source, HD, (1280, 640)), PEAK / "reference_wht2_photo_aid.png")
    return {
        "source": "youtube 251.0s, RED-scn/WHT-2; white component only",
        "method": "Camera-annotated 16-band body and held-peak heights",
        "white": f1(drawn[1], expected),
        "reference_white_dots": int(expected.sum()),
        "drawn_white_dots": int(drawn[1].sum()),
        "shape_only": True,
        "audio_response_verified": False,
    }


def compare_peak_loop(patterns, renderer, config):
    """Compare the old source switch with the current held red period."""
    sequence = patterns.sequences["red_2"]
    font = pygame.font.SysFont("meiryo", 17)
    sheet = pygame.Surface((4 * 480, 2 * 268))
    sheet.fill((0, 0, 0))
    records = []
    for i, age in enumerate((0, 0.0666666667, 0.1, 0.2)):
        source = source_frame("youtube", 207 + age)
        camera_red = reference_sites(source)[0]
        app_red = patterns.motion["red_2"].at(age, 1)
        _, app, drawn = draw(renderer, config, app_red, np.zeros((32, 64)), "Peak Hold / RED-2")
        reference = sharp(camera_red, np.zeros((32, 64), bool))
        for j, (title, panel) in enumerate(
            ((f"実機 RED-2切替 {207 + age:.3f}s", reference), (f"現行通常ループ +{age:.3f}s", app))
        ):
            sheet.blit(font.render(title, True, (235, 245, 245)), (i * 480 + 3, j * 268 + 2))
            sheet.blit(pygame.transform.smoothscale(panel, (480, 240)), (i * 480, j * 268 + 27))
        records.append(
            {
                "source_time_s": 207 + age,
                "app_loop_time_s": age,
                "asset_frame": int(age * sequence.fps + 1e-7),
                "drawn_red_dots": int(drawn[0].sum()),
            }
        )
    pygame.image.save(sheet, str(PEAK / "red2_loop_transition_comparison.png"))
    # The main band has its own period. The lower crossing has a separate clock.
    recurring = all(
        np.array_equal(
            sequence.at(age),
            sequence.at(age + sequence.duration),
        )
        for age in (0.0, 0.05, 0.1)
    )
    if not recurring:
        raise AssertionError("RED-2 loop timing changed during review")
    return {
        "normal_mode_mapping": "Peak Hold -> RED-2 and WHT-2",
        "red2_duration_s": sequence.duration,
        "main_band_repeats_next_normal_cycle": recurring,
        "examples": records,
    }


def main():
    """Write comparison evidence only; never install the extracted dot tables."""
    before = fingerprints()
    DYNAMICS.mkdir(parents=True, exist_ok=True)
    PEAK.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    config, photo = load_reference()
    patterns = Patterns9000(config)
    renderer = ReferenceRenderer(config, photo)
    dynamics = compare_dynamics(patterns, renderer, config)
    peak = {
        "mode": "Peak Hold",
        "controlled_geometry": compare_peak_geometry(renderer, config),
        "normal_loop": compare_peak_loop(patterns, renderer, config),
    }
    unchanged = before == fingerprints()
    if not unchanged:
        raise AssertionError("Comparison changed an executable source or asset")
    common = {
        "scope": "Comparison only; fixes deferred at user request",
        "runtime_sources_and_assets_unchanged": unchanged,
        "white_core_test_ig": "G>180,B>155,even colour lattice",
        "red_core_test_ig": "R>200,R-G>16,R-B>45,odd colour lattice",
        "gaussian_sigma_native_px": 0.35,
        "source_urls": {
            "instagram": "https://www.instagram.com/reel/DWCE1yeE2ra/",
            "youtube": "https://www.youtube.com/watch?v=iz669ZA5A7g",
            "manual": "https://manuals.jvckenwood.com/download/files/B64-1465-00.pdf",
        },
    }
    for directory, data in ((DYNAMICS, dynamics), (PEAK, peak)):
        (directory / "comparison.json").write_text(
            json.dumps({**common, **data}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(json.dumps({"dynamics": dynamics, "peak_hold": peak, "unchanged": unchanged}))
    pygame.quit()


if __name__ == "__main__":
    main()
