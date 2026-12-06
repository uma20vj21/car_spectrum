"""Study remaining named effects and actual colour assets without installing art.

Unknown musical phases are compared as closest-pose diagnostics only. Direct
source-time checks and procedural camera-height fixtures are reported separately.
All emitter measurements precede enlargement. No live windows or audio are used.
"""

import argparse
import hashlib
import json
import math
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ["SDL_VIDEODRIVER"] = "dummy"
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from compare_dpx9000_drumming import sharp
from compare_dpx9000_modes import fingerprints, to_rgb
from rebuild_dpx9000_followup import IG
from review_dpx9000_effects import f1, rectify, save, source_frame
from review_dpx9000_revision import QUAD as HD
from review_dpx9000_revision import rendered_sites
from review_peak_hold import white_fixture
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.dpx9000 import MODE_NAMES, Info9000, State9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer

ROOT = PROJECT_ROOT / "reports/reference_9000"
OUT = ROOT / "remaining_effects"
YY, XX = np.indices((32, 64))
WHITE = (XX + YY) % 2 == 0
# Stable named sections, after the entry wipe and before the next mode.
NAMED = {
    0: (91.3, 91.8, 92.5),
    2: (97.4, 98.5, 99.2),
    3: (101.1, 101.6, 102.4),
    4: (104.8, 105.5, 106.5),
    5: (108.6, 109.3, 109.9),
    6: (111.5, 112.1, 112.8),
    7: (114.9, 115.4, 115.9),
    8: (117.4, 118.0, 118.6),
    9: (120.8, 121.5, 122.4),
    12: (131.3, 132.0, 133.0),
}
HD_TIMES = {
    "red_1": 205.2,
    "red_2": 208.2,
    "red_3": 212.0,
    "red_4": 215.8,
    "red_5": 220.4,
    "red_6": 224.2,
    "red_8": 233.4,
    "red_9": 238.4,
    "red_10": 243.2,
    "white_1": 209.0,
    "white_3": 254.4,
    "white_4": 260.4,
    "white_5": 264.0,
    "white_6": 268.0,
    "white_7": 272.4,
    "white_8": 278.0,
    "white_9": 282.0,
}


def core_points(rgb, quad):
    """Read a fixed native aperture, retaining warm white but excluding bloom."""
    y, x = coordinates(quad, 64, 32)
    smooth = gaussian_filter(rgb.astype(float), (0.35, 0.35, 0))
    values = np.max(
        [
            np.stack(
                [map_coordinates(smooth[..., c], [y + dy, x + dx], order=1) for c in range(3)],
                -1,
            )
            for dy, dx in ((0, 0), (-0.55, 0), (0.55, 0), (0, -0.55), (0, 0.55))
        ],
        0,
    )
    r, g, b = np.moveaxis(values, -1, 0)
    return (r > 200) & (r - g > 16) & (r - b > 45) & ~WHITE, (g > 180) & (b > 165) & WHITE


def card(title, source, app):
    """Show the corrected photograph, actual Pygame output and equal overlay."""
    reference = pygame.surfarray.make_surface(source.transpose(1, 0, 2))
    app = pygame.transform.smoothscale(app, (640, 320))
    reference = pygame.transform.smoothscale(reference, (640, 320))
    mixed = pygame.surfarray.make_surface(
        ((to_rgb(reference).astype(float) + to_rgb(app)) / 2).astype(np.uint8).transpose(1, 0, 2)
    )
    result = pygame.Surface((1920, 348))
    result.fill((0, 0, 0))
    font = pygame.font.SysFont("arial", 16)
    for index, (label, image) in enumerate(
        (("reference / corrected", reference), ("current Pygame", app), ("50% overlay", mixed))
    ):
        result.blit(font.render(f"{title} | {label}", True, (235, 245, 245)), (index * 640 + 3, 2))
        result.blit(image, (index * 640, 27))
    return result


def render(renderer, config, visual):
    """Return actual core classifications and an independent copy of the panel."""
    canvas = renderer.canvas([0] * 11, visual=visual)
    return (
        canvas,
        canvas.subsurface(config.center_roi).copy(),
        rendered_sites(canvas, config.center_roi),
    )


