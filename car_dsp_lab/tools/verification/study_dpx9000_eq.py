"""Research EQ-selection movement from native movie pixels; do not install fixes."""

import argparse
import json
import os
import subprocess

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ["SDL_VIDEODRIVER"] = "dummy"
import numpy as np
import pygame
from compare_dpx9000_modes import fingerprints, to_rgb
from review_dpx9000_effects import rectify, source_frame
from study_dpx9000_remaining import HD, card, core_points, render

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.dpx9000 import EQ_EXAMPLES
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / "reports/reference_9000/eq_selection_study"
HEADER = [(542.5, 272.4), (1361.5, 272.4), (1361.5, 359.2), (542.5, 359.2)]
ORIGIN = (530, 267)
INTERVALS = ((150.8, 166.8), (167.8, 170.7), (188.5, 191.8))
CONTACT_TIMES = (
    149.8,
    150.9,
    151.6,
    152.4,
    153.3,
    154,
    155,
    156,
    157,
    158,
    159,
    160,
    161,
    162,
    163,
    164,
    165,
    166,
    168,
    170,
    172,
    174,
    176,
    178,
    180,
    185,
    190,
)


def contact():
    """Make exact-seek header-plus-panel samples before choosing detailed intervals."""
    pygame.font.init()
    font = pygame.font.SysFont("arial", 17)
    sheet = pygame.Surface((5 * 400, 6 * 268))
    sheet.fill((0, 0, 0))
    for i, second in enumerate(CONTACT_TIMES):
        raw = source_frame("youtube", second)
        x, y = i % 5 * 400, i // 5 * 268
        sheet.blit(font.render(f"YouTube {second:.3f}s", True, (235, 245, 245)), (x + 3, y))
        for top, quad, size in ((23, HEADER, (400, 42)), (67, HD, (400, 200))):
            rgb = rectify(raw, quad, size)
            sheet.blit(pygame.surfarray.make_surface(rgb.transpose(1, 0, 2)), (x, y + top))
    pygame.image.save(sheet, str(OUT / "source_overview.png"))
    (OUT / "contact_times.json").write_text(json.dumps(CONTACT_TIMES), encoding="utf-8")
    fine_contact()


def fine_contact():
    """Expose individual 30Hz source frames around preset and band-page entry."""
    pygame.font.init()
    font = pygame.font.SysFont("arial", 17)
    times = [156.3 + i / 30 for i in range(12)] + [164.9 + i / 30 for i in range(6)]
    sheet = pygame.Surface((6 * 400, 3 * 268))
    sheet.fill((0, 0, 0))
    for i, second in enumerate(times):
        rgb = source_frame("youtube", second)
        x, y = i % 6 * 400, i // 6 * 268
        sheet.blit(font.render(f"{second:.3f}s", True, (235, 245, 245)), (x + 3, y))
        for top, quad, size in ((23, HEADER, (400, 42)), (67, HD, (400, 200))):
            item = rectify(rgb, quad, size)
            sheet.blit(pygame.surfarray.make_surface(item.transpose(1, 0, 2)), (x, y + top))
    pygame.image.save(sheet, str(OUT / "selection_source_fine.png"))


def video(start, end):
    """Decode 30Hz native camera crops as a bounded stream, without sound."""
    width, height = 850, 400
    path = PROJECT_ROOT / "reports/reference_9000/expanded_study/youtube.mp4"
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-ss",
            str(start),
            "-i",
            str(path),
            "-t",
            str(end - start),
            "-vf",
            f"fps=30,format=rgb24,crop={width}:{height}:{ORIGIN[0]}:{ORIGIN[1]}:exact=1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    index = 0
    while raw := process.stdout.read(width * height * 3):
        if len(raw) != width * height * 3:
            raise RuntimeError("Incomplete EQ source frame")
        yield start + index / 30, np.frombuffer(raw, np.uint8).reshape(height, width, 3)
        index += 1
    error = process.stderr.read().decode("utf-8", errors="replace")
    if process.wait():
        raise RuntimeError(error)


def upper_mask(rgb, *, cropped=False):
    """Use the same camera rectification for temporal label recognition only."""
    quad = [(x - ORIGIN[0], y - ORIGIN[1]) for x, y in HEADER] if cropped else HEADER
    band = rectify(rgb, quad, (265, 24))
    return (band[..., 1] > 180) & (band[..., 2] > 165)


def curve_rows(red, white):
    """Measure nine short EQ marks, keeping their read confidence separate."""
    mask = red | white
    positions, confidence = [], []
    for band in range(9):
        left, right = max(0, band * 8 - 3), min(64, band * 8 + 3)
        values = mask[:, left:right].sum(axis=1)
        pairs = values[:-1] + values[1:]
        row = int(pairs.argmax())
        coverage = float(pairs[row] / (2 * (right - left)))
        positions.append(row if coverage >= 0.5 else None)
        confidence.append(coverage)
    return positions, confidence