def vector_f1(frames, expected):
    """Score all candidate poses against one reference without black padding."""
    tp = (frames & expected).sum(axis=(1, 2))
    fp = (frames & ~expected).sum(axis=(1, 2))
    fn = (~frames & expected).sum(axis=(1, 2))
    denominator = 2 * tp + fp + fn
    return np.divide(2 * tp, denominator, out=np.ones(len(frames)), where=denominator != 0)


def candidate_frames(patterns, name, bit):
    """Sample the real motion implementation at its observed pose boundaries."""
    seq = patterns.sequences[name]
    return np.asarray(
        [patterns.motion[name].at(i / seq.fps, bit) > 0.5 for i in range(len(seq.frames))]
    )


def camera_bar_heights(expected, config):
    """Annotate eleven bars for a geometry fixture, not recovered audio input."""
    heights = []
    baseline = config.bar_grid_y1 - 1
    for band in range(11):
        left = config.band_column(band)
        rows = np.nonzero(expected[:baseline, left : left + 4])[0]
        heights.append(int(baseline - rows.min()) if len(rows) else 0)
    return heights


def named_modes(display, renderer, config):
    """Compare ten named identities; closest poses are explicitly diagnostic."""
    records, overview = [], []
    p = display.patterns
    p.active = True
    cache = {}
    for mode, times in NAMED.items():
        name = MODE_NAMES[mode]
        state = State9000(analyzer=mode, custom=False)
        sheet = pygame.Surface((1920, 3 * 348))
        cases = []
        for row, second in enumerate(times):
            rgb = source_frame("instagram", second)
            expected = core_points(rgb, IG)
            heights, frame_step = [0] * 11, 0
            if mode == 12:
                age = second - 131.0
                phase_method = "same source epoch, no pose search"
            else:
                red_name, white_name = f"red_{mode + 1}", f"white_{mode + 1}"
                if mode == 6:
                    # The red frame is procedural, driven by bass amplitude.
                    reds = np.array([p.frame.at(i) & ~WHITE for i in range(9)])
                else:
                    if red_name not in cache:
                        cache[red_name] = candidate_frames(p, red_name, 1)
                    reds = cache[red_name]
                if mode == 9:
                    heights = camera_bar_heights(expected[1], config)
                    whites = (p.bars(heights, peaks=False) > 0.5)[None]
                else:
                    if white_name not in cache:
                        cache[white_name] = candidate_frames(p, white_name, 2)
                    whites = cache[white_name]
                red_scores, white_scores = (
                    vector_f1(reds, expected[0]),
                    vector_f1(whites, expected[1]),
                )
                # Both runtime colour clocks advance together. Search only
                # reachable pairs, not arbitrary independently chosen phases.
                if mode in (6, 9):
                    ri, wi = int(red_scores.argmax()), int(white_scores.argmax())
                    frame_step = ri if mode == 6 else 0
                    age = (wi if mode == 6 else ri) / 30
                else:
                    clock = np.arange(math.lcm(len(reds), len(whites)))
                    combined = red_scores[clock % len(reds)] + white_scores[clock % len(whites)]
                    age = int(combined.argmax()) / 30
                phase_method = (
                    "closest reachable pose, optimistic static diagnostic; not motion acceptance"
                )
            p.red_phase = p.white_phase = age
            red, white = p.render(state, age, heights, frame_step, np.ones(11))
            visual = Visual9000(Info9000("text", name), red, white)
            _, panel, drawn = render(renderer, config, visual)
            photo = rectify(rgb, IG, (640, 320))
            item = card(f"{name} {second:.3f}s", photo, panel)
            sheet.blit(item, (0, row * 348))
            scores = {colour: f1(a, b) for colour, a, b in zip(("red", "white"), drawn, expected)}
            cases.append(
                {
                    "source_s": second,
                    "app_phase_s": age,
                    "method": phase_method,
                    "frame_step": frame_step,
                    "camera_annotated_bars": mode == 9,
                    "scores": scores,
                    "app_counts": [int(a.sum()) for a in drawn],
                    "reference_counts": [int(a.sum()) for a in expected],
                }
            )
            if row == 1:
                slug = name.lower().replace("'", "").replace(" ", "_")
                pygame.image.save(item, str(OUT / f"{slug}_comparison.png"))
                # Flat, bloom-free dots are an extraction candidate, not a new master.
                pygame.image.save(sharp(*expected), str(OUT / f"{slug}_core_candidate.png"))
                save(rectify(rgb, IG, (1280, 640)), OUT / f"{slug}_reference_aid.png")
                overview.append(item)
        slug = name.lower().replace("'", "").replace(" ", "_")
        pygame.image.save(sheet, str(OUT / f"{slug}_timeline.png"))
        records.append({"mode": name, "index": mode, "samples": cases})
        print(json.dumps({"named": name, "sample_count": len(cases)}), flush=True)
    sheet = pygame.Surface((1920, 5 * 174))
    for index, item in enumerate(overview):
        sheet.blit(
            pygame.transform.smoothscale(item, (960, 174)), ((index % 2) * 960, (index // 2) * 174)
        )
    pygame.image.save(sheet, str(OUT / "named_overview.png"))
    return records


def motion_audit(patterns):
    """Find colour-lattice errors, seam jumps and suspect intermediate point loss."""
    rows = []
    for name, motion in patterns.motion.items():
        if name in ("red_7", "white_2", "white_10"):
            # These stored tables are not the normal rendering path.
            continue
        if not name.startswith(("red_", "white_")) and name not in (
            "driving",
            "opening",
            "source_tuner",
            "source_aux",
        ):
            continue
        sequence = patterns.sequences[name]
        bit = 2 if name.startswith("white") else 1
        bits = (1, 2) if not name.startswith(("red_", "white_")) else (bit,)
        for bit in bits:
            held = name in ("opening", "source_tuner", "source_aux")
            frames = sequence.frames & bit > 0 if held else candidate_frames(patterns, name, bit)
            lattice = WHITE if bit == 2 else ~WHITE
            counts = frames.sum(axis=(1, 2))
            loss = {"dots": 0}
            gain = {"dots": 0}
            wrong = int((frames & ~lattice).sum(axis=(1, 2)).max())
            for i in () if held else range(len(frames)):
                following = (i + 1) % len(frames)
                lo, hi = min(counts[i], counts[following]), max(counts[i], counts[following])
                for fraction in (0.25, 0.5, 0.75):
                    mask = motion.at((i + fraction) / sequence.fps, bit) > 0.5
                    count = int(mask.sum())
                    if lo - count > loss["dots"]:
                        loss = {
                            "dots": int(lo - count),
                            "frame": i,
                            "fraction": fraction,
                            "adjacent_counts": [int(counts[i]), int(counts[following])],
                            "mid_count": count,
                        }
                    if count - hi > gain["dots"]:
                        gain = {
                            "dots": int(count - hi),
                            "frame": i,
                            "fraction": fraction,
                            "adjacent_counts": [int(counts[i]), int(counts[following])],
                            "mid_count": count,
                        }
            union = int((frames[0] | frames[-1]).sum())
            rows.append(
                {
                    "name": name,
                    "bit": bit,
                    "frames": len(frames),
                    "fps": sequence.fps,
                    "duration_s": sequence.duration,
                    "runtime_sampling": "held sequence.at, no BoundaryMotion interpolation"
                    if held
                    else "motion.at",
                    "wrong_colour_sites_max": wrong,
                    "mid_loss_below_both": loss,
                    "mid_gain_above_both": gain,
                    "loop_seam_xor_fraction": float((frames[0] ^ frames[-1]).sum() / max(1, union)),
                    "interpretation": "Point-loss/seam candidates require visual review; intentional cuts/flashes remain possible",
                }
            )
    return rows


def audit_contacts(display, renderer, config, metadata):
    """Expose loop ends and suspect interpolation in real Pygame output."""
    font = pygame.font.SysFont("arial", 16)
    names = tuple(HD_TIMES)
    endpoints = pygame.Surface((6 * 256, len(names) * 148))
    endpoints.fill((0, 0, 0))
    for row, name in enumerate(names):
        seq = display.patterns.sequences[name]
        bit = 1 if name.startswith("red") else 2
        for col, index in enumerate(
            (0, 1, 2, len(seq.frames) // 2, len(seq.frames) - 2, len(seq.frames) - 1)
        ):
            mask = display.patterns.motion[name].at(index / seq.fps, bit)
            empty = np.zeros((32, 64))
            visual = Visual9000(
                Info9000("empty"), mask if bit == 1 else empty, mask if bit == 2 else empty
            )
            _, panel, _ = render(renderer, config, visual)
            endpoints.blit(
                font.render(f"{name} frame {index}", True, (235, 245, 245)),
                (col * 256 + 3, row * 148),
            )
            endpoints.blit(
                pygame.transform.smoothscale(panel, (256, 128)), (col * 256, row * 148 + 20)
            )
    pygame.image.save(endpoints, str(OUT / "loop_endpoints.png"))
    examples = (("white_3", 51), ("white_5", 34), ("white_7", 102), ("white_8", 17), ("red_4", 15))
    sheet = pygame.Surface((1920, len(examples) * 348))
    details = []
    for row, (name, index) in enumerate(examples):
        seq = display.patterns.sequences[name]
        bit = 1 if name.startswith("red") else 2
        counts = []
        for col, fraction in enumerate((0, 0.5, 1)):
            age = (index + fraction) / seq.fps
            mask = display.patterns.motion[name].at(age, bit)
            empty = np.zeros((32, 64))
            visual = Visual9000(
                Info9000("empty"), mask if bit == 1 else empty, mask if bit == 2 else empty
            )
            _, panel, drawn = render(renderer, config, visual)
            count = int(drawn[bit - 1].sum())
            counts.append(count)
            sheet.blit(
                font.render(
                    f"{name} f={index + fraction:g}, actual dots={count}", True, (235, 245, 245)
                ),
                (col * 640 + 3, row * 348),
            )
            sheet.blit(pygame.transform.smoothscale(panel, (640, 320)), (col * 640, row * 348 + 27))
        data = metadata[name]
        source_s = data["start_s"] + index / seq.fps
        details.append(
            {
                "name": name,
                "frame": index,
                "source_s": source_s,
                "actual_pygame_counts_before_mid_after": counts,
            }
        )
    pygame.image.save(sheet, str(OUT / "midpoint_examples.png"))
    return details


def direct_colours(display, renderer, config, metadata):
    """Independently read representative native HD pixels for 17 stored components."""
    rows, overview = [], []
    for name, second in HD_TIMES.items():
        bit = 1 if name.startswith("red") else 2
        item = metadata[name]
        age = second - item["start_s"]
        mask = display.patterns.motion[name].at(age, bit)
        empty = np.zeros((32, 64))
        visual = Visual9000(
            Info9000("text", name), mask if bit == 1 else empty, mask if bit == 2 else empty
        )
        _, panel, drawn = render(renderer, config, visual)
        rgb = source_frame("youtube", second)
        expected = core_points(rgb, HD)[bit - 1]
        score = f1(drawn[bit - 1], expected)
        rows.append({"name": name, "source_s": second, "app_age_s": age, **score})
        colour_photo = sharp(expected if bit == 1 else empty, expected if bit == 2 else empty)
        result = card(f"{name} {second:.3f}s", to_rgb(colour_photo), panel)
        pygame.image.save(result, str(OUT / f"{name}_direct.png"))
        overview.append(result)
    sheet = pygame.Surface((1920, math.ceil(len(overview) / 2) * 174))
    sheet.fill((0, 0, 0))
    for i, result in enumerate(overview):
        sheet.blit(pygame.transform.smoothscale(result, (960, 174)), (i % 2 * 960, i // 2 * 174))
    pygame.image.save(sheet, str(OUT / "colour_overview.png"))
    return rows


def other_effects(display, renderer, config, metadata):
    """Compare opening, dedicated wipe and the two remaining source transitions."""
    records = []
    for name, fractions in (
        ("opening", (0.15, 0.4, 0.8)),
        ("colour_wipe", (0.1, 0.5, 0.8)),
        ("source_tuner", (0.1, 0.5, 0.8)),
        ("source_aux", (0.1, 0.5, 0.8)),
    ):
        sequence, data = display.patterns.sequences[name], metadata[name]
        sheet = pygame.Surface((1920, 3 * 348))
        rows = []
        for i, fraction in enumerate(fractions):
            index = round((len(sequence.frames) - 1) * fraction)
            age = index / sequence.fps
            source_s = data["start_s"] + age
            rgb = source_frame(data["source"], source_s)
            cells = sequence.at(age, loop=False)
            visual = Visual9000(
                Info9000("text", name), (cells & 1 > 0).astype(float), (cells & 2 > 0).astype(float)
            )
            _, panel, drawn = render(renderer, config, visual)
            quad = data["quad_xy"]
            expected = core_points(rgb, quad)
            rows.append(
                {
                    "source_s": source_s,
                    "frame": index,
                    "red": f1(drawn[0], expected[0]),
                    "white": f1(drawn[1], expected[1]),
                }
            )
            sheet.blit(
                card(f"{name} {source_s:.3f}s", rectify(rgb, quad, (640, 320)), panel), (0, i * 348)
            )
        pygame.image.save(sheet, str(OUT / f"{name}_timeline.png"))
        records.append({"name": name, "samples": rows})
    return records


def procedural_controls(display, renderer, config):
    """Check the three live-generated components without pretending to recover PCM."""
    from fit_reference_frame import target

    rows = []
    p = display.patterns
    empty = np.zeros((32, 64))
    for second, step in ((25, 8), (26, 0)):
        camera, truth, valid = target(second)
        red = p.frame.at(step) & ~WHITE
        _, panel, drawn = render(
            renderer, config, Visual9000(Info9000("text", "RED-7"), red, empty)
        )
        score = f1(drawn[0] & valid, truth & ~WHITE & valid)
        rows.append(
            {
                "name": "red_7",
                "source": "cartune",
                "source_s": second,
                "fixture": "Known frame-thickness step; white-occluded sites excluded",
                **score,
            }
        )
        pygame.image.save(
            card(f"RED-7 {second}s, controlled step={step}", camera.astype(np.uint8), panel),
            str(OUT / f"red_7_control_{second}.png"),
        )
    for name, second in (("white_2", 251.0), ("white_10", 287.0)):
        rgb = source_frame("youtube", second)
        expected = core_points(rgb, HD)[1]
        if name == "white_2":
            mask = white_fixture(expected)
        else:
            expected[31] = False
            mask = p.bars(camera_bar_heights(expected, config), peaks=False)
        _, panel, drawn = render(renderer, config, Visual9000(Info9000("text", name), empty, mask))
        rows.append(
            {
                "name": name,
                "source": "youtube",
                "source_s": second,
                "fixture": "Camera-annotated heights; geometry only, audio response not verified",
                **f1(drawn[1], expected),
            }
        )
        pygame.image.save(
            card(f"{name} geometry fixture, {second:g}s", to_rgb(sharp(empty, expected)), panel),
            str(OUT / f"{name}_control.png"),
        )
    return rows


def main():
    """Write comparison-only reports while guarding all runtime sources and assets."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=("modes", "controls"), default="modes")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    before = fingerprints()
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    config, photo = load_reference()
    display = Display9000(config)
    display.action("skip")
    renderer = ReferenceRenderer(config, photo)
    metadata = {}
    for filename in ("effects.json", "review_art.json"):
        metadata.update(
            json.loads((photo.parent / filename).read_text(encoding="utf-8"))["sequences"]
        )
    if args.part == "controls":
        path = OUT / "comparison.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        report["procedural_controls"] = procedural_controls(display, renderer, config)
        report["procedural_controls_runtime_unchanged"] = before == fingerprints()
        if not report["procedural_controls_runtime_unchanged"]:
            raise AssertionError("Procedural check changed runtime")
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report["procedural_controls"]))
        pygame.quit()
        return
    report = {
        "scope": "Comparison only; all application repairs deferred",
        "date": "2026-11-12",
        "camera_quad_ig": IG,
        "camera_quad_hd": HD,
        "native_core_thresholds": "R>200,R-G>16,R-B>45,odd; G>180,B>165,even",
        "named": named_modes(display, renderer, config),
        "direct_colours": direct_colours(display, renderer, config, metadata),
        "other_effects": other_effects(display, renderer, config, metadata),
        "motion_audit": motion_audit(display.patterns),
        "actual_pygame_midpoint_examples": audit_contacts(display, renderer, config, metadata),
    }
    report["runtime_unchanged"] = before == fingerprints()
    if not report["runtime_unchanged"]:
        raise AssertionError("Study changed an executable source or asset")
    report["source_sha256"] = {
        name: hashlib.sha256((ROOT / "expanded_study" / f"{name}.mp4").read_bytes()).hexdigest()
        for name in ("youtube", "instagram")
    }
    (OUT / "comparison.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "named": len(report["named"]),
                "direct_components": len(report["direct_colours"]),
                "other_effects": len(report["other_effects"]),
                "runtime_unchanged": report["runtime_unchanged"],
            }
        )
    )
    pygame.quit()


if __name__ == "__main__":
    main()