def measure():
    """Measure labels, curve rows and unexpected tall white traces frame by frame."""
    labels = {
        name: upper_mask(source_frame("youtube", second))[:, 66:175]
        for name, second in (("Pops", 154.5), ("Dance", 158.0), ("Vocal", 161.5), ("Flat", 164.0))
    }
    q = [(x - ORIGIN[0], y - ORIGIN[1]) for x, y in HD]
    records = []
    for start, end in INTERVALS:
        for second, rgb in video(start, end):
            red, white = core_points(rgb, q)
            header = upper_mask(rgb, cropped=True)[:, 66:175]
            scores = {}
            for name, expected in labels.items():
                union = int((expected | header).sum())
                scores[name] = float((expected & header).sum() / max(1, union))
            name = max(scores, key=scores.get)
            if scores[name] < 0.6:
                name = "unresolved"
            rows, confidence = curve_rows(red, white)
            column_counts = white.sum(axis=0)
            tall = np.nonzero(column_counts >= 10)[0]
            records.append(
                {
                    "source_s": second,
                    "label": name,
                    "label_iou": scores,
                    "curve_top_rows": rows,
                    "confidence": confidence,
                    "red_dots": int(red.sum()),
                    "white_dots": int(white.sum()),
                    "tall_white_columns": tall.tolist(),
                }
            )
        print(f"Measured EQ {start:g}..{end:g}s", flush=True)
    transitions = []
    for i, record in enumerate(records[:-2]):
        if record["label"] == "unresolved" or any(
            r["label"] != record["label"] for r in records[i : i + 3]
        ):
            continue
        if not transitions or transitions[-1]["label"] != record["label"]:
            transitions.append({"label": record["label"], "source_s": record["source_s"]})
    traces = paired_traces(records)
    report = {
        "scope": "Source measurements only; no app repairs",
        "native_fps": 30,
        "intervals": INTERVALS,
        "header_quad": HEADER,
        "centre_quad": HD,
        "native_core_tests": "Same fixed core_points as remaining-effects study; broad candidate mask, not certified master",
        "label_method": "IoU against stable camera templates; no substituted-font comparison",
        "label_transitions": transitions,
        "tall_white_trace_groups": traces,
        "frames": records,
    }
    (OUT / "source_measurements.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"frames": len(records), "labels": transitions, "tall_traces": traces}))


def paired_traces(records):
    """Keep left and right scan fronts separate instead of fitting their median."""
    tall_groups, group = [], []
    for record in records:
        if not record["tall_white_columns"]:
            if group:
                tall_groups.append(group)
                group = []
        elif group and record["source_s"] - group[-1]["source_s"] > 0.1:
            tall_groups.append(group)
            group = [record]
        else:
            group.append(record)
    if group:
        tall_groups.append(group)
    traces = []
    for group in tall_groups:
        times = np.array([r["source_s"] for r in group])
        traces.append(
            {
                "start_s": float(times[0]),
                "end_s": float(times[-1]),
                "frames": len(group),
                "visible_duration_s": float(times[-1] - times[0] + 1 / 30),
                "positions": [
                    {
                        "source_s": r["source_s"],
                        "leftmost_column": min(
                            (c for c in r["tall_white_columns"] if c < 32), default=None
                        ),
                        "rightmost_column": max(
                            (c for c in r["tall_white_columns"] if c >= 32), default=None
                        ),
                        "all_columns": r["tall_white_columns"],
                    }
                    for r in group
                ],
                "interpretation": "Paired centre-out fronts; do not fit a single median column",
            }
        )
    return traces


def band_labels(renderer, config):
    """Compare actual band-page notation and field placement, preserving real dB."""
    sheet = pygame.Surface((1800, 4 * 104))
    sheet.fill((0, 0, 0))
    font = pygame.font.SysFont("arial", 16)
    details = []
    for row, (second, band, gain, reference_frequency) in enumerate(
        (
            (168.0, 0, 6, "60Hz"),
            (172.0, 7, 0, "8kHz"),
            (174.0, 8, 6, "16kHz"),
            (185.0, 6, 6, "4kHz"),
        )
    ):
        display = Display9000(config)
        display.action("skip")
        display.state.eq_band = band
        gains = [0] * 9
        gains[band] = gain
        display.state.eq_gains = tuple(gains)
        display.begin_eq(band=True)
        visual = display.tick(0.1, [0] * 11, 0, np.zeros(11))
        canvas = renderer.canvas([0] * 11, visual=visual)
        app = pygame.transform.smoothscale(canvas.subsurface(renderer.characters.roi), (600, 70))
        camera = rectify(source_frame("youtube", second), HEADER, (600, 70))
        mixed = ((camera.astype(float) + to_rgb(app)) / 2).astype(np.uint8)
        for col, (label, image) in enumerate(
            (("reference", camera), ("current Pygame", to_rgb(app)), ("50% overlay", mixed))
        ):
            sheet.blit(
                font.render(f"{reference_frequency}, {second:g}s | {label}", True, (235, 245, 245)),
                (col * 600 + 3, row * 104),
            )
            sheet.blit(
                pygame.surfarray.make_surface(image.transpose(1, 0, 2)), (col * 600, row * 104 + 28)
            )
        details.append(
            {
                "source_s": second,
                "reference_frequency": reference_frequency,
                "reference_gain_field": "separate, right-aligned in camera",
                "current_text": visual.info.text,
                "current_layout": "single natural-width string from column 70",
            }
        )
    pygame.image.save(sheet, str(OUT / "band_label_comparison.png"))
    return details


def compare():
    """Compare real controller transitions without installing the observed sweep."""
    before = fingerprints()
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    font = pygame.font.SysFont("arial", 16)
    config, photo = load_reference()
    scene = load_character_scene(photo.parent / config.character_grid, strict=True)
    renderer = ReferenceRenderer(config, photo, character_scene=scene)
    measured = json.loads((OUT / "source_measurements.json").read_text(encoding="utf-8"))
    measured["tall_white_trace_groups"] = paired_traces(measured["frames"])
    (OUT / "source_measurements.json").write_text(json.dumps(measured, indent=2), encoding="utf-8")
    results = []
    cases = (
        ("Pops", "Dance", 156.4),
        ("Dance", "Vocal", 160.03333333333333),
        ("Vocal", "Flat", 162.43333333333334),
    )
    for previous, name, second in cases:
        display = Display9000(config)
        display.action("skip")
        display.state.eq_name = previous
        display.state.eq_gains = EQ_EXAMPLES[previous]
        display.action("eq_preset")
        if display.state.eq_name != name:
            raise AssertionError("Unexpected current preset order")
        sheet = pygame.Surface((1920, 4 * 348))
        rows = []
        for i, offset in enumerate((0, 2 / 30, 4 / 30, 6 / 30)):
            raw = source_frame("youtube", second + offset)
            visual = display.tick(offset, [0] * 11, 0, np.zeros(11))
            canvas, panel, drawn = render(renderer, config, visual)
            expected = core_points(raw, HD)
            actual_tall = np.nonzero(drawn[1].sum(axis=0) >= 10)[0].tolist()
            camera_tall = np.nonzero(expected[1].sum(axis=0) >= 10)[0].tolist()
            rows.append(
                {
                    "source_s": second + offset,
                    "app_action_age_s": offset,
                    "reference_tall_white_columns": camera_tall,
                    "actual_tall_white_columns": actual_tall,
                    "actual_info": {"kind": visual.info.kind, "text": visual.info.text},
                    "actual_curve_gains": list(display.state.eq_gains),
                }
            )
            sheet.blit(
                card(f"{previous}->{name} +{offset:.3f}s", rectify(raw, HD, (640, 320)), panel),
                (0, i * 348),
            )
            if previous == "Pops" and i == 1:
                pygame.image.save(canvas, str(OUT / "current_selection_canvas.png"))
                pygame.image.save(
                    card(
                        "Pops->Dance; missing centre-out sweep", rectify(raw, HD, (640, 320)), panel
                    ),
                    str(OUT / "selection_comparison.png"),
                )
        pygame.image.save(sheet, str(OUT / f"selection_{name.lower()}_timeline.png"))
        results.append(
            {"previous": previous, "next": name, "source_action_s": second, "samples": rows}
        )
    # Inspect movement separately from the accepted replacement typefaces.
    display = Display9000(config)
    display.action("skip")
    display.state.eq_name = "Pops"
    display.state.eq_gains = EQ_EXAMPLES["Pops"]
    display.action("eq")
    entry = pygame.Surface((1800, 6 * 104))
    entry.fill((0, 0, 0))
    entry_rows = []
    for row, age in enumerate((0.2, 0.8, 1.2, 1.6, 2.0, 2.4)):
        source_s = 151.0 + age
        raw = source_frame("youtube", source_s)
        visual = display.tick(age, [0] * 11, 0, np.zeros(11))
        canvas = renderer.canvas([0] * 11, visual=visual)
        upper = pygame.transform.smoothscale(canvas.subsurface(renderer.characters.roi), (600, 70))
        camera = rectify(raw, HEADER, (600, 70))
        mixed = ((camera.astype(float) + to_rgb(upper)) / 2).astype(np.uint8)
        for col, (label, image) in enumerate(
            (("reference", camera), ("current Pygame", to_rgb(upper)), ("50% overlay", mixed))
        ):
            entry.blit(
                font.render(f"entry +{age:.2f}s | {label}", True, (235, 245, 245)),
                (col * 600 + 3, row * 104),
            )
            entry.blit(
                pygame.surfarray.make_surface(image.transpose(1, 0, 2)), (col * 600, row * 104 + 28)
            )
        y, x = np.nonzero(visual.upper)
        entry_rows.append(
            {
                "source_s": source_s,
                "app_age_s": age,
                "text_offset_columns": visual.info.offset,
                "cheetah_bbox_columns_rows": [
                    int(x.min()),
                    int(y.min()),
                    int(x.max()),
                    int(y.max()),
                ]
                if len(x)
                else None,
            }
        )
    pygame.image.save(entry, str(OUT / "entry_timeline.png"))
    blink_runs = []
    for record in measured["frames"]:
        if not 165.1 <= record["source_s"] < 166.8:
            continue
        on = record["curve_top_rows"][0] is not None
        if blink_runs and blink_runs[-1]["on"] == on:
            blink_runs[-1]["end_s"] = record["source_s"] + 1 / 30
            blink_runs[-1]["frames"] += 1
        else:
            blink_runs.append(
                {
                    "start_s": record["source_s"],
                    "end_s": record["source_s"] + 1 / 30,
                    "on": on,
                    "frames": 1,
                }
            )
    profiles = []
    for name, start, end in (
        ("Pops", 154.2, 155.2),
        ("Dance", 157, 158),
        ("Vocal", 160.7, 161.7),
        ("Flat", 163, 164),
    ):
        camera_rows = np.array(
            [
                [np.nan if value is None else value for value in r["curve_top_rows"]]
                for r in measured["frames"]
                if start <= r["source_s"] < end
            ]
        )
        observed = np.nanmedian(camera_rows, axis=0)
        current = 14 - np.array(EQ_EXAMPLES[name])
        profiles.append(
            {
                "name": name,
                "camera_median_top_rows": observed.tolist(),
                "current_top_rows": current.tolist(),
                "same_measured_heights": bool(np.array_equal(observed, current)),
                "scope": "static mark heights, not acoustic filters",
            }
        )
    display = Display9000(config)
    display.action("skip")
    display.action("eq_preset")
    display.tick(9.999, [0] * 11, 0, np.zeros(11))
    before_timeout = display.state.eq_active
    display.tick(10, [0] * 11, 0, np.zeros(11))
    timeout = {
        "eq_at_9_999_s": before_timeout,
        "eq_at_10_s": display.state.eq_active,
        "factory_10_s": "official manual; footage continues operating, so no independent idle interval measured",
    }
    # Preserve both traces; a median column would hide an outward-moving pair.
    source_traces = [
        {"source_s": r["source_s"], "columns": r["tall_white_columns"]}
        for r in measured["frames"]
        if r["tall_white_columns"]
    ]
    report = {
        "scope": "Comparison only; no runtime changes",
        "date": "2026-11-12",
        "source_fps": 30,
        "source_timing_uncertainty_s": 1 / 30,
        "selection_transitions": results,
        "entry_epoch_source_s": 151.0,
        "entry": entry_rows,
        "stable_curve_heights": profiles,
        "selected_60hz_mark_runs": blink_runs,
        "app_mark_blink_on_off_s": [0.25, 0.25],
        "app_blink_phase": "global display clock; not independently reset by band selection",
        "source_paired_white_traces": source_traces,
        "timeout": timeout,
        "font_comparison": "Approved Chaparral/restored-aid/Meiryo substitutes; no factory 99% glyph claim",
        "memory_context": "EQ Memory1 and a sweep appear near 189.5s; save/recall trigger requires separate confirmation",
        "band_label_comparison": band_labels(renderer, config),
    }
    report["runtime_unchanged"] = before == fingerprints()
    if not report["runtime_unchanged"]:
        raise AssertionError("EQ study changed runtime files")
    (OUT / "comparison.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "preset_transitions": len(results),
                "static_profiles": profiles,
                "timeout": timeout,
                "runtime_unchanged": report["runtime_unchanged"],
            }
        )
    )
    pygame.quit()


def main():
    """Keep source preparation and detailed temporal measurements reproducible."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=("contact", "measure", "compare"), default="measure")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.part == "contact":
        contact()
        print("EQ source contact exported")
    elif args.part == "measure":
        measure()
    else:
        compare()


if __name__ == "__main__":
    main()
